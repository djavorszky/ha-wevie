"""wevie's Home Assistant API: GET /api/home-assistant with a read-only key.

The summary's shape is the contract between wevie and this integration. parse_summary reads it strictly, so a change
on wevie's side that this integration does not understand fails loudly (and in tests) instead of showing wrong
figures. Fields wevie adds later are ignored. The same shape is described in tests/contract/summary.schema.json.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import re
from typing import Any

import aiohttp

from .const import API_PATH

KEY_PATTERN = re.compile(r"wevie_ha_[a-f0-9]{64}")
TIMEOUT = aiohttp.ClientTimeout(total=30)


class WevieError(Exception):
    """Something went wrong talking to wevie."""


class WevieConnectionError(WevieError):
    """wevie could not be reached, or answered with a server error."""


class WevieAuthError(WevieError):
    """wevie did not accept the key (401): it was revoked or mistyped."""


class WeviePlanError(WevieError):
    """The account is on the Free plan (403); Home Assistant is part of wevie Plus."""


class WevieResponseError(WevieError):
    """wevie answered with something this integration does not understand."""


def extract_key(text: str) -> str | None:
    """The key in whatever was pasted: the bare key, `Bearer …`, or the whole secrets.yaml line."""
    match = KEY_PATTERN.search(text or "")
    return match.group(0) if match else None


def normalize_url(url: str) -> str:
    """https://host, without a trailing slash or the API path, so either can be pasted."""
    url = (url or "").strip().rstrip("/")
    if url.endswith(API_PATH):
        url = url[: -len(API_PATH)]
    if not re.match(r"^https?://[^/\s]+(/[^\s]*)?$", url):
        raise ValueError("not an http(s) address")
    return url


@dataclass(frozen=True, slots=True)
class LastCharge:
    started_at: datetime | None
    ended_at: datetime
    energy_kwh: float | None
    cost: float | None
    soc_start: int | None
    soc_end: int | None
    provider: str | None


@dataclass(frozen=True, slots=True)
class LastRefuel:
    at: datetime
    quantity: float | None
    unit: str
    cost: float | None
    provider: str | None


@dataclass(frozen=True, slots=True)
class Month:
    charges: int
    energy_kwh: float
    charging_cost: float
    price_per_kwh: float | None
    refuels: int
    fuel_quantity: float
    fuel_cost: float
    expenses: float
    total_cost: float


@dataclass(frozen=True, slots=True)
class Maintenance:
    status: str
    due_on: date | None
    days_left: int | None
    due_odometer: float | None
    distance_left: float | None
    forecast_on: date | None


@dataclass(frozen=True, slots=True)
class Vehicle:
    id: int
    name: str
    powertrain: str
    can_charge: bool
    can_refuel: bool
    odometer: float | None
    odometer_unit: str
    odometer_at: datetime | None
    charging: bool
    charge_started_at: datetime | None
    charge_soc_start: int | None
    last_charge: LastCharge | None
    last_refuel: LastRefuel | None
    month: Month
    maintenance: Maintenance


@dataclass(frozen=True, slots=True)
class Summary:
    currency: str
    time_zone: str
    month: str
    updated_at: datetime
    vehicles: dict[str, Vehicle]


MAINTENANCE_STATUSES = ("due", "soon", "later", "none")
ODOMETER_UNITS = ("km", "mi")


class _Reader:
    """Typed reads from one JSON object, naming the path on failure."""

    def __init__(self, data: Any, path: str) -> None:
        if not isinstance(data, dict):
            raise WevieResponseError(f"{path or 'answer'} is not an object")
        self.data = data
        self.path = path

    def _get(self, key: str, nullable: bool) -> Any:
        if key not in self.data:
            raise WevieResponseError(f"{self._at(key)} is missing")
        value = self.data[key]
        if value is None and not nullable:
            raise WevieResponseError(f"{self._at(key)} is null")
        return value

    def _at(self, key: str) -> str:
        return f"{self.path}.{key}" if self.path else key

    def _fail(self, key: str, what: str) -> WevieResponseError:
        return WevieResponseError(f"{self._at(key)} is not {what}: {self.data[key]!r}")

    def str(self, key: str, nullable: bool = False) -> Any:
        value = self._get(key, nullable)
        if value is not None and not isinstance(value, str):
            raise self._fail(key, "a string")
        return value

    def bool(self, key: str) -> bool:
        value = self._get(key, False)
        if not isinstance(value, bool):
            raise self._fail(key, "true or false")
        return value

    def number(self, key: str, nullable: bool = False) -> Any:
        value = self._get(key, nullable)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
            raise self._fail(key, "a number")
        return value

    def int(self, key: str, nullable: bool = False) -> Any:
        value = self.number(key, nullable)
        if value is not None and value != int(value):
            raise self._fail(key, "a whole number")
        return None if value is None else int(value)

    def instant(self, key: str, nullable: bool = False) -> Any:
        value = self.str(key, nullable)
        if value is None:
            return None
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            raise self._fail(key, "a time") from None
        if parsed.tzinfo is None:
            raise self._fail(key, "a time with a zone")
        return parsed

    def day(self, key: str, nullable: bool = False) -> Any:
        value = self.str(key, nullable)
        if value is None:
            return None
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise self._fail(key, "a date") from None

    def month(self, key: str) -> str:
        value = self.str(key)
        if not re.fullmatch(r"\d{4}-\d{2}", value):
            raise self._fail(key, "a month (YYYY-MM)")
        return value

    def choice(self, key: str, options: tuple[str, ...]) -> str:
        value = self.str(key)
        if value not in options:
            raise self._fail(key, f"one of {', '.join(options)}")
        return value

    def has(self, key: str) -> bool:
        """For fields wevie added later: a wevie from before them leaves them out, which reads as unknown."""
        return key in self.data

    def object(self, key: str, nullable: bool = False) -> _Reader | None:
        value = self._get(key, nullable)
        return None if value is None else _Reader(value, self._at(key))


