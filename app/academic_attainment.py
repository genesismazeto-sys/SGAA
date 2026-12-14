"""Effective academic attainment: approved hours counted within their limits.

A student's approved hours are recorded as confirmed (an administrator may
approve beyond an activity's limit, UI-B51) and are never rewritten. What
counts toward the student's requirement is the *effective* hours:

1. Per frozen activity rule -- the exact rule ``app.versioning.request_limits``
   counts by (``atividade_base_id`` + ``eixo`` + ``limite_semestre`` +
   ``limite_total``) -- the approved hours of each event semester are capped
   at ``limite_semestre``; requests without a parseable event date form one
   bucket of their own, capped the same way.
2. The sum of those semesters is capped at ``limite_total``.
3. Per axis, the effective hours are the sum over its rules, and only up to
   the axis requirement is *credited* toward completion.

Nothing compensates between students or between axes: each cap applies to its
own rule, and each axis is credited against its own requirement.

Whether an axis applies, its requirement and the unknown cases come from
``app.student_hour_progress`` (the effective Matrix): ``APLICAVEL`` with a
positive target is a requirement; a target of 0 or an axis the Matrix does not
offer is "NA"; no Matrix, or a positive target on an axis without activities
(an inconsistent Matrix), is *unknown* -- never NA, never complete.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable, Mapping

from app.student_hour_progress import (
    APLICAVEL,
    AXIS_AAC,
    AXIS_AEU,
    INDEFINIDO,
    HourProgress,
    read_students_hour_progress,
)
from app.versioning.request_limits import (
    APPROVED_STATUSES,
    parse_event_date,
    semester_label_for_date,
)

AXES = (AXIS_AAC, AXIS_AEU)


def _as_float(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _field(row, key, default=None):
    if isinstance(row, Mapping):
        return row.get(key, default)
    return getattr(row, key, default)


def _approved(row) -> float:
    raw = _field(row, "approved_hours")
    if raw is None:
        raw = _field(row, "horas_deferidas")
    if raw is None:
        raw = _field(row, "horas_solicitadas")
    try:
        return max(0.0, float(raw or 0))
    except (TypeError, ValueError):
        return 0.0


def _capped(value: float, limit: float | None) -> float:
    return value if limit is None else min(value, max(0.0, limit))


@dataclass(frozen=True)
class AxisHours:
    """Approved and effective hours of one axis of one student."""

    approved: float = 0.0
    effective: float = 0.0


def effective_hours_by_axis(history_rows: Iterable) -> dict[str, AxisHours]:
    """``{"AAC": AxisHours, "AEU": AxisHours}`` for one student's history.

    ``history_rows`` are the student's requests (``HistoricalRequestRead`` or
    mappings with the frozen rule fields); only approved ones count.
    """
    # rule -> semester label (None: no parseable date) -> approved hours
    buckets: dict[tuple, dict[str | None, float]] = defaultdict(lambda: defaultdict(float))
    limits: dict[tuple, tuple[float | None, float | None]] = {}
    approved = {axis: 0.0 for axis in AXES}
    for row in history_rows:
        if str(_field(row, "status", "") or "") not in APPROVED_STATUSES:
            continue
        eixo = str(_field(row, "eixo", "") or "")
        if eixo not in approved:
            continue
        hours = _approved(row)
        approved[eixo] += hours
        semestre = _as_float(_field(row, "limite_semestre"))
        total = _as_float(_field(row, "limite_total"))
        rule = (_field(row, "atividade_base_id"), eixo, semestre, total)
        limits[rule] = (semestre, total)
        label = semester_label_for_date(parse_event_date(_field(row, "data_evento")))
        buckets[rule][label] += hours
    effective = {axis: 0.0 for axis in AXES}
    for rule, by_semester in buckets.items():
        semestre, total = limits[rule]
        within_semesters = sum(_capped(hours, semestre) for hours in by_semester.values())
        effective[rule[1]] += _capped(within_semesters, total)
    return {
        axis: AxisHours(approved=round(approved[axis], 2), effective=round(effective[axis], 2))
        for axis in AXES
    }


@dataclass(frozen=True)
class AxisAttainment:
    """One axis of a student, read against the effective Matrix.

    ``state`` is the ``app.student_hour_progress`` state. ``required`` is the
    positive requirement, or ``None`` when the axis has none (NA) or it is
    unknown. ``met`` is ``True`` / ``False`` against a requirement, ``None``
    otherwise. ``inconsistent``: the Matrix requires hours of an axis it
    offers no activity of -- unknown, not NA.
    """

    state: str
    approved: float
    effective: float
    required: float | None = None
    met: bool | None = None
    inconsistent: bool = False

    @property
    def applies(self) -> bool:
        """The axis is a requirement of this student (positive target)."""
        return self.required is not None

    @property
    def unknown(self) -> bool:
        return self.state == INDEFINIDO or self.inconsistent

    @property
    def not_applicable(self) -> bool:
        return not self.applies and not self.unknown

    @property
    def credited(self) -> float:
        return min(self.effective, self.required) if self.applies else 0.0


@dataclass(frozen=True)
class StudentAttainment:
    aac: AxisAttainment
    aeu: AxisAttainment
    #: Whole percent (rounded down) of credited over required hours, over the
    #: axes with a requirement; None when no axis has one or it is unknown.
    overall_pct: int | None
    #: Every requirement met (True), some not (False), unknown (None). A
    #: student whose Matrix requires no hours has nothing outstanding: True.
    complete: bool | None
    progress: HourProgress

    def axis(self, axis: str) -> AxisAttainment:
        return self.aac if axis == AXIS_AAC else self.aeu


def _axis_attainment(progress: HourProgress, axis: str, hours: AxisHours) -> AxisAttainment:
    item = progress.aac if axis == AXIS_AAC else progress.aeu
    inconsistent = axis in progress.inconsistencies
    required = item.target if item.state == APLICAVEL and item.has_target else None
    met = None if required is None else hours.effective >= required
    return AxisAttainment(
        state=item.state,
        approved=hours.approved,
        effective=hours.effective,
        required=required,
        met=met,
        inconsistent=inconsistent,
    )


def student_attainment(progress: HourProgress, hours_by_axis: Mapping[str, AxisHours]) -> StudentAttainment:
    axes = {
        axis: _axis_attainment(progress, axis, hours_by_axis.get(axis, AxisHours()))
        for axis in AXES
    }
    unknown = any(item.unknown for item in axes.values())
    required = [item for item in axes.values() if item.applies]
    if unknown:
        complete, overall = None, None
    else:
        complete = all(item.met for item in required)
        target = sum(item.required for item in required)
        overall = int(sum(item.credited for item in required) * 100 // target) if target > 0 else None
    return StudentAttainment(
        aac=axes[AXIS_AAC], aeu=axes[AXIS_AEU], overall_pct=overall, complete=complete, progress=progress
    )


def read_students_attainment(conn, history_by_aluno: Mapping[int, Iterable]) -> dict[int, StudentAttainment]:
    """``StudentAttainment`` per student from each one's request history.

    The Matrix of each student is resolved by
    ``app.student_hour_progress.read_students_hour_progress``.
    """
    hours = {aluno_id: effective_hours_by_axis(rows) for aluno_id, rows in history_by_aluno.items()}
    progress = read_students_hour_progress(
        conn,
        {aluno_id: (h[AXIS_AAC].approved, h[AXIS_AEU].approved) for aluno_id, h in hours.items()},
    )
    return {aluno_id: student_attainment(progress[aluno_id], hours[aluno_id]) for aluno_id in hours}


# ---------------------------------------------------------------------------
# Class metrics and filters (Detalhes da turma)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TurmaAttainmentSummary:
    """Header metrics over a class's *active* students.

    ``pendencias`` maps each axis to the number of active students whose axis
    is a requirement not yet met, or ``None`` ("NA") when the axis is a
    requirement of none of the determinable active students. ``finalizados``
    / ``determinaveis`` is the share complete; ``indeterminados`` are active
    students whose requirement is unknown (kept out of both).
    """

    ativos: int
    pendencias: dict
    finalizados: int
    determinaveis: int
    indeterminados: int

    @property
    def finalizados_pct(self) -> int | None:
        if not self.determinaveis:
            return None
        return int(self.finalizados * 100 // self.determinaveis)


def turma_attainment_summary(active_students: Iterable[StudentAttainment]) -> TurmaAttainmentSummary:
    students = list(active_students)
    determinable = [s for s in students if s.complete is not None]
    pendencias = {}
    for axis in AXES:
        applying = [s.axis(axis) for s in determinable if s.axis(axis).applies]
        pendencias[axis] = sum(1 for item in applying if not item.met) if applying else None
    return TurmaAttainmentSummary(
        ativos=len(students),
        pendencias=pendencias,
        finalizados=sum(1 for s in determinable if s.complete),
        determinaveis=len(determinable),
        indeterminados=len(students) - len(determinable),
    )


FILTER_AAC_CUMPRIDA = "aac"
FILTER_AEU_CUMPRIDA = "aeu"
FILTER_AMBOS_CUMPRIDOS = "ambos"
FILTER_OPTIONS = (FILTER_AAC_CUMPRIDA, FILTER_AEU_CUMPRIDA, FILTER_AMBOS_CUMPRIDOS)


def matches_attainment_filter(attainment: StudentAttainment, option: str) -> bool:
    """Whether a student meets one completion filter.

    An axis is "cumprida" only where it is a requirement and is met; the
    combined option requires both axes to be requirements and both met.
    """
    aac = attainment.aac.applies and attainment.aac.met is True
    aeu = attainment.aeu.applies and attainment.aeu.met is True
    if option == FILTER_AAC_CUMPRIDA:
        return aac
    if option == FILTER_AEU_CUMPRIDA:
        return aeu
    if option == FILTER_AMBOS_CUMPRIDOS:
        return aac and aeu
    return False


__all__ = [
    "AXES",
    "AxisAttainment",
    "AxisHours",
    "FILTER_AAC_CUMPRIDA",
    "FILTER_AEU_CUMPRIDA",
    "FILTER_AMBOS_CUMPRIDOS",
    "FILTER_OPTIONS",
    "StudentAttainment",
    "TurmaAttainmentSummary",
    "effective_hours_by_axis",
    "matches_attainment_filter",
    "read_students_attainment",
    "student_attainment",
    "turma_attainment_summary",
]
