"""Academic attainment of a student: approved hours against their Matrix.

Every explicitly approved hour counts, including hours approved beyond an
activity's semester or total limit -- those limits are thresholds for the
UI-B51 confirmation, never for counting (ACAD-PROGRESS-02). Approved hours are
never rewritten nor truncated. Each student's contribution is credited only up
to the requirement of each axis (AAC, AEU) of their own effective Matrix:
nothing compensates between axes or between students. The arithmetic
(``credited``, percentages) is ``app.student_hour_progress``'s; this module
reads it per student and adds completion, the class metrics and the filters.

Whether an axis applies, its requirement and the unknown cases come from
``app.student_hour_progress`` (the effective Matrix): ``APLICAVEL`` with a
positive target is a requirement; a target of 0 or an axis the Matrix does not
offer is "NA"; no Matrix, or a positive target on an axis without activities
(an inconsistent Matrix), is *unknown* -- never NA, never complete.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from app.student_hour_progress import (
    APLICAVEL,
    AXIS_AAC,
    AXIS_AEU,
    UNKNOWN_STATES,
    HourProgress,
    read_students_hour_progress,
)
from app.versioning.request_limits import APPROVED_STATUSES

AXES = (AXIS_AAC, AXIS_AEU)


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


def approved_hours_by_axis(history_rows: Iterable) -> dict[str, float]:
    """``{"AAC": hours, "AEU": hours}``: one student's approved hours per axis.

    ``history_rows`` are the student's requests (``HistoricalRequestRead`` or
    mappings); only approved ones count, each with all its approved hours.
    """
    approved = {axis: 0.0 for axis in AXES}
    for row in history_rows:
        if str(_field(row, "status", "") or "") not in APPROVED_STATUSES:
            continue
        eixo = str(_field(row, "eixo", "") or "")
        if eixo in approved:
            approved[eixo] += _approved(row)
    return {axis: round(hours, 2) for axis, hours in approved.items()}


@dataclass(frozen=True)
class AxisAttainment:
    """One axis of a student, read against the effective Matrix.

    ``state`` is the ``app.student_hour_progress`` state. ``approved`` is the
    actual approved hours. ``required`` is the positive requirement, or
    ``None`` when the axis has none (NA) or it is unknown; ``credited`` is the
    approved hours up to it. ``met`` is ``True`` / ``False`` against a
    requirement, ``None`` otherwise. ``inconsistent``: the Matrix requires
    hours of an axis it offers no activity of -- unknown, not NA.
    """

    state: str
    approved: float
    required: float | None = None
    credited: float = 0.0
    met: bool | None = None
    inconsistent: bool = False

    @property
    def applies(self) -> bool:
        """The axis is a requirement of this student (positive target)."""
        return self.required is not None

    @property
    def unknown(self) -> bool:
        return self.state in UNKNOWN_STATES or self.inconsistent

    @property
    def not_applicable(self) -> bool:
        return not self.applies and not self.unknown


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


def _axis_attainment(progress: HourProgress, axis: str, approved: float) -> AxisAttainment:
    item = progress.aac if axis == AXIS_AAC else progress.aeu
    required = item.target if item.state == APLICAVEL and item.has_target else None
    return AxisAttainment(
        state=item.state,
        approved=approved,
        required=required,
        credited=item.credited if required is not None else 0.0,
        met=None if required is None else item.credited >= required,
        inconsistent=axis in progress.inconsistencies,
    )


def student_attainment(progress: HourProgress, approved_by_axis: Mapping[str, float]) -> StudentAttainment:
    """A student's attainment from their ``progress`` (built on the same
    approved hours) and the approved hours per axis to display."""
    axes = {
        axis: _axis_attainment(progress, axis, float(approved_by_axis.get(axis, 0.0) or 0.0))
        for axis in AXES
    }
    unknown = any(item.unknown for item in axes.values())
    required = [item for item in axes.values() if item.applies]
    if unknown:
        complete, overall = None, None
    else:
        complete = all(item.met for item in required)
        overall = progress.total.pct if required else None
    return StudentAttainment(
        aac=axes[AXIS_AAC], aeu=axes[AXIS_AEU], overall_pct=overall, complete=complete, progress=progress
    )


def read_students_attainment(conn, history_by_aluno: Mapping[int, Iterable]) -> dict[int, StudentAttainment]:
    """``StudentAttainment`` per student from each one's request history.

    The Matrix of each student is resolved by
    ``app.student_hour_progress.read_students_hour_progress``.
    """
    approved = {aluno_id: approved_hours_by_axis(rows) for aluno_id, rows in history_by_aluno.items()}
    progress = read_students_hour_progress(
        conn,
        {aluno_id: (hours[AXIS_AAC], hours[AXIS_AEU]) for aluno_id, hours in approved.items()},
    )
    return {aluno_id: student_attainment(progress[aluno_id], approved[aluno_id]) for aluno_id in approved}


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


def summed_attainment(students: Iterable[StudentAttainment], axes=AXES) -> tuple[float, float]:
    """``(credited, required)`` hours summed over ``students`` for ``axes``.

    Each student contributes their own credited hours (at most each axis
    requirement), so no student's surplus covers another's shortfall. For one
    axis, every student it applies to counts; for several (a total), only
    students whose requirement is known -- an unknown student reads unknown,
    as on their own. ``credited_pct`` turns the pair into a percentage.
    """
    credited = required = 0.0
    several = len(tuple(axes)) > 1
    for student in students:
        if several and student.complete is None:
            continue
        for axis in axes:
            item = student.axis(axis)
            if item.applies:
                credited += item.credited
                required += item.required
    return credited, required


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
    "FILTER_AAC_CUMPRIDA",
    "FILTER_AEU_CUMPRIDA",
    "FILTER_AMBOS_CUMPRIDOS",
    "FILTER_OPTIONS",
    "StudentAttainment",
    "TurmaAttainmentSummary",
    "approved_hours_by_axis",
    "matches_attainment_filter",
    "read_students_attainment",
    "student_attainment",
    "summed_attainment",
    "turma_attainment_summary",
]
