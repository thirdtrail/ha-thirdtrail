"""The tide table, on tides saved from the real API."""

from datetime import UTC, date, datetime, timedelta

import pytest

from custom_components.thirdtrail.api import _epoch
from custom_components.thirdtrail.tides import Extreme, TideTable

from .conftest import recorded

DAY = date(2027, 3, 1)


def at(hour: int, minute: int = 0) -> float:
    return datetime(2027, 3, 1, hour, minute, tzinfo=UTC).timestamp()


@pytest.fixture
def table() -> TideTable:
    rows = recorded("extremes")["extremes"]
    table = TideTable()
    table.add(
        [Extreme(_epoch(r["time"]), r["type"], r["height_m"]) for r in rows],
        {_epoch(r["time"]): r["height_m"] for r in recorded("heights")["heights"]},
        DAY + timedelta(days=2),
    )
    return table


def test_next_tide(table: TideTable) -> None:
    high = table.next(at(9, 10), "high")
    assert (high.type, high.height) == ("high", 0.827)
    assert high.time == datetime(2027, 3, 1, 10, 1, 40, tzinfo=UTC).timestamp()
    assert table.next(at(9, 10)) == high
    assert table.next(at(9, 10), "low").time > high.time
    assert table.next(high.time).type == "low", "a tide that is now has passed"
    assert table.next(at(0) + 3 * 86400) is None


def test_height_between_samples_meets_the_tides_themselves(table: TideTable) -> None:
    """High and low water fall between the half hours, where a straight line is off."""
    for tide in table.extremes:
        assert table.height_at(tide.time) == pytest.approx(tide.height, abs=0.005)
    assert table.height_at(at(0)) == 0.335
    assert table.height_at(at(0) - 1) is None
    assert table.height_at(at(0) + 2 * 86400 + 1) is None


def test_days_are_asked_for_in_order() -> None:
    table = TideTable()
    assert table.missing_from(DAY) == DAY
    table.until = DAY + timedelta(days=2)
    assert table.missing_from(DAY) == DAY + timedelta(days=2)
    assert table.missing_from(DAY + timedelta(days=5)) == DAY + timedelta(days=5)
    table.until = DAY + timedelta(days=14)
    assert table.missing_from(DAY) is None
    assert table.missing_from(DAY + timedelta(days=1)) == DAY + timedelta(days=14)


def test_a_tide_at_midnight_is_kept_once() -> None:
    table = TideTable()
    midnight = int(at(0)) + 86400
    table.add([Extreme(midnight, "high", 2.0)], {}, DAY + timedelta(days=1))
    table.add(
        [Extreme(midnight + 1, "high", 2.0), Extreme(midnight + 22000, "low", -2.0)],
        {},
        DAY + timedelta(days=2),
    )
    assert [t.type for t in table.extremes] == ["high", "low"]


def test_storage_round_trip_and_old_days(table: TideTable) -> None:
    again = TideTable.from_dict(table.as_dict())
    assert again == table
    again.forget_before(DAY + timedelta(days=1))
    assert min(again.heights) == at(0) + 86400
    assert again.extremes[0].time > at(0) + 86400
