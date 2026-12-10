import datetime as dt

from morning_brief.cli import skip_reason
from morning_brief.store import Store


def at(hour_utc: int) -> dt.datetime:
    return dt.datetime(2026, 12, 10, hour_utc, 0, tzinfo=dt.UTC)  # winter: Jerusalem is UTC+2


def test_skips_before_the_hour_and_runs_when_late() -> None:
    store = Store(":memory:")
    assert "before 07:00" in skip_reason(store, "2026-12-10", ("file",), 7, at(4))
    assert skip_reason(store, "2026-12-10", ("file",), 7, at(5)) is None
    assert skip_reason(store, "2026-12-10", ("file",), 7, at(17)) is None  # hours late still produces the issue


def test_skips_only_when_every_channel_was_delivered() -> None:
    store = Store(":memory:")
    store.record_delivery("run-2026-12-10", "file", "run-2026-12-10:file")
    assert "already delivered" in skip_reason(store, "2026-12-10", ("file",), 7, at(9))
    assert skip_reason(store, "2026-12-10", ("file", "email"), 7, at(9)) is None
