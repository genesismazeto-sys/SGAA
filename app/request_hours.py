"""The hours a request may carry, as typed on any form or sheet.

One reading for every path that writes a request's hours -- the student's
submission and edit, the administrator's creation, edit and partial approval,
the limits preflight and the spreadsheet import (ACAD-PROGRESS-03): a finite
number, zero or more. NaN would compare false against every limit and pass as
"within"; an infinite count (``inf``, or an overflow such as ``1e309``) would be
stored as hours. Each caller keeps its own refusal message.
"""

import math


def requested_hours(raw) -> float | None:
    """``raw`` as hours, or ``None`` when it is not a finite number >= 0."""
    if raw is None or isinstance(raw, bool):
        return None
    try:
        hours = float(str(raw).strip()) if isinstance(raw, str) else float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(hours) or hours < 0:
        return None
    return hours


__all__ = ["requested_hours"]
