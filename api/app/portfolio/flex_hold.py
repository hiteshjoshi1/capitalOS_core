"""When scheduled IBKR Flex imports must hold off (#517, D-121).

A failed import normally retries every SCHEDULER_RETRY_MINUTES. Two IBKR answers make
that harmful: an expired token (1012) never works again, and retrying it leads to "too
many failed attempts" (1025), which can still be returned after the token is renewed.

The state is read from ``job_runs``, not kept in memory, so an API restart doesn't start
the retries again. A failed import records IBKR's error code and a one-way fingerprint of
the token it used (never the token). The token is one setting for the whole server, so a
hold applies to every IBKR account. Only failures since the last import that got through,
with the token in use now, count: a new token or a good import ends the hold.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.catchup import coerce_utc
from app.core.job_runs import JOB_IBKR_FLEX, STATUS_FAILED
from app.portfolio.ibkr_flex import (
    FLEX_ERROR_TOKEN_EXPIRED,
    FLEX_ERROR_TOO_MANY_FAILURES,
    IbkrFlexResponseError,
    _first_env_value,
)

# IBKR doesn't publish how long 1025 lasts.
TOO_MANY_FAILURES_WAIT = timedelta(hours=24)


@dataclass(frozen=True)
class FlexHold:
    reason: str  # an FLEX_ERROR_* code
    until: datetime | None  # None: until the token is replaced


def token_fingerprint() -> str | None:
    """Tells one token from another without revealing it (a token is about 80 random bits)."""
    token = _first_env_value("IBKR_FLEX_TOKEN", "IBKR_TOKEN")
    return hashlib.sha256(f"ibkr-flex:{token}".encode()).hexdigest()[:16] if token else None


def failure_details(error: BaseException) -> dict[str, Any]:
    """What a failed import records in ``job_runs.details`` for ``current_hold``."""
    code = error.error_code if isinstance(error, IbkrFlexResponseError) else None
    return {"flex_error_code": code, "flex_token": token_fingerprint()} if code else {}


def _details(value: Any) -> dict[str, Any]:
    if isinstance(value, str):  # SQLite returns the JSON as text
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def current_hold(db: Session, now: datetime) -> FlexHold | None:
    """Why scheduled Flex imports must not run at ``now``, or None when they may."""
    fingerprint = token_fingerprint()
    if fingerprint is None:
        return None
    rows = db.execute(
        text(
            """
            SELECT finished_at, details
            FROM job_runs
            WHERE job = :job AND status = :failed
              AND id > COALESCE((SELECT MAX(id) FROM job_runs WHERE job = :job AND status <> :failed), 0)
            ORDER BY id DESC
            """
        ),
        {"job": JOB_IBKR_FLEX, "failed": STATUS_FAILED},
    ).fetchall()
    refused_until: datetime | None = None
    for finished_at, raw in rows:
        details = _details(raw)
        if details.get("flex_token") != fingerprint:
            continue
        code = details.get("flex_error_code")
        if code == FLEX_ERROR_TOKEN_EXPIRED:
            return FlexHold(FLEX_ERROR_TOKEN_EXPIRED, None)
        if code == FLEX_ERROR_TOO_MANY_FAILURES and refused_until is None:
            finished = coerce_utc(finished_at)
            refused_until = finished + TOO_MANY_FAILURES_WAIT if finished else None
    if refused_until is not None and now < refused_until:
        return FlexHold(FLEX_ERROR_TOO_MANY_FAILURES, refused_until)
    return None
