"""Tide predictions held at home. Nothing here needs Home Assistant or a network."""

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, NamedTuple

from .const import KEEP_DAYS, STEP_SECONDS

# The API returns both midnights of a request, so a tide right at midnight can
# arrive in two requests, a second or so apart.
_SAME_TIDE_SECONDS = 1800


class Extreme(NamedTuple):
    """A high or low tide."""

    time: int
    type: str
    height: float


@dataclass(slots=True)
class TideTable:
    """Predictions for one place, from today to `until`. Days are UTC days."""

    until: date | None = None
    extremes: list[Extreme] = field(default_factory=list)
    heights: dict[int, float] = field(default_factory=dict)

    def missing_from(self, today: date) -> date | None:
        """The first day to ask for, or None when two weeks are held."""
        if self.until is None or self.until < today:
            return today
        if self.until < today + timedelta(days=KEEP_DAYS):
            return self.until
        return None

    def add(
        self, extremes: list[Extreme], heights: dict[int, float], until: date
    ) -> None:
        """Add the days that follow the ones already held."""
        for tide in sorted(extremes):
            last = self.extremes[-1] if self.extremes else None
            if (
                last
                and last.type == tide.type
                and tide.time - last.time < _SAME_TIDE_SECONDS
            ):
                continue
            self.extremes.append(tide)
        self.heights.update(heights)
        self.until = until

    def forget_before(self, day: date) -> None:
        """Drop the days before `day`."""
        start = _midnight(day)
        self.extremes = [t for t in self.extremes if t.time >= start]
        self.heights = {t: h for t, h in self.heights.items() if t >= start}

    def next(self, now: float, kind: str | None = None) -> Extreme | None:
        """The next tide, or the next one that is "high" or "low"."""
        start = bisect_right(self.extremes, now, key=lambda t: t.time)
        return next((t for t in self.extremes[start:] if kind in (None, t.type)), None)

    def height_at(self, now: float) -> float | None:
        """The height between two half-hourly values, along a smooth curve."""
        left = int(now // STEP_SECONDS) * STEP_SECONDS
        b, c = self.heights.get(left), self.heights.get(left + STEP_SECONDS)
        if b is None or c is None:
            return None
        a = self.heights.get(left - STEP_SECONDS, 2 * b - c)
        d = self.heights.get(left + 2 * STEP_SECONDS, 2 * c - b)
        x = (now - left) / STEP_SECONDS
        return b + x / 2 * (
            c - a + x * (2 * a - 5 * b + 4 * c - d + x * (3 * (b - c) + d - a))
        )

    def as_dict(self) -> dict[str, Any]:
        """For storage."""
        return {
            "until": self.until and self.until.isoformat(),
            "extremes": [list(t) for t in self.extremes],
            "heights": sorted(self.heights.items()),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TideTable:
        """From storage."""
        return cls(
            until=data["until"] and date.fromisoformat(data["until"]),
            extremes=[Extreme(*t) for t in data["extremes"]],
            heights={int(t): h for t, h in data["heights"]},
        )


def _midnight(day: date) -> float:
    return datetime.combine(day, time.min, UTC).timestamp()