def _last_charge(r: _Reader | None) -> LastCharge | None:
    if r is None:
        return None
    return LastCharge(
        started_at=r.instant("startedAt", True) if r.has("startedAt") else None,
        ended_at=r.instant("endedAt"),
        energy_kwh=r.number("energyKwh", True),
        cost=r.number("cost", True),
        soc_start=r.int("socStart", True) if r.has("socStart") else None,
        soc_end=r.int("socEnd", True),
        provider=r.str("provider", True),
    )


def _last_refuel(r: _Reader | None) -> LastRefuel | None:
    if r is None:
        return None
    return LastRefuel(
        at=r.instant("at"),
        quantity=r.number("quantity", True),
        unit=r.str("unit"),
        cost=r.number("cost", True),
        provider=r.str("provider", True),
    )


def _month(r: _Reader) -> Month:
    return Month(
        charges=r.int("charges"),
        energy_kwh=r.number("energyKwh"),
        charging_cost=r.number("chargingCost"),
        price_per_kwh=r.number("pricePerKwh", True),
        refuels=r.int("refuels"),
        fuel_quantity=r.number("fuelQuantity"),
        fuel_cost=r.number("fuelCost"),
        expenses=r.number("expenses"),
        total_cost=r.number("totalCost"),
    )


def _maintenance(r: _Reader) -> Maintenance:
    return Maintenance(
        status=r.choice("status", MAINTENANCE_STATUSES),
        due_on=r.day("dueOn", True),
        days_left=r.int("daysLeft", True),
        due_odometer=r.number("dueOdometer", True),
        distance_left=r.number("distanceLeft", True),
        forecast_on=r.day("forecastOn", True),
    )


def _vehicle(r: _Reader) -> Vehicle:
    month = r.object("month")
    maintenance = r.object("maintenance")
    assert month is not None and maintenance is not None  # not nullable
    return Vehicle(
        id=r.int("id"),
        name=r.str("name"),
        powertrain=r.str("powertrain"),
        can_charge=r.bool("canCharge"),
        can_refuel=r.bool("canRefuel"),
        odometer=r.number("odometer", True),
        odometer_unit=r.choice("odometerUnit", ODOMETER_UNITS),
        odometer_at=r.instant("odometerAt", True),
        charging=r.bool("charging"),
        charge_started_at=r.instant("chargeStartedAt", True),
        charge_soc_start=r.int("chargeSocStart", True),
        last_charge=_last_charge(r.object("lastCharge", True)),
        last_refuel=_last_refuel(r.object("lastRefuel", True)),
        month=_month(month),
        maintenance=_maintenance(maintenance),
    )


def parse_summary(data: Any) -> Summary:
    """The summary from wevie's JSON, or WevieResponseError naming the first field that does not fit."""
    r = _Reader(data, "")
    vehicles = r.object("vehicles")
    assert vehicles is not None
    parsed: dict[str, Vehicle] = {}
    for key in vehicles.data:
        vehicle = _vehicle(_Reader(vehicles.data[key], f"vehicles.{key}"))
        if str(vehicle.id) != key:
            raise WevieResponseError(f"vehicles.{key} has id {vehicle.id}")
        parsed[key] = vehicle
    return Summary(
        currency=r.str("currency"),
        time_zone=r.str("timeZone"),
        month=r.month("month"),
        updated_at=r.instant("updatedAt"),
        vehicles=parsed,
    )


class WevieClient:
    """Reads the summary from one wevie with one key."""

    def __init__(self, session: aiohttp.ClientSession, url: str, key: str) -> None:
        self._session = session
        self.base_url = url
        self._url = f"{url}{API_PATH}"
        self._key = key

    async def summary(self) -> Summary:
        try:
            async with self._session.get(
                self._url,
                headers={"Authorization": f"Bearer {self._key}", "Accept": "application/json"},
                timeout=TIMEOUT,
            ) as response:
                if response.status == 401:
                    raise WevieAuthError("wevie did not accept the key")
                if response.status == 403:
                    raise WeviePlanError("Home Assistant is part of wevie Plus")
                if response.status == 429 or response.status >= 500:
                    raise WevieConnectionError(f"wevie answered {response.status}")
                if response.status != 200:
                    raise WevieResponseError(f"wevie answered {response.status}")
                try:
                    data = await response.json()
                except (aiohttp.ContentTypeError, ValueError) as err:
                    raise WevieResponseError("wevie did not answer with JSON") from err
        except (TimeoutError, aiohttp.ClientError) as err:
            raise WevieConnectionError(str(err) or type(err).__name__) from err
        return parse_summary(data)
