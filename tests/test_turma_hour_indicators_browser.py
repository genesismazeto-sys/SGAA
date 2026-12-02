"""UI-B50 in a real Chromium: the Total AAC / Total AE indicators of Detalhes da turma.

A live local server on an isolated database with fictitious students (the seed
of tests/test_turma_hour_indicators.py). At 1440 x 900 and 390 x 844: the
number sits centred in its meter, the fill matches approved/required (capped),
the meter fits inside the unchanged 32 px row and 120 px column, the number
keeps at least 4.5:1 against both the fill and the track, and NA / a Turma
without a Matrix draw no meter. Screenshots are opt-in (SGAA_EVIDENCE_DIR),
outside the repository.
"""
from __future__ import annotations

import re

import pytest

from tests.canonical_matrix_test_support import login_admin
from tests.test_activity_documentation_admin_browser import (
    BINARY,
    Session,
    browser_only,
    workspace,  # noqa: F401  (pytest fixture)
)
from tests.test_turma_hour_indicators import seed_indicator_turmas

VIEWPORTS = {"desktop": (1440, 900), "phone": (390, 844)}

GEOMETRY_JS = r"""
(() => {
  const rows = Array.from(document.querySelectorAll('#turma-detalhes-list .impresso-card[role="listitem"]'));
  const box = el => { const r = el.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; };
  return rows.map(row => {
    const cells = row.querySelectorAll(':scope > .cell');
    const read = cell => {
      const meter = cell.querySelector('.inline-progress');
      if (!meter) return {text: cell.textContent.trim(), cell: box(cell), meter: null};
      const value = meter.querySelector('.inline-progress__value');
      const range = document.createRange(); range.selectNodeContents(value);
      const fill = getComputedStyle(meter, '::before');
      return {
        text: cell.textContent.trim(), cell: box(cell), meter: box(meter), glyphs: box(range),
        fillWidth: parseFloat(fill.width), fillColor: fill.backgroundColor,
        trackColor: getComputedStyle(meter).backgroundColor, textColor: getComputedStyle(value).color,
        fontFamily: getComputedStyle(value).fontFamily, met: meter.classList.contains('inline-progress--met'),
      };
    };
    return {name: cells[1].textContent.trim(), row: box(row), aac: read(cells[4]), ae: read(cells[5])};
  });
})()
"""


def _rgb(css):
    """sRGB channels 0..1 from a computed colour (rgb() or color(srgb ...))."""
    numbers = [float(n) for n in re.findall(r"[0-9.]+", css)]
    if css.startswith("color("):
        return numbers[:3]
    return [n / 255 for n in numbers[:3]]


def _luminance(channels):
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a, b):
    la, lb = sorted((_luminance(_rgb(a)), _luminance(_rgb(b))), reverse=True)
    return (la + 0.05) / (lb + 0.05)


EXPECTED_FILL = {
    ("A", "Ana Beatriz Moura"): (0, 0), ("A", "Bruno Henrique Lima"): (21.875, 25),
    ("A", "Carla Fernandes Rocha"): (72.5, 50), ("A", "Daniel Souza Prado"): (93.75, 100),
    ("A", "Eduarda Martins Pires"): (100, 100), ("A", "Felipe Andrade Costa"): (100, 0),
    ("B", "Gabriela Nunes Teixeira"): (30, None), ("B", "Heitor Campos Vieira"): (100, None),
    ("C", "Isabela Ramos Duarte"): ("plain", "plain"),
}


@browser_only
@pytest.mark.parametrize("viewport", sorted(VIEWPORTS))
def test_indicators_render_inside_the_unchanged_cells(workspace, viewport):  # noqa: F811
    login_admin(workspace["client"])
    turmas = seed_indicator_turmas(workspace["client"])
    width, height = VIEWPORTS[viewport]
    session = Session(workspace["client"], BINARY, workspace["downloads"], workspace["base_url"])
    try:
        session.call("Emulation.setDeviceMetricsOverride",
                     {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < 720})
        for key in ("A", "B", "C"):
            session.goto(f"/admin/turma/{turmas[key]}")
            session.wait_for("document.fonts.status === 'loaded'")
            rows = session.evaluate(GEOMETRY_JS)
            assert rows
            for row in rows:
                assert row["row"]["h"] == 32
                expected = EXPECTED_FILL[(key, row["name"])]
                for axis, want in zip(("aac", "ae"), expected):
                    cell = row[axis]
                    assert cell["cell"]["w"] == 120
                    if want == "plain":
                        assert cell["meter"] is None and cell["text"] not in ("", "NA")
                        continue
                    if want is None:
                        assert cell["meter"] is None and cell["text"] == "NA"
                        continue
                    meter, glyphs = cell["meter"], cell["glyphs"]
                    assert meter["h"] == 20 and meter["w"] == 64
                    # Inside its cell, inside the row, centred in the cell.
                    assert abs((meter["x"] + meter["w"] / 2) - (cell["cell"]["x"] + cell["cell"]["w"] / 2)) <= 0.5
                    assert row["row"]["y"] < meter["y"] and meter["y"] + meter["h"] < row["row"]["y"] + row["row"]["h"]
                    # The number is centred in the meter, both ways.
                    assert abs((glyphs["x"] + glyphs["w"] / 2) - (meter["x"] + meter["w"] / 2)) <= 0.5
                    assert abs((glyphs["y"] + glyphs["h"] / 2) - (meter["y"] + meter["h"] / 2)) <= 1.0
                    assert abs(cell["fillWidth"] - meter["w"] * want / 100) <= 0.05
                    # Legible over the fill and over the track.
                    assert _contrast(cell["textColor"], cell["fillColor"]) >= 4.5
                    assert _contrast(cell["textColor"], cell["trackColor"]) >= 4.5
                    # Owner review: the fill reads at a glance against the white track (the first
                    # version's 14 % tint on a grey track measured ~1.1:1), blue while the
                    # requirement is open, the DS positive green once it is met.
                    assert _rgb(cell["trackColor"]) == [1.0, 1.0, 1.0]
                    if want > 0:
                        assert _contrast(cell["fillColor"], cell["trackColor"]) >= 1.4
                    red, green, blue = _rgb(cell["fillColor"])
                    assert cell["met"] is (want >= 100)
                    assert (green > red and green > blue) if want >= 100 else (blue > red and blue >= green)
            if viewport == "phone":
                session.evaluate("document.getElementById('turma-detalhes-scroll-container').scrollLeft = 10000; true")
            session.capture_viewport(f"ui_b50_turma_{key}_{viewport}")
        assert session.evaluate("window.__errors || []") == []
    finally:
        session.close()
