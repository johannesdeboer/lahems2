"""Store forecasts locally and fetch actual battery values from Recorder."""


from homeassistant.components.recorder import get_instance, history
from homeassistant.helpers.storage import Store

from .battery_review import RECORDER_SETTLE, RETENTION, compare_predictions, freeze_prediction, state_of_charge
from .const import BATTERIES, DOMAIN
from .energy import timestamp, watts
from .recorder_series import RecordedSeries


def battery_predictions_store_key(entry_id):
    """Get the store key for battery predictions."""
    return f"{DOMAIN}.{entry_id}.battery_predictions"


class BatteryRecorder:
    """Own only forecast records; measured values stay in Recorder."""

    def __init__(self, hass, entry, profile):
        self.hass = hass
        self.profile = profile
        self.store = Store(hass, 1, battery_predictions_store_key(entry.entry_id))
        self.predictions = {}

    async def async_load(self):
        self.predictions = await self.store.async_load() or {}

    def sources(self, energy):
        return [{
            "soc": battery["soc_entity_id"], "power": battery["power_entity_id"],
            "sign": -1 if config.get("power_sign") == "positive_discharge" else 1,
            "capacity": battery["capacity_kwh"],
        } for battery, config in zip(energy["batteries"], self.profile.get(BATTERIES, ()), strict=True)]

    async def async_freeze(self, plan, energy, now):
        forecasts = {end: row for end, row in self.predictions.items() if timestamp(end) >= now - RETENTION}
        freeze_prediction(plan, self.sources(energy), now, forecasts)
        if forecasts != self.predictions:
            await self.store.async_save(forecasts)
            self.predictions = forecasts

    async def async_compare(self, energy, now):
        sources = self.sources(energy)
        elapsed = {end: row for end, row in self.predictions.items()
                   if now - RETENTION <= timestamp(end) <= now - RECORDER_SETTLE}
        if not elapsed:
            return []
        return await get_instance(self.hass).async_add_executor_job(self._compare, elapsed, sources, now)

    def _compare(self, elapsed, sources, now):
        ids = sorted({row[key] for prediction in elapsed.values()
                      for row in prediction["batteries"] for key in ("soc", "power")})
        start = min(timestamp(row["start"]) for row in elapsed.values())
        states = history.get_significant_states(
            self.hass, start, now, ids, significant_changes_only=False,
        )

        def soc_series(values):
            return RecordedSeries(values, lambda state: state_of_charge(state.state)
                           if state.attributes.get("unit_of_measurement") == "%" else None)

        def power_series(values):
            return RecordedSeries(values, lambda state: watts(state.state, state.attributes.get("unit_of_measurement")))

        return compare_predictions(elapsed, states, soc_series, power_series, now, sources)
