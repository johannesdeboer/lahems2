"""Normalize supported forecast provider payloads without inventing missing quarters."""

from collections.abc import Mapping

from .energy import QUARTER, timestamp
from .model import numeric_value
from .shadow_plan import forecast
from .thermal import celsius


def entsoe_prices(attributes):
    """Read native quarter-hour ENTSO-e price starts and values."""
    rows = attributes.get("prices")
    if not rows:
        rows = [
            row for key in ("prices_today", "prices_tomorrow")
            if isinstance(day := attributes.get(key), (list, tuple)) for row in day
        ]
    if not isinstance(rows, (list, tuple)):
        return {}
    prices = []
    for row in rows:
        if isinstance(row, Mapping) and (start := timestamp(row.get("time"))) is not None:
            prices.append({
                "start": start.isoformat(), "end": (start + QUARTER).isoformat(),
                "price_per_kwh": row.get("price"),
            })
    result = forecast(prices, "price_per_kwh")
    # Without evidence of a quarter-hour series, don't interpret hourly starts as 15-minute prices.
    return result if any(start + QUARTER in result for start in result) else {}


def hourly_solar_power(response):
    """Convert each explicitly forecast hour in Wh to four equal average-W quarters."""
    energy = response.get("wh_period") if isinstance(response, Mapping) else None
    if not isinstance(energy, Mapping):
        return {}
    values = {}
    for stamp, amount in energy.items():
        start, wh = timestamp(stamp), numeric_value(amount)
        if start is None or start.minute % 15 or start.second or start.microsecond or wh is None or wh < 0:
            continue
        for quarter in range(4):
            key = start + quarter * QUARTER
            values[key] = None if key in values else wh
    return values


def tariff_binding(bindings, kind, *, use_override=True):
    """Use the configured tariff sensor if there is no explicit forecast."""
    return (bindings.get(f"{kind}_tariff_forecast") if use_override else None) or bindings.get(f"{kind}_price")


def hourly_outdoor_temperature(response, entity_id, unit):
    """Use each hourly weather temperature for its four quarter-hour slots."""
    entity = response.get(entity_id) if isinstance(response, Mapping) else None
    rows = entity.get("forecast") if isinstance(entity, Mapping) else None
    if not isinstance(rows, (list, tuple)):
        return {}
    values = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        start = timestamp(row.get("datetime"))
        temperature = celsius(row.get("temperature"), unit)
        if (
            start is None or start.minute % 15 or start.second or start.microsecond
            or temperature is None or not -60 <= temperature <= 55
        ):
            continue
        for quarter in range(4):
            key = start + quarter * QUARTER
            values[key] = None if key in values else temperature
    return values
