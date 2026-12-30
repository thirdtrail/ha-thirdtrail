"""The two Thirdtrail tide endpoints this integration needs."""

from dataclasses import dataclass
from datetime import date, datetime
from http import HTTPStatus
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from .tides import Extreme

BASE_URL = "https://thirdtrail.life/v1/tides"
_TIMEOUT = ClientTimeout(total=30)


class ThirdtrailError(Exception):
    """The request failed. Trying again later may work."""


class InvalidKey(ThirdtrailError):
    """The API key is wrong or revoked."""


class WrongProduct(InvalidKey):
    """The key works, but for another Thirdtrail API."""


class NoTide(ThirdtrailError):
    """The point is inland."""


class RateLimited(ThirdtrailError):
    """The plan's calls for this minute or day are used up."""

    def __init__(self, retry_after: int) -> None:
        """Remember how many seconds the server asks us to wait."""
        super().__init__(f"Call limit reached, retry in {retry_after} s")
        self.retry_after = retry_after


@dataclass(slots=True)
class Chunk:
    """Tides for a few days at one place. Times are Unix seconds."""

    extremes: list[Extreme]
    heights: dict[int, float]


class ThirdtrailClient:
    """Calls the tide API with one key."""

    def __init__(self, session: ClientSession, api_key: str) -> None:
        """Set up the client."""
        self._session = session
        self._headers = {"Authorization": f"Bearer {api_key}"}

    async def extremes(
        self, latitude: float, longitude: float, start: date, days: int
    ) -> list[Extreme]:
        """High and low tides from midnight UTC on `start`."""
        rows = await self._get("extremes", latitude, longitude, start, days)
        return [Extreme(_epoch(r["time"]), r["type"], r["height_m"]) for r in rows]

    async def chunk(
        self, latitude: float, longitude: float, start: date, days: int
    ) -> Chunk:
        """High and low tides, and the height every half hour."""
        extremes = await self.extremes(latitude, longitude, start, days)
        rows = await self._get("heights", latitude, longitude, start, days, step="30m")
        return Chunk(extremes, {_epoch(r["time"]): r["height_m"] for r in rows})

    async def _get(
        self,
        endpoint: str,
        latitude: float,
        longitude: float,
        start: date,
        days: int,
        **extra: str,
    ) -> list[dict[str, Any]]:
        params = {
            "lat": f"{latitude:.5f}",
            "lon": f"{longitude:.5f}",
            "start_date": start.isoformat(),
            "days": str(days),
            **extra,
        }
        try:
            async with self._session.get(
                f"{BASE_URL}/{endpoint}/",
                params=params,
                headers=self._headers,
                timeout=_TIMEOUT,
            ) as response:
                if response.status != HTTPStatus.OK:
                    raise _error(
                        response.status,
                        await response.text(),
                        response.headers.get("Retry-After"),
                    )
                return (await response.json())[endpoint]
        except (TimeoutError, ClientError, ValueError, KeyError) as err:
            raise ThirdtrailError(f"{type(err).__name__}: {err}") from err


def _epoch(time: str) -> int:
    return round(datetime.fromisoformat(time).timestamp())


def _error(status: int, body: str, retry_after: str | None) -> ThirdtrailError:
    """The API explains errors in English only, so two of them go by their text."""
    if status == HTTPStatus.UNAUTHORIZED:
        return InvalidKey("Invalid or revoked API key")
    if status == HTTPStatus.FORBIDDEN and "not authorised for this product" in body:
        return WrongProduct("This key belongs to another Thirdtrail API")
    if status == HTTPStatus.BAD_REQUEST and "inland" in body:
        return NoTide("The point is inland")
    if status == HTTPStatus.TOO_MANY_REQUESTS:
        wait = retry_after if retry_after and retry_after.isdecimal() else "60"
        return RateLimited(max(int(wait), 1))
    return ThirdtrailError(f"HTTP {status}: {body[:200]}")
