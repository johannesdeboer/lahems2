"""Fit and simulate a single heated zone at quarter-hour resolution."""

from dataclasses import dataclass
from datetime import datetime

from .energy import QUARTER
from .model import numeric_value

HEAT_SHIFT = "planning_heat_shift"
COMFORT_TOLERANCE = "planning_comfort_tolerance_c"
DEFAULT_TOLERANCE = 0.5
HORIZON_QUARTERS = 24


def celsius(value, unit):
    """Normalize a usable temperature to Celsius."""
    value = numeric_value(value)
    if value is None:
        return None
    if unit == "°C":
        return value
    if unit == "°F":
        return (value - 32) * 5 / 9
    if unit == "K":
        return value - 273.15
    return None


@dataclass(frozen=True)
class Observation:
    start: datetime
    indoor_c: float
    outdoor_c: float
    heat_w: float
    end_c: float


@dataclass(frozen=True)
class ThermalModel:
    loss: float
    gain_per_kw: float
    max_power_w: float
    validation_mae_c: float
    sample_count: int

    def step(self, indoor_c, outdoor_c, heat_w, fraction=1):
        return indoor_c + fraction * (
            self.loss * (outdoor_c - indoor_c) + self.gain_per_kw * heat_w / 1000
        )


def fit(observations):
    """Estimate cooling and electric heating response, then check held-out data."""
    if len(observations) < 80:
        return None
    split = len(observations) * 3 // 4
    training, validation = observations[:split], observations[split:]
    passive = sum(row.heat_w <= 100 and row.indoor_c - row.outdoor_c >= 2 for row in training)
    heating = sum(row.heat_w >= 300 for row in training)
    if min(passive, heating) < 12 or not any(row.heat_w >= 300 for row in validation):
        return None

    xx = xy = yy = xd = yd = 0.0
    for row in training:
        x = row.outdoor_c - row.indoor_c
        y = row.heat_w / 1000
        delta = row.end_c - row.indoor_c
        xx += x * x
        yy += y * y
        xy += x * y
        xd += x * delta
        yd += y * delta
    determinant = xx * yy - xy * xy
    if determinant <= xx * yy * 1e-6:
        return None
    loss = (xd * yy - yd * xy) / determinant
    gain = (yd * xx - xd * xy) / determinant
    if not 0 < loss <= 0.15 or not 0 < gain <= 1:
        return None

    model = ThermalModel(loss, gain, max(row.heat_w for row in training), 0, len(observations))
    errors = []
    for index in range(0, len(validation) - 7, 8):
        window = validation[index:index + 8]
        if any(right.start - left.start != QUARTER for left, right in zip(window, window[1:])):
            continue
        temperature = window[0].indoor_c
        for row in window:
            temperature = model.step(temperature, row.outdoor_c, row.heat_w)
        errors.append(abs(temperature - window[-1].end_c))
    if len(errors) < 2 or (mae := sum(errors) / len(errors)) > 0.5:
        return None
    return ThermalModel(loss, gain, model.max_power_w, mae, len(observations))


@dataclass(frozen=True)
class ThermalScenario:
    model: ThermalModel
    indoor_at_start_c: float
    target_c: float
    tolerance_c: float
    outdoor_c: tuple[float, ...]
    outdoor_source: str

    @property
    def lower_c(self):
        return self.target_c - self.tolerance_c

    @property
    def upper_c(self):
        return self.target_c + self.tolerance_c

    def temperatures(self, power):
        """Predict the temperature at the end of every covered quarter."""
        temperatures = []
        indoor = self.indoor_at_start_c
        for outdoor, watts in zip(self.outdoor_c, power, strict=True):
            indoor = self.model.step(indoor, outdoor, watts)
            temperatures.append(indoor)
        return temperatures

    def within_comfort(self, temp):
        return self.lower_c - 1e-6 <= temp <= self.upper_c + 1e-6
