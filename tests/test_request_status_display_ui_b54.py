"""UI-B54: the partial-grant tone and the "Retificada" label.

Deferida Parcialmente takes the DS olive tone ``partial`` (no longer the blue
``info`` that access "Disponibilizado" keeps). A returned request the student
resubmitted is stored as ``Pendente`` with the administrator's reason as the
first line of ``observacao`` (``app.student_request_edit``); every surface reads
it as "Retificada" in the Pendente tone, while processing, filters and counters
keep treating it as pending. Fictitious data only.
"""
from __future__ import annotations

import datetime
import re
from pathlib import Path

import pytest

import main
from app.status_presentation import (
    RECTIFIED_REQUEST_LABEL,
    request_status_display,
    request_statuses_shown_as,
    status_tone,
)
from app.student_request_edit import is_resubmitted_observacao
from tests.test_request_rectification_flow import (  # noqa: F401  (fixture)
    REASON,
    _as_admin,
    _as_student,
    _process,
    _returned,
    _row,
    env,
)
from tests.test_storage_s3a_request_documents import _no_file_request

ROOT = Path(__file__).resolve().parents[1]
MARKED = f"[Motivo da devolução: {REASON}]\nSegue o certificado assinado."


def _hex_luminance(value: str) -> float:
    value = value.lstrip("#")
    channels = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(a: str, b: str) -> float:
    la, lb = sorted((_hex_luminance(a), _hex_luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _token(name: str) -> str:
    css = (ROOT / "static/css/foundation/tokens.css").read_text(encoding="utf-8")
    return re.search(rf"--{name}:\s*(#[0-9a-fA-F]{{6}})", css).group(1)


# --- the olive tone ---------------------------------------------------------


def test_partial_grant_takes_the_olive_tone_not_the_access_blue():
    assert status_tone("requisicao", "Deferida Parcialmente") == "partial"
    assert status_tone("acesso", "Disponibilizado") == "info"


def test_the_olive_tone_is_one_shared_ds_family_and_reads_accessibly():
    bg, text, dot = (_token(f"status-partial-{part}") for part in ("bg", "text", "dot"))
    assert _contrast(text, bg) >= 4.5
    assert _contrast(dot, bg) >= 3.0
    # Distinct from its neighbours, the waiting amber and the granted green.
    for other in ("caution", "positive", "info"):
        assert bg.lower() != _token(f"status-{other}-bg").lower()
    pills = (ROOT / "static/css/modern-style.css").read_text(encoding="utf-8")
    rule = re.search(r"\.badge\.status-pill\.status-partial\{([^}]*)\}", pills).group(1)
    for part in ("bg", "border", "text", "dot"):
        assert f"--status-pill-{part}:var(--status-partial-{part})" in rule


# --- the Retificada label (owner) ------------------------------------------


def test_a_resubmitted_pending_request_reads_retificada_in_the_pending_tone():
    assert request_status_display("Pendente", MARKED) == (RECTIFIED_REQUEST_LABEL, "caution")
    assert request_status_display("Pendente", f"  {MARKED}") == ("Retificada", "caution")


@pytest.mark.parametrize(
    "status,observacao,expected",
    [
        ("Pendente", None, ("Pendente", "caution")),
        ("Pendente", "Segue o certificado.", ("Pendente", "caution")),
        # The reason quoted later in the text is not the resubmission's line.
        ("Pendente", f"Obs.\n[Motivo da devolução: {REASON}]", ("Pendente", "caution")),
        ("Deferida", MARKED, ("Deferida", "positive")),
        ("Deferida Parcialmente", MARKED, ("Deferida Parcialmente", "partial")),
        ("Devolvida", MARKED, ("Devolvida", "caution")),
        ("Encerrada", MARKED, ("Indeferida", "negative")),
    ],
)
def test_only_a_pending_request_with_the_resubmission_line_is_retificada(status, observacao, expected):
    assert request_status_display(status, observacao) == expected


def test_retificada_is_found_as_pending_by_filters_and_counters():
    assert request_statuses_shown_as("Retificada") == ("Pendente",)
    assert request_statuses_shown_as("Pendente") == ("Pendente",)


def test_the_marker_predicate_reads_the_line_the_resubmission_writes():
    assert is_resubmitted_observacao(MARKED)
    assert not is_resubmitted_observacao(None)
    assert not is_resubmitted_observacao("Motivo da devolução: sem colchete")


# --- surfaces ---------------------------------------------------------------


def _resubmitted(env, name):
    request_id = _no_file_request(env, name)
    _returned(request_id, age=datetime.timedelta(hours=1))
    _as_student(env)
    response = env["client"].post(
        f"/aluno/requisicoes/{request_id}", data={"observacao": "Segue o certificado assinado."}
    )
    assert response.status_code == 302
    assert _row(request_id)["status"] == "Pendente"
    return request_id


def _pill_text(html: str, request_id: int) -> str | None:
    row = re.search(rf'data-req-id="{request_id}".*?status-pill[^"]*"[^>]*>\s*([^<]+?)\s*<', html, re.S)
    return row.group(1) if row else None


def test_every_request_surface_reads_retificada_and_processing_still_applies(env):
    request_id = _resubmitted(env, "Relatório de visita técnica")
    plain_id = _no_file_request(env, "Palestra sobre segurança de voo")

    _as_admin(env)
    listing = env["client"].get("/admin/requisicoes").get_data(as_text=True)
    assert _pill_text(listing, request_id) == "Retificada"
    assert _pill_text(listing, plain_id) == "Pendente"
    # Stored status drives eligibility: the row stays a pending row for processing.
    [row_tag] = [tag for tag in re.findall(r"<[^>]*data-req-id=[^>]*>", listing)
                 if f'data-req-id="{request_id}"' in tag]
    assert 'data-status="Pendente"' in row_tag
    pending_filter = env["client"].get("/admin/requisicoes?status=Pendente").get_data(as_text=True)
    assert f'data-req-id="{request_id}"' in pending_filter
    assert "Status atual: <strong>Retificada</strong>" in env["client"].get(
        f"/admin/processar_requisicao/{request_id}"
    ).get_data(as_text=True)
    detail = env["client"].get(f"/admin/requisicao/{request_id}")
    assert detail.status_code == 200 and "Retificada" in detail.get_data(as_text=True)

    _as_student(env)
    mine = env["client"].get("/aluno/requisicoes").get_data(as_text=True)
    assert ">Retificada<" in mine
    assert "Retificada" in env["client"].get(f"/aluno/requisicoes/{request_id}").get_data(as_text=True)

    # Deciding it is the ordinary pending decision.
    assert _process(env, request_id, status="Deferida").status_code == 302
    assert _row(request_id)["status"] == "Deferida"


def test_a_later_pending_edit_keeps_the_administrators_reason(env):
    request_id = _resubmitted(env, "Curso de inglês técnico")
    _as_student(env)
    response = env["client"].post(
        f"/aluno/requisicoes/{request_id}", data={"observacao": "Anexei a versão final."}
    )
    assert response.status_code == 302
    observacao = _row(request_id)["observacao"]
    assert observacao == f"[Motivo da devolução: {REASON}]\nAnexei a versão final."
    # A student who keeps the line keeps it once; an empty reply leaves the reason.
    env["client"].post(f"/aluno/requisicoes/{request_id}", data={"observacao": observacao})
    assert _row(request_id)["observacao"] == observacao
    env["client"].post(f"/aluno/requisicoes/{request_id}", data={"observacao": ""})
    assert _row(request_id)["observacao"] == f"[Motivo da devolução: {REASON}]"


def test_a_pending_edit_of_a_never_returned_request_is_unchanged(env):
    request_id = _no_file_request(env, "Monitoria de cálculo")
    _as_student(env)
    env["client"].post(f"/aluno/requisicoes/{request_id}", data={"observacao": "Nova nota."})
    assert _row(request_id)["observacao"] == "Nova nota."
    with main.app.app_context():
        assert request_status_display("Pendente", "Nova nota.")[0] == "Pendente"
