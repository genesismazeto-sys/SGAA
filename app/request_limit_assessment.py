"""Owner: whether a count of hours exceeds the frozen limits of one request's rule.

UI-B51. A student may submit, and an administrator may approve, beyond an
activity's semester or total limit -- but only after seeing the figures and
confirming. This module produces those figures and a check value
(``fingerprint``) that ties a confirmation to them: a confirmation made
against figures that changed since (another approval, other hours, another
activity or event semester) no longer matches and is refused by the server.
Hours are never truncated; counting stays in ``app.versioning.request_limits``.

Per applicable limit of the rule (the event's semester, the total):

- ``approved``  -- hours already approved under the exact rule, excluding this
  request;
- ``requested`` -- the hours the request asks for;
- ``proposed``  -- the hours about to be recorded (the administrator's
  decision, or the student's request);
- ``projected`` = approved + proposed; ``excess`` = projected - limit (>= 0).

Other open requests are not projected (they may still be refused).

An administrator's approval is assessed again inside its write transaction
(``assess_approval_under_lock``): the student row is locked first, so two
approvals of one student never both count the hours from before either was
written -- the second waits, then sees the first one's hours, and a
confirmation made against the old figures no longer matches.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
from dataclasses import dataclass
from typing import Iterable

from app.db import lock_student_requests
from app.presentation import format_semester_label
from app.versioning.request_history import list_approved_request_history
from app.versioning.request_limits import (
    SEMESTRAL,
    TOTAL,
    approved_hours_for_activity_rule,
    parse_event_date,
    semester_label_for_date,
)

#: Name of the form field / JSON key that carries a confirmation.
CONFIRMATION_FIELD = "confirmacao_limite"


def _num(value) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _hours(value) -> float:
    """Hours to assess: absent is 0; a non-finite count (NaN, inf) is refused.

    NaN compares false against every limit, so it would pass as "within".
    """
    if value is None or value == "":
        return 0.0
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite hours")
    return number


def _r(value: float) -> float:
    return round(float(value), 2)


@dataclass(frozen=True)
class LimitLine:
    kind: str  # SEMESTRAL or TOTAL
    limit: float
    approved: float
    requested: float
    proposed: float
    semester: str | None = None

    @property
    def projected(self) -> float:
        return _r(self.approved + self.proposed)

    @property
    def excess(self) -> float:
        return _r(max(0.0, self.projected - self.limit))

    @property
    def exceeded(self) -> bool:
        return self.projected > self.limit

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "semester": self.semester,
            "semester_label": format_semester_label(self.semester) if self.semester else None,
            "limit": self.limit,
            "approved": self.approved,
            "requested": self.requested,
            "proposed": self.proposed,
            "projected": self.projected,
            "excess": self.excess,
            "exceeded": self.exceeded,
        }


@dataclass(frozen=True)
class LimitAssessment:
    lines: tuple[LimitLine, ...]
    fingerprint: str
    #: The rule has a semester limit but the event date gives no semester.
    semester_unknown: bool = False

    @property
    def exceeded(self) -> bool:
        return any(line.exceeded for line in self.lines)

    def as_dict(self) -> dict:
        return {
            "exceeded": self.exceeded,
            "lines": [line.as_dict() for line in self.lines],
            "fingerprint": self.fingerprint,
        }


def _fingerprint(identity, rule, semester, requested, proposed, lines) -> str:
    material = {
        "request": str(identity),
        "rule": [
            getattr(rule, "atividade_base_id", None),
            getattr(rule, "atividade_versao_id", None),
            str(getattr(rule, "eixo", "") or ""),
            _num(getattr(rule, "limite_semestre", None)),
            _num(getattr(rule, "limite_total", None)),
        ],
        "semester": semester,
        "requested": requested,
        "proposed": proposed,
        "lines": [[l.kind, l.limit, l.approved, l.requested, l.proposed] for l in lines],
    }
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def assess_request_hours(
    history: Iterable,
    rule,
    *,
    data_evento,
    horas_solicitadas,
    horas_propostas,
    exclude_request_id: int | None = None,
    identity=None,
) -> LimitAssessment:
    """Assess ``horas_propostas`` against ``rule``'s frozen limits.

    ``history`` is the student's approved request history
    (``list_approved_request_history``); ``rule`` carries
    ``atividade_base_id``, ``eixo``, ``limite_semestre`` and ``limite_total``
    (a frozen snapshot rule). ``identity`` names the request in the
    fingerprint (its id, or a marker for a new one).
    """
    rows = list(history)
    requested = _r(_hours(horas_solicitadas))
    proposed = _r(_hours(horas_propostas))
    semester_limit = _num(getattr(rule, "limite_semestre", None))
    total_limit = _num(getattr(rule, "limite_total", None))
    semester = semester_label_for_date(parse_event_date(data_evento))
    common = dict(
        atividade_base_id=getattr(rule, "atividade_base_id", None),
        eixo=getattr(rule, "eixo", None),
        limite_semestre=getattr(rule, "limite_semestre", None),
        limite_total=getattr(rule, "limite_total", None),
        exclude_request_id=exclude_request_id,
    )
    lines: list[LimitLine] = []
    semester_unknown = False
    if semester_limit is not None:
        if semester is None:
            semester_unknown = True
        else:
            approved = approved_hours_for_activity_rule(rows, semester_label=semester, **common)
            lines.append(LimitLine(SEMESTRAL, semester_limit, _r(approved), requested, proposed, semester))
    if total_limit is not None:
        approved = approved_hours_for_activity_rule(rows, **common)
        lines.append(LimitLine(TOTAL, total_limit, _r(approved), requested, proposed))
    identity = exclude_request_id if identity is None else identity
    return LimitAssessment(
        lines=tuple(lines),
        fingerprint=_fingerprint(identity, rule, semester, requested, proposed, lines),
        semester_unknown=semester_unknown,
    )


def confirmation_matches(assessment: LimitAssessment, posted) -> bool:
    """Whether ``posted`` confirms exactly these figures (constant time)."""
    return hmac.compare_digest(str(posted or "").strip(), assessment.fingerprint)


def needs_confirmation(assessment: LimitAssessment, posted) -> bool:
    """An exceeding assessment not confirmed against its current figures."""
    return assessment.exceeded and not confirmation_matches(assessment, posted)


class ApprovalRequestChanged(Exception):
    """The request changed after the page read it; nothing written.

    ``edited``: the guarded UPDATE matched no row, so hours, date or
    classification changed between the assessment and the write.
    """

    def __init__(self, *, edited: bool = False):
        super().__init__("request changed")
        self.edited = edited


class ApprovalEventDateInvalid(Exception):
    """A semester limit applies but the event date gives no semester."""


@dataclass(frozen=True)
class LockedApproval:
    """An approval assessed under the student lock, and the row it was assessed on.

    The caller's UPDATE must carry ``guard_sql`` / ``guard_params`` in its
    WHERE clause: the hours and date assessed are the hours and date written
    (a concurrent edit makes it match no row, never an unassessed approval).
    """

    assessment: LimitAssessment
    horas_solicitadas: float
    data_evento: object

    @property
    def guard_sql(self) -> str:
        date = "data_evento IS NULL" if self.data_evento is None else "data_evento = ?"
        return f" AND horas_solicitadas = ? AND {date}"

    @property
    def guard_params(self) -> list:
        params = [self.horas_solicitadas]
        if self.data_evento is not None:
            params.append(self.data_evento)
        return params


class LimitConfirmationRequired(Exception):
    """Over a limit without a confirmation of the current figures; nothing written."""

    def __init__(self, assessment: LimitAssessment, *, stale: bool):
        super().__init__("limit confirmation required")
        self.assessment = assessment
        self.stale = stale


def assess_approval_under_lock(
    conn,
    *,
    request_id: int,
    aluno_id: int,
    atividade_versao_id,
    regra_snapshot_json,
    rule,
    horas_propostas,
    posted_confirmation,
) -> LockedApproval:
    """Lock the student, re-read the request and assess an approval; raise to refuse.

    Called inside the caller's ``write_transaction``, before its UPDATE (lock
    order: student row, then the request row). ``atividade_versao_id`` and
    ``regra_snapshot_json`` are what the decision was made on: a request
    reclassified since raises ``ApprovalRequestChanged``. ``horas_propostas``
    ``None`` is a full approval: the request's own hours, as re-read here --
    never the hours an earlier read saw. Over a limit, a missing or
    non-matching ``posted_confirmation`` raises ``LimitConfirmationRequired``
    (``stale`` when one was posted).
    """
    lock_student_requests(conn, aluno_id)
    current = conn.execute(
        "SELECT atividade_versao_id, regra_snapshot_json, data_evento, horas_solicitadas "
        "FROM requisicoes WHERE id = ?",
        (request_id,),
    ).fetchone()
    if (
        current is None
        or current["atividade_versao_id"] != atividade_versao_id
        or current["regra_snapshot_json"] != regra_snapshot_json
    ):
        raise ApprovalRequestChanged()
    assessment = assess_request_hours(
        list_approved_request_history(conn, aluno_id=aluno_id),
        rule,
        data_evento=current["data_evento"],
        horas_solicitadas=current["horas_solicitadas"],
        horas_propostas=current["horas_solicitadas"] if horas_propostas is None else horas_propostas,
        exclude_request_id=request_id,
        identity=request_id,
    )
    if assessment.semester_unknown:
        raise ApprovalEventDateInvalid()
    if needs_confirmation(assessment, posted_confirmation):
        raise LimitConfirmationRequired(assessment, stale=bool(str(posted_confirmation or "").strip()))
    return LockedApproval(assessment, current["horas_solicitadas"], current["data_evento"])


__all__ = [
    "CONFIRMATION_FIELD",
    "ApprovalEventDateInvalid",
    "ApprovalRequestChanged",
    "LimitAssessment",
    "LimitConfirmationRequired",
    "LimitLine",
    "LockedApproval",
    "assess_approval_under_lock",
    "assess_request_hours",
    "confirmation_matches",
    "needs_confirmation",
]
