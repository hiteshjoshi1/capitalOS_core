"""Scheduled IBKR Flex imports hold off when IBKR can't accept a request (#517). Synthetic data only."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.catchup import RetryGate
from app.core.job_runs import JOB_IBKR_FLEX, record_job_run
from app.portfolio import flex_hold
from app.portfolio import scheduler as portfolio_scheduler
from app.portfolio.ibkr_flex import (
    IbkrFlexClient,
    IbkrFlexResponseError,
    IbkrFlexTokenExpired,
    IbkrFlexTooManyFailures,
)
from app.services import inbox as ib
from tests.test_job_runs import _runs, _seed_flex_accounts

UTC = timezone.utc
OLD_TOKEN = "111122223333444455556666"
NEW_TOKEN = "999988887777666655554444"


@pytest.fixture(autouse=True)
def _token(monkeypatch):
    monkeypatch.setenv("IBKR_FLEX_TOKEN", OLD_TOKEN)
    monkeypatch.delenv("IBKR_TOKEN", raising=False)


def _xml(code: str, message: str) -> str:
    return (
        "<FlexStatementResponse><Status>Fail</Status>"
        f"<ErrorCode>{code}</ErrorCode><ErrorMessage>{message}</ErrorMessage></FlexStatementResponse>"
    )


def _record(db_engine, status: str, error: Exception | None = None, at: datetime | None = None) -> None:
    at = at or datetime.now(tz=UTC)
    with Session(db_engine) as db:
        record_job_run(
            db, job=JOB_IBKR_FLEX, scope="account:301", trigger="scheduled", status=status, started_at=at,
            finished_at=at, error=error, details=flex_hold.failure_details(error) if error else None,
        )


def _hold(db_engine, now: datetime | None = None):
    with Session(db_engine) as db:
        return flex_hold.current_hold(db, now or datetime.now(tz=UTC))


@pytest.mark.parametrize("parse", [IbkrFlexClient._extract_reference_code, IbkrFlexClient._raise_if_not_ready])
def test_ibkr_error_codes_become_their_own_errors(parse):
    with pytest.raises(IbkrFlexTokenExpired, match="token has expired.*generate a new token.*IBKR_FLEX_TOKEN"):
        parse(_xml("1012", "Token has expired."))
    with pytest.raises(IbkrFlexTooManyFailures, match="too many failed attempts"):
        parse(_xml("1025", "Too many failed attempts. Please review your configuration."))
    with pytest.raises(IbkrFlexResponseError, match="did not return success: 1020 Invalid request") as other:
        parse(_xml("1020", "Invalid request"))
    assert type(other.value) is IbkrFlexResponseError and other.value.error_code == "1020"


def test_expired_token_holds_until_the_token_changes(db_engine, monkeypatch):
    long_ago = datetime.now(tz=UTC) - timedelta(days=30)
    _record(db_engine, "failed", IbkrFlexTokenExpired(), at=long_ago)
    assert _hold(db_engine) == flex_hold.FlexHold("1012", None)
    # A later 1025 or network error with the same token doesn't hide the cause.
    _record(db_engine, "failed", IbkrFlexTooManyFailures())
    _record(db_engine, "failed", RuntimeError("no network"))
    assert _hold(db_engine).reason == "1012"
    monkeypatch.setenv("IBKR_FLEX_TOKEN", NEW_TOKEN)
    assert _hold(db_engine) is None


def test_a_good_import_ends_the_hold(db_engine):
    _record(db_engine, "failed", IbkrFlexTokenExpired())
    _record(db_engine, "success")
    assert _hold(db_engine) is None


def test_too_many_failures_waits_a_day_and_other_errors_do_not_hold(db_engine):
    at = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)
    _record(db_engine, "failed", RuntimeError("no network"), at=at)
    assert _hold(db_engine, at) is None
    _record(db_engine, "failed", IbkrFlexTooManyFailures(), at=at)
    assert _hold(db_engine, at + timedelta(hours=23)) == flex_hold.FlexHold("1025", at + timedelta(hours=24))
    assert _hold(db_engine, at + timedelta(hours=24)) is None


def test_scheduler_asks_once_with_an_expired_token_even_after_restarts(db_engine, monkeypatch):
    _seed_flex_accounts(db_engine, legacy_ids=(301, 302))
    calls: list[int] = []
    outcome: list[Exception | None] = [IbkrFlexTokenExpired()]

    def fake_import(db, *, current_user_id, legacy_account_id, cutover_date=None):
        calls.append(legacy_account_id)
        if outcome[0] is not None:
            raise outcome[0]
        return {"report_date_to": date.today().isoformat(), "import_run_id": 1}

    monkeypatch.setattr(portfolio_scheduler, "run_ibkr_flex_import_from_config", fake_import)
    monkeypatch.setattr(portfolio_scheduler, "refresh_dirty_rollups_after_job", lambda db, job: None)

    def restart_and_check():
        monkeypatch.setattr(portfolio_scheduler, "_retry_gate", RetryGate())
        portfolio_scheduler._run_if_due()

    restart_and_check()
    restart_and_check()
    assert calls == [301]  # one account asked: the token is shared, so 302 would fail the same way
    (run,) = _runs(db_engine, JOB_IBKR_FLEX)
    assert OLD_TOKEN not in str(run)

    monkeypatch.setenv("IBKR_FLEX_TOKEN", NEW_TOKEN)
    outcome[0] = None
    restart_and_check()
    assert calls == [301, 301, 302]

    # A temporary error keeps today's behaviour: tried again after the gap (here: a restart).
    outcome[0] = RuntimeError("no network")
    restart_and_check()
    restart_and_check()
    assert calls == [301, 301, 302] + [301, 302] * 2


def test_inbox_item_replaces_the_items_the_expired_token_causes(client, db_engine):
    def inbox():
        return {i["id"]: i for i in client.get("/operations/inbox").json()["items"]}

    _seed_flex_accounts(db_engine, legacy_ids=(301,))
    with db_engine.begin() as conn:
        conn.execute(text("UPDATE accounts SET user_id = 1 WHERE id = 301"))
    for _ in range(3):
        _record(db_engine, "failed", IbkrFlexTokenExpired())
    items = inbox()
    item = items["ibkr_token_expired"]
    assert (item["kind"], item["severity"], item["title"]) == (
        "ibkr_token_expired", "high", "IBKR token expired, renew it",
    )
    assert "generate a new token" in item["detail"] and item["action"] is None
    assert "job:ibkr_flex" not in items and "source:account:301" not in items
    _record(db_engine, "failed", IbkrFlexTooManyFailures())
    assert "ibkr_token_expired" in inbox()
    _record(db_engine, "success")
    assert "ibkr_token_expired" not in inbox()


def test_no_inbox_item_without_a_flex_account(db_engine):
    _record(db_engine, "failed", IbkrFlexTokenExpired())
    with Session(db_engine) as db:
        assert ib._ibkr_token_items(db, {"sources": [{"kind": "bank_statement"}]}) == []
