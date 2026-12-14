"""A student's hour goal per axis, read against the effective academic Matrix.

The Matrix states mandatory hours for each axis (``horas_aac_obrigatorias``,
``horas_extensao_obrigatorias``), but an axis belongs to a student's goal only
when that Matrix actually offers it: at least one activity version of the axis
linked through ``matriz_atividade_versao_item``, the catalogue
``app.versioning.request_history.list_exact_matrix_activity_catalogue`` reads.
The Matrix is the one ``app.student_matrix.get_effective_matrix_for_student``
resolves; historical requests never decide applicability.

Each axis reads as one of:

- ``APLICAVEL``: offered; progress against its target. A target of 0 means no
  mandatory hours -- no percentage, never a false 100%.
- ``NAO_APLICAVEL``: not offered by the Matrix ("NA"); no target, and it stays
  out of the total.
- ``INDEFINIDO``: the student has no effective Matrix, so applicability is
  unknown -- which is not "NA".
- ``INCONSISTENTE``: the Matrix states a positive target for an axis it
  offers no activity of; the requirement is unknown -- neither "NA" nor
  progress (ACAD-PROGRESS-03). The total of such a Matrix is ``INCONSISTENTE``
  too: it cannot be computed without that axis.

This module is the one attainment arithmetic (ACAD-PROGRESS-02): every
approved hour counts -- an activity's limits are only confirmation thresholds
(UI-B51) -- and each axis *credits* at most its own target. The percentages
(rounded down) are credited / target, the axis' and the total's alike: the
total is the sum of the credited hours over the sum of the targets of the
applicable axes with a stated target, so neither axis makes up for the other.
``completed`` stays the actual approved hours, never truncated. The total is
"NA" when the Matrix offers neither axis.

A target stated for an axis the Matrix does not offer is an inconsistency of
the Matrix record. It is reported (``INCONSISTENTE``,
``HourProgress.inconsistencies`` and a warning naming the Matrix) and never
corrected here.

``axis_indicator`` reads one axis for a compact list cell (Detalhes da turma):
a meter against a positive requirement, "NA" for a requirement of 0, the bare
hours when the requirement is unknown. The meter is filled by the approved
hours up to the requirement; the number shown is the approved hours.
"""

import logging
from dataclasses import dataclass

from app.student_matrix import get_effective_matrices_for_students, get_effective_matrix_for_student
from app.versioning.request_history import (
    AAC_ACTIVITY_TYPE,
    AEU_ACTIVITY_TYPE,
    list_exact_matrix_activity_catalogue,
)

logger = logging.getLogger(__name__)

APLICAVEL = "aplicavel"
NAO_APLICAVEL = "nao_aplicavel"
INDEFINIDO = "indefinido"
INCONSISTENTE = "inconsistente"
#: States whose requirement is unknown (never "NA", never progress).
UNKNOWN_STATES = frozenset({INDEFINIDO, INCONSISTENTE})

AXIS_AAC = "AAC"
AXIS_AEU = "AEU"
_AXIS_ACTIVITY_TYPE = {AXIS_AAC: AAC_ACTIVITY_TYPE, AXIS_AEU: AEU_ACTIVITY_TYPE}
_AXIS_TARGET_COLUMN = {
    AXIS_AAC: "horas_aac_obrigatorias",
    AXIS_AEU: "horas_extensao_obrigatorias",
}


@dataclass(frozen=True)
class AxisProgress:
    """Progress of one axis, or of the total over the applicable axes."""

    state: str
    #: Actual approved hours of this goal (0 unless APLICAVEL), untruncated.
    completed: float = 0.0
    #: Mandatory hours; None unless APLICAVEL (0 there means no target).
    target: float | None = None
    #: Whole percent of ``credited`` over ``target``, rounded down; None
    #: without a positive target.
    pct: int | None = None
    #: Hours credited toward the target (at most the target; for the total,
    #: the sum of each axis' own credited hours).
    credited: float = 0.0

    @property
    def has_target(self) -> bool:
        return self.state == APLICAVEL and bool(self.target)


@dataclass(frozen=True)
class HourProgress:
    aac: AxisProgress
    aeu: AxisProgress
    total: AxisProgress
    #: Axes whose Matrix states a positive target but offers no activity.
    inconsistencies: tuple[str, ...] = ()


def _target(matriz, axis: str) -> float:
    try:
        return max(0.0, float(matriz[_AXIS_TARGET_COLUMN[axis]] or 0))
    except (TypeError, ValueError):
        return 0.0


def credited_pct(credited: float, target: float) -> int | None:
    """Whole percent of ``credited`` over ``target``, rounded down; None without a target."""
    return int(credited * 100 // target) if target > 0 else None


def _applicable(completed: float, target: float, credited: float) -> AxisProgress:
    pct = credited_pct(credited, target)
    return AxisProgress(state=APLICAVEL, completed=completed, target=target, pct=pct, credited=credited)


def _progress_for_matrix(matriz, offered, completed_aac, completed_aeu) -> HourProgress:
    completed = {AXIS_AAC: float(completed_aac or 0), AXIS_AEU: float(completed_aeu or 0)}
    axes = {}
    inconsistencies = []
    for axis, activity_type in _AXIS_ACTIVITY_TYPE.items():
        target = _target(matriz, axis)
        if activity_type in offered:
            credited = min(completed[axis], target) if target > 0 else 0.0
            axes[axis] = _applicable(completed[axis], target, credited)
            continue
        if target > 0:
            axes[axis] = AxisProgress(state=INCONSISTENTE)
            inconsistencies.append(axis)
        else:
            axes[axis] = AxisProgress(state=NAO_APLICAVEL)

    applicable = [item for item in axes.values() if item.state == APLICAVEL]
    if inconsistencies:
        total = AxisProgress(state=INCONSISTENTE)
    elif applicable:
        # The goal is the sum of the stated targets; an axis without one shows
        # its own hours but cannot inflate the total percentage, and each axis
        # credits only up to its own target (no compensation between axes).
        with_target = [item for item in applicable if item.has_target]
        counted = with_target or applicable
        total = _applicable(
            sum(item.completed for item in counted),
            sum(item.target for item in with_target),
            sum(item.credited for item in with_target),
        )
    else:
        total = AxisProgress(state=NAO_APLICAVEL)
    return HourProgress(
        aac=axes[AXIS_AAC],
        aeu=axes[AXIS_AEU],
        total=total,
        inconsistencies=tuple(inconsistencies),
    )


def _offered_axes(conn, matriz_id) -> set:
    return {
        row["tipo_atividade"]
        for row in list_exact_matrix_activity_catalogue(conn, matriz_id)
    }


def _warn_inconsistencies(matriz, progress: HourProgress) -> None:
    for axis in progress.inconsistencies:
        logger.warning(
            "event=matrix_axis_target_without_activities matriz_id=%r axis=%s target=%r",
            matriz["id"],
            axis,
            _target(matriz, axis),
        )


_UNDEFINED = HourProgress(
    aac=AxisProgress(state=INDEFINIDO),
    aeu=AxisProgress(state=INDEFINIDO),
    total=AxisProgress(state=INDEFINIDO),
)


def read_matrix_hour_progress(conn, matriz) -> HourProgress:
    """The states of a Matrix itself (no hours): which axes it requires, does
    not apply, or leaves unknown. ``matriz`` None reads as ``INDEFINIDO``.
    Used where a group shares one Matrix (a class on the admin dashboard)."""
    if matriz is None:
        return _UNDEFINED
    return _progress_for_matrix(matriz, _offered_axes(conn, matriz["id"]), 0.0, 0.0)


def read_student_hour_progress(conn, aluno_id: int, *, completed_aac, completed_aeu) -> HourProgress:
    """The student's AAC, AEU and total hour progress under their Matrix.

    ``completed_aac`` and ``completed_aeu`` are the approved hours already read
    from the student's history; they are only counted, never rewritten.
    """
    matriz = get_effective_matrix_for_student(conn, aluno_id)
    if matriz is None:
        return _UNDEFINED
    progress = _progress_for_matrix(
        matriz, _offered_axes(conn, matriz["id"]), completed_aac, completed_aeu
    )
    _warn_inconsistencies(matriz, progress)
    return progress


def read_students_hour_progress(conn, completed_by_aluno) -> dict:
    """``read_student_hour_progress`` for several students at once.

    ``completed_by_aluno`` maps ``aluno_id`` to ``(completed_aac,
    completed_aeu)``. The Matrices are resolved in batches
    (``get_effective_matrices_for_students``, the single-student rule), the
    offered-axes catalogue is read once per Matrix, and an inconsistent Matrix
    is reported once -- the queries grow with the Matrices, not the roster.
    """
    matrices = get_effective_matrices_for_students(conn, completed_by_aluno)
    offered_by_matrix = {}
    result = {}
    for aluno_id, (completed_aac, completed_aeu) in completed_by_aluno.items():
        matriz = matrices[int(aluno_id)]
        if matriz is None:
            result[aluno_id] = _UNDEFINED
            continue
        first_sight = matriz["id"] not in offered_by_matrix
        if first_sight:
            offered_by_matrix[matriz["id"]] = _offered_axes(conn, matriz["id"])
        progress = _progress_for_matrix(
            matriz, offered_by_matrix[matriz["id"]], completed_aac, completed_aeu
        )
        if first_sight:
            _warn_inconsistencies(matriz, progress)
        result[aluno_id] = progress
    return result


#: Compact per-axis indicator of a student list (``axis_indicator``).
INDICATOR_PROGRESS = "progress"
INDICATOR_NA = "na"
INDICATOR_PLAIN = "plain"


@dataclass(frozen=True)
class AxisIndicator:
    """What one axis cell of a student list shows beside the approved hours.

    - ``INDICATOR_PROGRESS``: the Matrix offers the axis and requires
      ``required`` > 0 hours; ``fill_pct`` is approved / required, capped at
      100 (the approved hours themselves are never capped).
    - ``INDICATOR_NA``: the effective Matrix requires 0 hours for the axis
      (whether or not it lists activities of it): "NA", no meter.
    - ``INDICATOR_PLAIN``: the requirement is unknown -- no effective Matrix
      (``reason`` ``"sem_matriz"``) or a positive target on an axis the Matrix
      offers no activity of (``"matriz_inconsistente"``). The hours are shown
      without a meter; this is never read as "NA" nor as progress.
    """

    kind: str
    approved: float
    required: float | None = None
    fill_pct: float | None = None
    reason: str | None = None


def axis_indicator(progress: HourProgress, axis: str, approved) -> AxisIndicator:
    """The list indicator of ``axis`` for a student's ``progress``.

    ``approved`` is the approved-hours total the list already shows; the
    indicator only places it against the Matrix requirement.
    """
    approved = float(approved or 0)
    item = progress.aac if axis == AXIS_AAC else progress.aeu
    if item.state == INDEFINIDO:
        return AxisIndicator(kind=INDICATOR_PLAIN, approved=approved, reason="sem_matriz")
    if item.state == INCONSISTENTE:
        return AxisIndicator(kind=INDICATOR_PLAIN, approved=approved, reason="matriz_inconsistente")
    if item.state == NAO_APLICAVEL:
        return AxisIndicator(kind=INDICATOR_NA, approved=approved)
    if not item.has_target:
        return AxisIndicator(kind=INDICATOR_NA, approved=approved)
    fill = min(100.0, approved * 100.0 / item.target)
    return AxisIndicator(
        kind=INDICATOR_PROGRESS,
        approved=approved,
        required=item.target,
        fill_pct=fill,
    )


__all__ = [
    "APLICAVEL",
    "AXIS_AAC",
    "AXIS_AEU",
    "AxisIndicator",
    "AxisProgress",
    "HourProgress",
    "INCONSISTENTE",
    "INDEFINIDO",
    "INDICATOR_NA",
    "INDICATOR_PLAIN",
    "INDICATOR_PROGRESS",
    "NAO_APLICAVEL",
    "UNKNOWN_STATES",
    "axis_indicator",
    "credited_pct",
    "read_matrix_hour_progress",
    "read_student_hour_progress",
    "read_students_hour_progress",
]
