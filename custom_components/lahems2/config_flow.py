"""Setup and options flows for the single heating zone."""

from copy import deepcopy
from dataclasses import replace
from html import escape

import probatio as vol

from homeassistant import config_entries
from homeassistant.components import frontend
from homeassistant.core import callback
from homeassistant.helpers import selector, translation
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.http import current_request
from homeassistant.util.dt import utcnow

from .battery_control import CONTROL, MODES, SELECT_DOMAINS, commissioned, mode_options
from .commissioning import assess, record
from .const import (
    AREA,
    BACKUP,
    BACKUP_METER_ROLES,
    BATTERIES,
    BATTERY_ROLES,
    BINDINGS,
    DEFAULT_METER_RECOVERY_SECONDS,
    DOMAIN,
    ENERGY_ROLES,
    FRESHNESS_DEFAULTS,
    HEAT_ROLES,
    HIDE_LEGACY_DASHBOARDS,
    LOVELACE_DASHBOARD_PATH,
    LIVE,
    OPERATING_MODE,
    SHADOW,
    live_mode_enabled,
    METER_RECOVERY_SECONDS,
    PELLET_NUMBERS,
    PELLET_ROLES,
    PHASE_LIMITS,
    PHASE_LABELS,
    PHASE_METER_MAX_AGE,
    PHASE_METER_ROLES,
    PHASE_ROLES,
    PHASES,
    PLAN_ROLES,
    PRIMARY,
    RELAY,
    ROLES,
    SETTINGS,
    TARIFF_MAX_AGE,
    TEMPERATURE_MAX_AGE,
    WOOD_NUMBERS,
    ZONE_ROLES,
    Role,
)
from .energy import timestamp
from .fleet_dispatch import FLEET
from .forecast_sources import tariff_binding
from .inputs import Inputs, input_bindings, matches_role
from .meter_review import PANEL_PATH, reviews
from .model import numeric_value
from .sources import Sources
from .thermal import COMFORT_TOLERANCE, DEFAULT_TOLERANCE, HEAT_SHIFT

GRID_ROLES = {key: ENERGY_ROLES[key] for key in ("grid_meter", "import_price", "export_price")}
SOLAR_ROLES = {key: ENERGY_ROLES[key] for key in ("pv_power", "solar_forecast")}
EV_ROLES = {key: role for key, role in ENERGY_ROLES.items() if key.startswith("ev_")}
GRID_SETTINGS = (TARIFF_MAX_AGE, "grid_positive_export", "import_limit_w", "export_limit_w", *PHASE_LIMITS)
EV_SETTINGS = ("ev_positive_discharge", "ev_required_soc_percent", "ev_phase")
PRIMARY_METER_ROLES = {"grid_meter": ROLES["grid_meter"], **PHASE_METER_ROLES}
PHASE_POWER_MODES = {"none": (), "net": ("power",), "split": ("import", "export")}
# Inputs a battery-only home may leave out; Live Mode still needs the grid meter.
SHORT_SETUP_OPTIONAL = (PRIMARY, "thermostat", "grid_meter")


def _entity_picker(role: Role, include: list[str] | None = None) -> selector.EntitySelector:
    domains = role.domain if isinstance(role.domain, str) else list(role.domain)
    classes = role.device_class
    config = {"filter": [{"domain": domains}], "multiple": role.multiple}
    if classes:
        config["filter"][0]["device_class"] = classes if isinstance(classes, str) else list(classes)
    if include is not None:
        config["include_entities"] = include
    return selector.EntitySelector(config)


def _role_fields(roles: dict[str, Role], *, optional: bool = False) -> dict:
    return {
        (vol.Required if role.required and not optional else vol.Optional)(key): _entity_picker(role)
        for key, role in roles.items()
    }


def _number(minimum: float | None = None, maximum: float | None = None) -> selector.NumberSelector:
    config = {"step": "any", "mode": "box"}
    if minimum is not None:
        config["min"] = minimum
    if maximum is not None:
        config["max"] = maximum
    return selector.NumberSelector(config)


class _Wizard:
    """Share the same selections and validation between setup and Configure."""

    @staticmethod
    def _choice(options, *, multiple=False):
        return selector.SelectSelector({
            "options": [{"value": value, "label": label} for value, label in options.items()],
            "multiple": multiple,
            "mode": "dropdown",
        })

    @staticmethod
    def _translated_choice(key, options, *, multiple=False):
        return selector.SelectSelector({
            "options": list(options), "translation_key": key,
            "multiple": multiple, "mode": "dropdown",
        })

    def _text(self, key):
        return self._translations[f"component.{DOMAIN}.common.flow_{key}"]

    def _role_name(self, key, number=""):
        name = self._entity_translations[f"component.{DOMAIN}.entity.sensor.input_{key}.name"]
        return name.format(number=number).strip()

    async def _start(self, previous: dict) -> None:
        self._translations = await translation.async_get_translations(
            self.hass, self.hass.config.language, "common", [DOMAIN]
        )
        self._entity_translations = translation.async_get_cached_translations(
            self.hass, self.hass.config.language, "entity", DOMAIN
        )
        self._inputs = Inputs(self.hass)
        self._previous = previous
        self._profile = {BINDINGS: {}, BATTERIES: [], SETTINGS: {}}
        self._temperature_choices = {}
        self._battery_index = 0
        self._saved_batteries = previous.get(BATTERIES, [])
        self._section_mode = False
        self._suggestions = {}
        self._sources = None
        self._short = False

    def _roles(self, roles: dict[str, Role]) -> dict[str, Role]:
        """Relax heating and grid inputs on the short path and for entries saved without them."""
        bound = self._previous.get(BINDINGS, {})
        return {
            key: replace(role, required=False)
            if key in SHORT_SETUP_OPTIONAL and (self._short or (self._section_mode and key not in bound)) else role
            for key, role in roles.items()
        }

    def _form(self, step_id, fields, values=None, errors=None, placeholders=None):
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(vol.Schema(fields), values or {}),
            errors=errors,
            description_placeholders=placeholders,
        )

    def _freshness_default(self, setting: str) -> float:
        return self._previous.get(SETTINGS, {}).get(setting, FRESHNESS_DEFAULTS[setting])

    def _selection_values(self, bindings: dict) -> dict:
        return {
            key: [self._inputs.entity_id(item) for item in binding]
            if isinstance(binding, list) else self._inputs.entity_id(binding)
            for key, binding in bindings.items()
        }

    def _saved_values(self, roles: dict[str, Role]) -> dict:
        bindings = self._previous.get(BINDINGS, {})
        return self._selection_values({key: bindings[key] for key in roles if key in bindings})

    def _replace_bindings(self, roles, bindings):
        for key in roles:
            self._profile[BINDINGS].pop(key, None)
        self._profile[BINDINGS].update(bindings)

    def _replace_settings(self, keys, values):
        for key in keys:
            self._profile[SETTINGS].pop(key, None)
        self._profile[SETTINGS].update(values)

    def _describe_reading(self, key, role, entity_id):
        reading = self._inputs.reading(key, role, self._inputs.bind(entity_id))
        detail = " ".join(str(part) for part in (reading["reading"], reading["unit"]) if part is not None)
        name = reading.get("entity_name")
        source = f"{name} · {entity_id}" if name and name != entity_id else entity_id
        return f"{source} ({detail or reading['status']})"

    def _suggestion_block(self, lines):
        return (
            f"> **{self._text('suggested')}**\n>\n"
            f"> {self._text('check_matches')}\n>\n"
            + "\n".join(f"> - {line}" for line in lines)
            if lines else ""
        )

    def _suggestion_preview(self, roles, suggestions):
        lines = []
        for key, role in roles.items():
            if key not in suggestions:
                continue
            sources = suggestions[key] if isinstance(suggestions[key], list) else [suggestions[key]]
            descriptions = [escape(self._describe_reading(key, role, source)) for source in sources]
            lines.extend(f"**{self._role_name(key)}** · {description}" for description in descriptions)
        return self._suggestion_block(lines)

    def _validate_bindings(
        self, roles: dict[str, Role], values: dict, previous: dict
    ) -> tuple[dict, dict]:
        errors = {}
        bindings = {}
        for key, role in roles.items():
            value = values.get(key)
            if not value:
                if role.required:
                    errors[key] = "required_entity"
                continue
            ids = value if role.multiple else [value]
            stored = previous.get(key)
            old_items = (stored or []) if role.multiple else [stored]
            previous_by_id = {self._inputs.entity_id(item): item for item in old_items if item}
            bound = []
            for entity_id in dict.fromkeys(ids):
                prior = previous_by_id.get(entity_id)
                candidate = self._inputs.candidate(entity_id)
                if not prior and (not candidate or candidate.disabled or not matches_role(candidate, role)):
                    errors[key] = "invalid_entity"
                    break
                binding = self._inputs.bind(entity_id, prior)
                if key == RELAY and not prior and not self._inputs.reading(key, role, binding)["usable"]:
                    errors[key] = "unreadable_relay"
                    break
                bound.append(binding)
            if bound and key not in errors:
                bindings[key] = bound if role.multiple else bound[0]
        return bindings, errors

    async def async_step_area(self, user_input=None):
        errors = {}
        previous_area = self._previous.get(AREA)
        if user_input is not None:
            area_id = user_input.get(AREA)
            if area_id and not self._inputs.areas.async_get_area(area_id):
                errors[AREA] = "invalid_area"
            else:
                self._profile[AREA] = area_id
                if not user_input.get("heating", True):
                    self._short = True
                    return await self.async_step_energy()
                if area_id:
                    return await self.async_step_area_temperatures()
                return await self.async_step_temperatures()
        saved_area = {AREA: previous_area} if previous_area else {}
        current = user_input if user_input is not None else saved_area
        fields = {vol.Optional(AREA): selector.AreaSelector()}
        if not self._section_mode:
            fields[vol.Optional("heating", default=True)] = selector.BooleanSelector()
        return self._form("area", fields, current, errors)

    async def async_step_area_temperatures(self, user_input=None):
        area_id = self._profile[AREA]
        candidates = self._inputs.indoor_suggestions(area_id)
        if not candidates and user_input is None:
            return await self.async_step_temperatures()
        entity_ids = [candidate.entity_id for candidate in candidates]
        roles = {key: ROLES[key] for key in (PRIMARY, BACKUP)}
        errors = {}
        if user_input is not None:
            errors = {key: "invalid_entity" for key, value in user_input.items() if value not in entity_ids}
            if not errors:
                self._temperature_choices = user_input
                return await self.async_step_temperatures()
        values = {key: value for key, value in self._saved_values(roles).items() if value in entity_ids}
        if not self._previous and entity_ids:
            values[PRIMARY] = entity_ids[0]
        return self._form(
            "area_temperatures",
            {vol.Optional(key): _entity_picker(role, entity_ids) for key, role in roles.items()},
            user_input if user_input is not None else values,
            errors,
            {
                "area": escape(self._inputs.area_name(area_id)),
                "suggestions": self._suggestion_preview(
                    {PRIMARY: roles[PRIMARY]}, {PRIMARY: entity_ids[:5]},
                ),
            },
        )

    async def async_step_temperatures(self, user_input=None):
        max_age = self._freshness_default(TEMPERATURE_MAX_AGE)
        roles = self._roles(ZONE_ROLES)
        fields = _role_fields(roles) | {
            vol.Required(TEMPERATURE_MAX_AGE, default=max_age): _number(1),
        }
        errors = {}
        if user_input is not None:
            bindings, errors = self._validate_bindings(roles, user_input, self._previous.get(BINDINGS, {}))
            if user_input.get(PRIMARY) and user_input.get(PRIMARY) == user_input.get(BACKUP):
                errors[BACKUP] = "duplicate_temperature"
            max_age = numeric_value(user_input.get(TEMPERATURE_MAX_AGE, max_age))
            if max_age is None or max_age < 1:
                errors[TEMPERATURE_MAX_AGE] = "invalid_number"
            if not errors:
                self._replace_bindings(ZONE_ROLES, bindings)
                self._profile[SETTINGS][TEMPERATURE_MAX_AGE] = max_age
                if self._section_mode:
                    return self._finish()
                return await self.async_step_heat()
        values = self._saved_values(ZONE_ROLES) | self._temperature_choices
        return self._form(
            "temperatures", fields,
            user_input if user_input is not None else values, errors,
        )

    async def async_step_heat(self, user_input=None):
        roles = self._roles(HEAT_ROLES)
        fields = _role_fields(roles) | {
            vol.Optional("shared_circuit", default=False): selector.BooleanSelector(),
            vol.Optional("pellet_price_threshold"): _number(),
            vol.Optional("pellet_budget"): _number(0),
            vol.Optional("heat_pump_cop"): _number(0.01),
        }
        errors = {}
        if user_input is not None:
            bindings, errors = self._validate_bindings(
                roles, user_input, self._previous.get(BINDINGS, {})
            )
            for key, minimum in {"pellet_price_threshold": None, "pellet_budget": 0, "heat_pump_cop": 0.01}.items():
                if key in user_input:
                    value = numeric_value(user_input[key])
                    if value is None or (minimum is not None and value < minimum):
                        errors[key] = "invalid_number"
            if not errors:
                self._replace_bindings(HEAT_ROLES, bindings)
                keys = ("shared_circuit", "pellet_price_threshold", "pellet_budget", "heat_pump_cop")
                self._replace_settings(keys, {key: user_input[key] for key in keys if key in user_input})
                if self._section_mode:
                    return self._finish()
                return await self.async_step_energy()
        values = self._saved_values(HEAT_ROLES) | self._previous.get(SETTINGS, {})
        suggestions = self._suggestions.copy()
        if not self._previous:
            thermostats = self._inputs.candidates(HEAT_ROLES["thermostat"])
            if len(thermostats) == 1:
                suggestions["thermostat"] = thermostats[0].entity_id
        values.update(suggestions)
        return self._form(
            "heat", fields, user_input if user_input is not None else values, errors,
            {"suggestions": self._suggestion_preview(HEAT_ROLES, suggestions)},
        )

    async def async_step_energy(self, user_input=None):
        max_age = self._freshness_default(TARIFF_MAX_AGE)
        limits = {"import_limit_w": None, "export_limit_w": None, "ev_required_soc_percent": 100}
        signs = ("grid_positive_export", "ev_positive_discharge")
        roles = self._roles(ENERGY_ROLES)
        fields = _role_fields(roles) | {
            vol.Required(TARIFF_MAX_AGE, default=max_age): _number(1),
        } | ({} if self._short else {
            vol.Optional("add_battery", default=False): selector.BooleanSelector(),
        }) | {
            vol.Optional(key): _number(0, maximum) for key, maximum in limits.items()
        } | {
            vol.Optional(key, default=False): selector.BooleanSelector() for key in signs
        }
        errors = {}
        if user_input is not None:
            bindings, errors = self._validate_bindings(roles, user_input, self._previous.get(BINDINGS, {}))
            max_age = numeric_value(user_input.get(TARIFF_MAX_AGE, max_age))
            if max_age is None or max_age < 1:
                errors[TARIFF_MAX_AGE] = "invalid_number"
            settings = {key: user_input.get(key, False) for key in signs}
            for key, maximum in limits.items():
                if key in user_input:
                    value = numeric_value(user_input[key])
                    if value is None or value < 0 or (maximum is not None and value > maximum):
                        errors[key] = "invalid_number"
                    else:
                        settings[key] = value
            if not errors:
                self._profile[BINDINGS].update(bindings)
                self._profile[SETTINGS].update(settings | {TARIFF_MAX_AGE: max_age})
                if user_input.get("add_battery") or self._saved_batteries or self._short:
                    if not self._saved_batteries:
                        ev = bindings.get("ev_power")
                        self._suggestions = self._sources.single_battery_defaults(
                            self._inputs.entity_id(ev) if ev else None
                        )
                    return await self.async_step_battery()
                return await self.async_step_review()
        if self._sources is None:
            self._sources = await Sources.load(self._inputs)
        suggestions = self._inputs.energy_suggestions() | self._sources.defaults()
        values = suggestions.copy()
        previous_settings = self._previous.get(SETTINGS, {})
        values.update({key: previous_settings[key] for key in (*limits, *signs) if key in previous_settings})
        return self._form(
            "energy", fields, user_input if user_input is not None else values, errors,
            {"suggestions": self._suggestion_preview(ENERGY_ROLES, suggestions)},
        )

    async def async_step_battery(self, user_input=None):
        existing = self._battery_index < len(self._saved_batteries)
        previous = self._saved_batteries[self._battery_index] if existing else {}
        fields = _role_fields(BATTERY_ROLES, optional=True) | {
            vol.Optional("capacity"): _number(0.001),
            vol.Optional("charge_limit"): _number(0),
            vol.Optional("discharge_limit"): _number(0),
            vol.Optional("reserve"): _number(0, 100),
            vol.Optional("power_sign"): selector.SelectSelector({
                "options": ["positive_charge", "positive_discharge"], "translation_key": "power_sign",
            }),
            vol.Optional("schedule_sign"): selector.SelectSelector({
                "options": ["positive_charge", "positive_discharge"], "translation_key": "power_sign",
            }),
            vol.Optional("schedule_minutes"): self._translated_choice("schedule_minutes", ["15", "60"]),
            vol.Optional("phase"): self._translated_choice("phase", ["unset", *PHASES]),
        }
        if not self._section_mode:
            fields[vol.Optional("add_another", default=False)] = selector.BooleanSelector()
        if existing:
            fields[vol.Optional("remove_battery", default=False)] = selector.BooleanSelector()
        errors = {}
        if user_input is not None:
            if not (existing and user_input.get("remove_battery")):
                bindings, errors = self._validate_bindings(BATTERY_ROLES, user_input, previous.get(BINDINGS, {}))
                minimums = {"capacity": 0.001, "charge_limit": 0, "discharge_limit": 0, "reserve": 0}
                for key, minimum in minimums.items():
                    value = numeric_value(user_input.get(key))
                    if value is None or value < minimum or (key == "reserve" and value > 100):
                        errors[key] = "invalid_number"
                if not user_input.get("power_sign"):
                    errors["power_sign"] = "required_setting"
                if "battery_power" in bindings:
                    power = self._inputs.entity_id(bindings["battery_power"])
                    ev = self._profile[BINDINGS].get("ev_power")
                    ev_power = self._inputs.entity_id(ev) if ev else None
                    if self._sources.same_storage(power, ev_power, self._profile[SETTINGS].get("ev_energy_source")):
                        errors["battery_power"] = "storage_used_for_ev"
                    elif any(
                        self._sources.same_storage(power, self._inputs.entity_id(battery[BINDINGS]["battery_power"]))
                        for index, battery in enumerate(self._profile[BATTERIES]) if index != self._battery_index
                    ):
                        errors["battery_power"] = "duplicate_battery"
                if "battery_schedule" in bindings:
                    schedule = self._inputs.entity_id(bindings["battery_schedule"])
                    for index, battery in enumerate(self._profile[BATTERIES]):
                        other = battery[BINDINGS].get("battery_schedule")
                        if index != self._battery_index and other and self._inputs.entity_id(other) == schedule:
                            errors["battery_schedule"] = "duplicate_battery_schedule"
                            break
                if not errors:
                    battery = {
                        **previous,
                        BINDINGS: bindings,
                        **{key: user_input[key] for key in minimums},
                        "power_sign": user_input["power_sign"],
                        "phase": user_input.get("phase", previous.get("phase", "unset")),
                    }
                    battery.pop("schedule_minutes", None)
                    if "schedule_minutes" in user_input:
                        battery["schedule_minutes"] = user_input["schedule_minutes"]
                    if "schedule_sign" in user_input:
                        battery["schedule_sign"] = user_input["schedule_sign"]
                    if self._section_mode and existing:
                        self._profile[BATTERIES][self._battery_index] = battery
                    else:
                        self._profile[BATTERIES].append(battery)
            if not errors:
                if self._section_mode:
                    if existing and user_input.get("remove_battery"):
                        self._profile[BATTERIES].pop(self._battery_index)
                    return self._finish()
                self._suggestions = {}
                self._battery_index += 1
                if self._battery_index < len(self._saved_batteries) or user_input.get("add_another"):
                    return await self.async_step_battery()
                return await self.async_step_review()
        values = self._selection_values(previous.get(BINDINGS, {})) | {
            key: value for key, value in previous.items() if key != BINDINGS
        }
        values.update(self._suggestions)
        if existing and "battery_schedule" not in values:
            device = self._sources.device_for_source(values.get("battery_power"))
            values.update(self._sources.device_defaults(device, ("battery_schedule",)))
        return self._form(
            "battery", fields, user_input if user_input is not None else values,
            errors, {"number": str(self._battery_index + 1),
                     "suggestions": self._suggestion_preview(BATTERY_ROLES, self._suggestions)},
        )

    async def async_step_review(self, user_input=None):
        if user_input is not None:
            return self._finish()
        rows = []
        readings = self._inputs.snapshot(self._profile)["roles"]
        numbers = {}
        for key, label, role, binding, battery_index in input_bindings(self._profile):
            reading = readings[label]
            if role.multiple and binding:
                numbers[key] = numbers.get(key, 0) + 1
            name = self._role_name(key, numbers.get(key, ""))
            if battery_index is not None:
                name = self._text("battery_role").format(number=battery_index, role=name)
            entity = reading["entity_id"]
            value = reading["reading"]
            unit = reading["unit"]
            rendered = " · ".join(
                escape(str(part)).replace("`", "&#96;").replace("\n", " ")
                for part in (entity, value, unit, reading["status"]) if part is not None
            )
            rows.append(f"- **{name}** · {rendered}")
        target = readings[HEAT_ROLES["thermostat"].label]
        if target.get("comfort_target") is not None:
            value = escape(str(target["comfort_target"]))
            unit = escape(str(target["comfort_target_unit"]))
            rows.append(f"- **{self._text('comfort_target')}** · {value} {unit}")
        return self._form("review", {}, placeholders={"readings": "\n".join(rows)})


class Lahems2ConfigFlow(_Wizard, config_entries.ConfigFlow, domain=DOMAIN):
    """Create a single LAHEMS2 configuration entry."""

    VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Create a flow to edit the current household profile."""
        return Lahems2OptionsFlow()

    async def async_step_user(self, user_input=None):
        self._async_abort_entries_match()
        await self._start({})
        return await self.async_step_area(user_input)

    def _finish(self):
        self._async_abort_entries_match()
        return self.async_create_entry(title="LAHEMS2", data=self._profile)


class Lahems2OptionsFlow(_Wizard, config_entries.OptionsFlow):
    """Edit saved bindings and reload Data Status."""

    async def async_step_init(self, user_input=None):
        await self._start(dict(self.config_entry.data))
        self._section_mode = True
        self._profile.update(deepcopy(self._previous))
        self._sources = await Sources.load(self._inputs)
        return self.async_show_menu(
            step_id="init",
            menu_options=["operating_mode", "energy_import", "area", "heating_source", "pellet_source", "wood_stove", "grid", "phase_meter_device", "backup_meter_device",
                          "solar", "ev_source", "batteries", "battery_control", "fleet_dispatch", "shadow_planning", "dashboard"],
        )

    async def async_step_operating_mode(self, user_input=None):
        """Save the command permission without applying a device action."""
        errors = {}
        if user_input is not None:
            if user_input[OPERATING_MODE] == LIVE and "grid_meter" not in self._previous.get(BINDINGS, {}):
                errors = {OPERATING_MODE: "live_mode_needs_grid_meter"}
            elif user_input[OPERATING_MODE] == LIVE and not (
                live_mode_enabled(self._previous) and all(map(commissioned, self._profile[BATTERIES]))
            ):
                return await self.async_step_live_mode_confirm()
            else:
                self._replace_settings((OPERATING_MODE,), user_input)
                return self._finish()
        return self._form(
            "operating_mode",
            {vol.Required(OPERATING_MODE): self._translated_choice("operating_mode", [SHADOW, LIVE])},
            {OPERATING_MODE: LIVE if live_mode_enabled(self._previous) else SHADOW},
            errors,
        )

    async def async_step_live_mode_confirm(self, user_input=None):
        """Enable Live Mode only after confirmation and a passed readiness check for every battery."""
        now = utcnow()
        batteries = self._profile[BATTERIES]
        # Read-only: the check reads states and the registry and sends nothing.
        checks = [assess(self.hass, self._profile, battery, now) for battery in batteries]
        errors = {}
        if user_input is not None:
            if not user_input["confirm"]:
                return self.async_abort(reason="live_mode_not_confirmed")
            if any(check["reasons"] for check in checks):
                errors["base"] = "battery_not_ready"
            else:
                self._profile[BATTERIES] = [
                    record(battery, check, now) for battery, check in zip(batteries, checks, strict=True)
                ]
                self._replace_settings((OPERATING_MODE,), {OPERATING_MODE: LIVE})
                return self._finish()
        rows = [
            f"- **{escape(name)}**: {escape(' '.join(check['reasons'])) or 'ready'}"
            for name, check in zip(self._inputs.battery_names(batteries), checks, strict=True)
        ]
        return self._form(
            "live_mode_confirm", {vol.Required("confirm", default=False): selector.BooleanSelector()},
            user_input, errors, {"readiness": "\n".join(rows) or "- no home batteries"},
        )

    async def async_step_dashboard(self, user_input=None):
        """Switch sidebar entries after importing the editable dashboard."""
        errors = {}
        if user_input is not None:
            if user_input[HIDE_LEGACY_DASHBOARDS] and not frontend.async_panel_exists(
                self.hass, LOVELACE_DASHBOARD_PATH,
            ):
                errors[HIDE_LEGACY_DASHBOARDS] = "dashboard_missing"
            else:
                self._replace_settings((HIDE_LEGACY_DASHBOARDS,), user_input)
                return self._finish()
        return self._form(
            "dashboard",
            {vol.Required(HIDE_LEGACY_DASHBOARDS): selector.BooleanSelector()},
            user_input or {HIDE_LEGACY_DASHBOARDS: self._previous.get(SETTINGS, {}).get(HIDE_LEGACY_DASHBOARDS, False)},
            errors,
        )

    def _source_values(self, sources, input_key, user_input):
        """Validate optional source and device choices on the server."""
        errors = {}
        if (source := user_input.get(input_key)) and source not in sources:
            errors[input_key] = "invalid_source"
        if (device := user_input.get("device")) and not self._inputs.devices.async_get(device):
            errors["device"] = "invalid_source"
        return errors

    async def async_step_energy_import(self, user_input=None):
        defaults = self._sources.defaults()
        sections = {
            "grid": GRID_ROLES,
            "solar": SOLAR_ROLES,
        }
        previous = self._previous.get(BINDINGS, {})
        proposals = {}
        lines = []
        for section, roles in sections.items():
            changed = {}
            current = self._saved_values(roles)
            for key, value in defaults.items():
                if key not in roles:
                    continue
                old = current.get(key)
                grid_sign_changed = key == "grid_meter" and self._previous.get(SETTINGS, {}).get("grid_positive_export")
                if old == value and not grid_sign_changed:
                    continue
                changed[key] = value
                old_label = ", ".join(old) if isinstance(old, list) else old or self._text("not_configured")
                ids = value if isinstance(value, list) else [value]
                readings = [self._describe_reading(key, roles[key], entity_id) for entity_id in ids]
                sign = f" · {self._text('grid_sign')}" if key == "grid_meter" else ""
                lines.append(f"- **{self._role_name(key)}** · {escape(old_label)} → {escape(', '.join(readings))}{sign}")
            if changed:
                proposals[section] = changed
        errors = {}
        if user_input is not None:
            selected = user_input.get("sections", [])
            if not set(selected).issubset(proposals):
                errors["sections"] = "invalid_source"
            elif selected:
                for section in selected:
                    changes = proposals[section]
                    roles = sections[section]
                    bindings, invalid = self._validate_bindings(
                        {key: roles[key] for key in changes}, changes, previous
                    )
                    if invalid:
                        errors["sections"] = "invalid_source"
                        break
                    self._profile[BINDINGS].update(bindings)
                    if "grid_meter" in bindings:
                        self._profile[SETTINGS]["grid_positive_export"] = False
                if not errors:
                    return self._finish()
                self._profile = deepcopy(self._previous)
            else:
                return await self.async_step_init()
        fields = {}
        if proposals:
            fields[vol.Optional("sections")] = self._translated_choice(
                "energy_section", proposals, multiple=True
            )
        return self._form(
            "energy_import", fields, user_input, errors,
            {"changes": self._suggestion_block(lines) or self._text("no_changes")},
        )

    async def async_step_heating_source(self, user_input=None):
        fields = {vol.Optional("device"): selector.DeviceSelector()}
        meters = {
            source: row.get("name") or source for source, row in self._sources.consumers.items()
            if self._sources.heat_defaults(source)
        }
        if meters:
            fields[vol.Optional("energy_meter")] = self._choice(meters)
        errors = {}
        if user_input is not None:
            errors = self._source_values(meters, "energy_meter", user_input)
            if not errors:
                device = self._sources.device_defaults(
                    user_input.get("device"), ("thermostat", "heat_pump_power", "heat_pump_energy")
                )
                self._suggestions = device | self._sources.heat_defaults(user_input.get("energy_meter"))
                return await self.async_step_heat()
        return self._form("heating_source", fields, user_input, errors)

    def _edit_section(self, step, roles, settings, fields, user_input, suggestions=None, *, placeholders=None):
        errors = {}
        meter_step = step in {"phase_meters", "backup_meter"}
        if user_input is not None:
            bindings, errors = self._validate_bindings(roles, user_input, self._previous.get(BINDINGS, {}))
            values = {key: user_input[key] for key in settings if key in user_input}
            number_limits = {
                TARIFF_MAX_AGE: (1, None),
                "import_limit_w": (0, None),
                "export_limit_w": (0, None),
                **dict.fromkeys(PHASE_LIMITS, (0, None)),
                PHASE_METER_MAX_AGE: (0.05, None),
                METER_RECOVERY_SECONDS: (0, None),
                "ev_required_soc_percent": (0, 100),
                "planning_efficiency_percent": (1, 100),
                COMFORT_TOLERANCE: (0.1, 2),
                **{key: (minimum, None) for key, minimum in (PELLET_NUMBERS | WOOD_NUMBERS).items()},
            }
            for key, (minimum, maximum) in number_limits.items():
                if key in values:
                    value = numeric_value(values[key])
                    if value is None or value < minimum or (maximum is not None and value > maximum):
                        errors[key] = "invalid_number"
                    else:
                        values[key] = value
            if step == "wood_stove" and values:
                for key in WOOD_NUMBERS.keys() - values.keys():
                    errors[key] = "required_setting"
            if step == "grid" and ("phase_net_forecast" in bindings or any(key in values for key in PHASE_LIMITS)):
                for key in ("import_limit_w", "export_limit_w", *PHASE_LIMITS):
                    if key not in values:
                        errors[key] = "required_setting"
            if meter_step:
                seen = set()
                for key, binding in bindings.items():
                    if (entity_id := self._inputs.entity_id(binding)) in seen:
                        errors[key] = "duplicate_phase_meter"
                    seen.add(entity_id)
                prefix = "backup_" if step == "backup_meter" else ""
                if prefix and bindings and "backup_grid_meter" not in bindings:
                    errors["backup_grid_meter"] = "required_entity"
            if step in {"grid", "phase_meters", "backup_meter"}:
                # Check both directions so replacing a primary binding cannot
                # silently make it share a source with the reserve profile.
                previous = self._previous.get(BINDINGS, {})
                replaced = self._meter_roles() if meter_step else roles
                combined = {key: value for key, value in previous.items() if key not in replaced} | bindings
                primary_keys = {"grid_meter", *PHASE_METER_ROLES}
                if "backup_grid_meter" in combined:
                    opposite = BACKUP_METER_ROLES if step != "backup_meter" else primary_keys
                    ids = {self._inputs.entity_id(combined[key]) for key in opposite if key in combined}
                    local = primary_keys if step != "backup_meter" else BACKUP_METER_ROLES
                    for key in bindings.keys() & local:
                        if self._inputs.entity_id(bindings[key]) in ids:
                            errors[key] = "shared_meter_source"
            if step == "ev":
                ev_binding = bindings.get("ev_power")
                ev_power = self._inputs.entity_id(ev_binding) if ev_binding else None
                if any(
                    self._sources.same_storage(
                        self._inputs.entity_id(battery[BINDINGS]["battery_power"]), ev_power, self._ev_storage,
                    )
                    for battery in self._saved_batteries
                ):
                    errors["ev_power"] = "storage_used_for_battery"
                if self._ev_storage:
                    values["ev_energy_source"] = self._ev_storage
            if not errors:
                if meter_step:
                    self._meter_draft = (step, roles, settings, bindings, values)
                    self._meter_check_started = utcnow()
                    self._meter_form_values = user_input
                    request = current_request.get()
                    origin = request.url.origin() if request else ""
                    self._meter_review_url = f"{origin}/{PANEL_PATH}#{self.flow_id}"
                    reviews(self.hass)[self.flow_id] = self
                    return self._meter_review()
                self._replace_bindings(roles, bindings)
                self._replace_settings(settings, values)
                return self._finish()
        defaults = self._saved_values(roles) | {
            key: self._previous[SETTINGS][key] for key in settings
            if key in self._previous.get(SETTINGS, {})
        }
        defaults.update(suggestions or {})
        if meter_step:
            if self._meter_device_changed:
                defaults = {key: value for key, value in defaults.items() if key not in roles} | (suggestions or {})
            if self._meter_form_values is not None:
                defaults = {key: value for key, value in defaults.items() if key not in roles} | self._meter_form_values
        return self._form(
            step, _role_fields(roles) | fields,
            user_input if user_input is not None else defaults, errors,
            {"suggestions": self._suggestion_preview(roles, suggestions or {}), **(placeholders or {})},
        )

    async def async_step_grid(self, user_input=None):
        fields = {
            vol.Required(TARIFF_MAX_AGE, default=self._freshness_default(TARIFF_MAX_AGE)): _number(1),
            vol.Optional("grid_positive_export", default=False): selector.BooleanSelector(),
            vol.Optional("import_limit_w"): _number(0),
            vol.Optional("export_limit_w"): _number(0),
            **{vol.Optional(key): _number(0) for key in PHASE_LIMITS},
        }
        return self._edit_section(
            "grid", self._roles(GRID_ROLES | PHASE_ROLES), GRID_SETTINGS, fields, user_input,
            self._new_energy_matches(GRID_ROLES),
        )

    async def async_step_solar(self, user_input=None):
        return self._edit_section("solar", SOLAR_ROLES, (), {}, user_input, self._new_energy_matches(SOLAR_ROLES))

    def _new_energy_matches(self, roles):
        bound = self._previous.get(BINDINGS, {})
        return {key: value for key, value in self._sources.defaults().items() if key in roles and key not in bound}

    async def async_step_phase_meter_device(self, user_input=None):
        return await self._meter_device("phase_meter_device", user_input, backup=False)

    async def async_step_backup_meter_device(self, user_input=None):
        return await self._meter_device("backup_meter_device", user_input, backup=True)

    async def _meter_device(self, step, user_input, *, backup):
        key = "backup_grid_meter" if backup else "grid_meter"
        binding = self._previous.get(BINDINGS, {}).get(key)
        previous = self._sources.device_for_source(self._inputs.entity_id(binding)) if binding else None
        errors = {}
        if user_input is not None:
            device = user_input.get("device")
            if device and not self._inputs.devices.async_get(device):
                errors["device"] = "invalid_source"
            if not errors:
                self._meter_form_values = None
                self._meter_modes = None
                self._meter_backup = backup
                self._meter_device_changed = bool(device and device != previous)
                suggestions = self._sources.meter_defaults(device, backup=backup) if device else {}
                if not self._meter_device_changed:
                    saved = self._saved_values(BACKUP_METER_ROLES if backup else PHASE_METER_ROLES | {key: ROLES[key]})
                    prefix = "backup_" if backup else ""
                    for phase in PHASE_LABELS:
                        names = {f"{prefix}phase_{phase}_{kind}" for kind in ("power", "import", "export")}
                        if names & saved.keys():
                            suggestions = {name: entity for name, entity in suggestions.items() if name not in names}
                    suggestions = {name: entity for name, entity in suggestions.items() if name not in saved}
                self._suggestions = suggestions
                return await self.async_step_meter_power_modes()
        return self._form(step, {vol.Optional("device"): selector.DeviceSelector()}, user_input, errors)

    def _meter_roles(self):
        return BACKUP_METER_ROLES if self._meter_backup else PRIMARY_METER_ROLES

    def _meter_sensor_roles(self):
        prefix = "backup_" if self._meter_backup else ""
        all_roles = self._meter_roles()
        total = f"{prefix}grid_meter"
        roles = {total: all_roles[total]}
        for phase in PHASE_LABELS:
            current = f"{prefix}phase_{phase}_current"
            roles[current] = all_roles[current]
            for kind in PHASE_POWER_MODES[self._meter_modes[phase]]:
                key = f"{prefix}phase_{phase}_{kind}"
                roles[key] = replace(all_roles[key], required=True)
        return roles

    async def async_step_meter_power_modes(self, user_input=None):
        choice = self._translated_choice("meter_power_mode", PHASE_POWER_MODES)
        if self._meter_modes is None:
            available = {} if self._meter_device_changed else self._saved_values(self._meter_roles())
            available.update(self._suggestions)
            prefix = "backup_" if self._meter_backup else ""
            self._meter_modes = {}
            for phase in PHASE_LABELS:
                root = f"{prefix}phase_{phase}_"
                self._meter_modes[phase] = (
                    "net" if f"{root}power" in available
                    else "split" if any(f"{root}{kind}" in available for kind in ("import", "export"))
                    else "none"
                )
        if user_input is not None:
            self._meter_modes = user_input
            return await (self.async_step_backup_meter() if self._meter_backup else self.async_step_phase_meters())
        return self._form("meter_power_modes", {
            vol.Required(phase, default=mode): choice for phase, mode in self._meter_modes.items()
        })

    async def async_step_phase_meters(self, user_input=None):
        return self._edit_section(
            "phase_meters", self._meter_sensor_roles(),
            (PHASE_METER_MAX_AGE, "grid_positive_export", "phase_power_positive_export"), {
                vol.Required(PHASE_METER_MAX_AGE, default=self._freshness_default(PHASE_METER_MAX_AGE)): _number(0.05),
                vol.Optional("grid_positive_export", default=False): selector.BooleanSelector(),
                vol.Optional("phase_power_positive_export", default=False): selector.BooleanSelector(),
            }, user_input, self._suggestions,
        )

    async def async_step_backup_meter(self, user_input=None):
        return self._edit_section(
            "backup_meter", self._meter_sensor_roles(),
            ("backup_grid_positive_export", "backup_phase_positive_export", METER_RECOVERY_SECONDS), {
                vol.Optional("backup_grid_positive_export", default=False): selector.BooleanSelector(),
                vol.Optional("backup_phase_positive_export", default=False): selector.BooleanSelector(),
                vol.Required(METER_RECOVERY_SECONDS, default=DEFAULT_METER_RECOVERY_SECONDS): _number(0),
            }, user_input, self._suggestions,
        )

    def meter_review_snapshot(self):
        """Read selected entities, including unchanged values reported again."""
        step, roles, _, bindings, values = self._meter_draft
        age = values.get(PHASE_METER_MAX_AGE, self._freshness_default(PHASE_METER_MAX_AGE))
        now = utcnow()
        readings = []
        for key, binding in bindings.items():
            row = self._inputs.reading(key, roles[key], binding, max_age_minutes=age)
            stamp = timestamp(row.get("last_reported"))
            phase_key = key.removeprefix("backup_").removeprefix("phase_")
            phase, _, group = phase_key.partition("_")
            readings.append({
                **row,
                "phase": PHASE_LABELS.get(phase, self._text("all")),
                "group": group if phase in PHASE_LABELS else "total",
                "age_seconds": max(0, int((now - stamp).total_seconds())) if stamp else None,
                "received": bool(row["usable"] and stamp and stamp >= self._meter_check_started),
            })
        return {
            "meter": self._text("backup") if step == "backup_meter" else self._text("primary"),
            "readings": readings,
            "ready": all(row["received"] for row in readings),
        }

    def _meter_review(self):
        return self.async_external_step(step_id="meter_review", url=self._meter_review_url)

    async def async_step_meter_review(self, user_input=None):
        requested = user_input or {}
        action = requested.get("action")
        if action in ("edit", "modes") or (
            action == "save"
            and (requested.get("override") is True or self.meter_review_snapshot()["ready"])
        ):
            self._meter_review_action = action
            return self.async_external_step_done(next_step_id="meter_review_done")
        return self._meter_review()

    async def async_step_meter_review_done(self, user_input=None):
        action = self._meter_review_action
        step, _, settings, bindings, values = self._meter_draft
        if action == "edit":
            return await (self.async_step_backup_meter() if step == "backup_meter" else self.async_step_phase_meters())
        if action == "modes":
            return await self.async_step_meter_power_modes()
        self._replace_bindings(self._meter_roles(), bindings)
        self._replace_settings(settings, values)
        return self._finish()

    async def async_step_shadow_planning(self, user_input=None):
        bindings = self._previous.get(BINDINGS, {})

        def source(binding, missing):
            return f"`{escape(self._inputs.entity_id(binding))}`" if binding else missing

        forecast_defaults = {
            kind: source(tariff_binding(bindings, kind, use_override=False), self._text("no_tariff"))
            for kind in ("import", "export")
        }
        power_meters = [
            bindings.get("grid_meter"), *bindings.get("pv_power", ()), bindings.get("ev_power"),
            *(battery[BINDINGS].get("battery_power") for battery in self._previous.get(BATTERIES, ())),
        ]
        forecast_defaults["household"] = ", ".join(source(binding, "") for binding in power_meters if binding) or self._text("no_power")
        forecast_defaults["heat_pump"] = source(
            bindings.get("heat_pump_power"), self._text("no_heating"),
        )
        forecast_defaults["outdoor"] = source(
            bindings.get("outdoor_temperature"), self._text("no_outdoor"),
        )
        fields = {
            vol.Required("planning_efficiency_percent", default=90): _number(1, 100),
            vol.Optional(HEAT_SHIFT, default=False): selector.BooleanSelector(),
            vol.Optional(COMFORT_TOLERANCE, default=DEFAULT_TOLERANCE): _number(0.1, 2),
        }
        return self._edit_section(
            "shadow_planning", PLAN_ROLES, ("planning_efficiency_percent", HEAT_SHIFT, COMFORT_TOLERANCE),
            fields, user_input, placeholders=forecast_defaults,
        )

    async def async_step_wood_stove(self, user_input=None):
        return self._edit_section(
            "wood_stove", {}, tuple(WOOD_NUMBERS),
            {vol.Optional(key): _number(minimum) for key, minimum in WOOD_NUMBERS.items()}, user_input,
        )

    async def async_step_pellet_source(self, user_input=None):
        errors = {}
        if user_input is not None:
            device = user_input.get("device")
            if device and not self._inputs.devices.async_get(device):
                errors["device"] = "invalid_source"
            else:
                # Only propose a relay or room readings from the explicitly chosen device.
                roles = (RELAY, "pellet_room_temperatures", "pellet_room_thermostats")
                matches = self._sources.device_defaults(device, roles)
                self._suggestions = {
                    key: [entity_id] if key in PELLET_ROLES and PELLET_ROLES[key].multiple else entity_id
                    for key, entity_id in matches.items()
                }
                return await self.async_step_pellet_stove()
        return self._form("pellet_source", {vol.Optional("device"): selector.DeviceSelector()}, user_input, errors)

    async def async_step_pellet_stove(self, user_input=None):
        fields = {
            vol.Optional("pellet_enabled", default=True): selector.BooleanSelector(),
            vol.Optional("pellet_serves_forecast_load", default=False): selector.BooleanSelector(),
            **{vol.Optional(key): _number(minimum) for key, minimum in PELLET_NUMBERS.items()},
        }
        return self._edit_section(
            "pellet_stove", PELLET_ROLES | {RELAY: HEAT_ROLES[RELAY]},
            ("pellet_enabled", "pellet_serves_forecast_load", *PELLET_NUMBERS), fields, user_input, self._suggestions,
        )

    async def async_step_ev_source(self, user_input=None):
        storage = {key: self._sources.storage_label(key, row) for key, row in self._sources.storage().items()}
        fields = {
            vol.Optional("use_v2g", default=False): selector.BooleanSelector(),
            vol.Optional("device"): selector.DeviceSelector(),
        }
        if storage:
            fields[vol.Optional("energy_storage")] = self._choice({"none": self._text("none")} | storage)
        errors = {}
        existing = self._previous.get(SETTINGS, {}).get("ev_energy_source")
        if user_input is not None:
            errors = self._source_values({"none": self._text("none")} | storage, "energy_storage", user_input)
            if not errors:
                picked = user_input.get("energy_storage")
                self._ev_storage = existing if picked is None else storage.get(picked) and picked
                self._suggestions = self._sources.ev_defaults(
                    user_input.get("use_v2g"), picked, user_input.get("device")
                )
                return await self.async_step_ev()
        return self._form(
            "ev_source", fields, user_input if user_input is not None else
            ({"energy_storage": existing} if existing in storage else {}), errors,
        )

    async def async_step_ev(self, user_input=None):
        return self._edit_section("ev", EV_ROLES, (*EV_SETTINGS, "ev_energy_source"), {
            vol.Optional("ev_positive_discharge", default=False): selector.BooleanSelector(),
            vol.Optional("ev_required_soc_percent"): _number(0, 100),
            vol.Optional("ev_phase"): self._translated_choice("phase", ["unset", *PHASES]),
        }, user_input, self._suggestions)

    async def async_step_batteries(self, user_input=None):
        options = {"new": self._text("add_battery")}
        options.update({str(index): name for index, name in enumerate(self._inputs.battery_names(self._saved_batteries))})
        errors = {}
        if user_input is not None:
            selected = user_input.get("battery_slot")
            if selected in options:
                self._battery_index = len(self._saved_batteries) if selected == "new" else int(selected)
                return await self.async_step_battery_source() if selected == "new" else await self.async_step_battery()
            errors["battery_slot"] = "invalid_source"
        return self._form(
            "batteries", {vol.Required("battery_slot", default="new"): self._choice(options)}, user_input, errors
        )

    async def async_step_battery_source(self, user_input=None):
        ev = self._previous.get(BINDINGS, {}).get("ev_power")
        ev_power = self._inputs.entity_id(ev) if ev else None
        ev_source = self._previous.get(SETTINGS, {}).get("ev_energy_source")
        storage = {
            key: self._sources.storage_label(key, row)
            for key, row in self._sources.storage().items()
            if key != ev_source and key != self._sources.storage_identity(ev_power)
        }
        fields = {vol.Optional("device"): selector.DeviceSelector()}
        if storage:
            fields[vol.Optional("energy_storage")] = self._choice(storage)
        errors = {}
        if user_input is not None:
            errors = self._source_values(storage, "energy_storage", user_input)
            if not errors:
                self._suggestions = self._sources.battery_defaults(
                    user_input.get("energy_storage"), user_input.get("device")
                )
                return await self.async_step_battery()
        return self._form("battery_source", fields, user_input, errors)

    async def async_step_battery_control(self, user_input=None):
        names = self._inputs.battery_names(self._saved_batteries)
        if not names:
            return self.async_abort(reason="no_control_batteries")
        options = {str(index): name for index, name in enumerate(names)}
        errors = {}
        if user_input is not None:
            if user_input.get("battery_slot") in options:
                self._battery_index = int(user_input["battery_slot"])
                return await self.async_step_battery_controller()
            errors["battery_slot"] = "invalid_source"
        return self._form("battery_control", {vol.Required("battery_slot"): self._choice(options)}, user_input, errors)

    async def async_step_fleet_dispatch(self, user_input=None):
        previous = self._previous.get(SETTINGS, {}).get(FLEET, {})
        values = {key: self._inputs.entity_id(binding) for key, binding in previous.items()}
        values["enabled"] = bool(previous)
        fields = {
            vol.Required("enabled"): selector.BooleanSelector(),
            vol.Optional("script"): selector.EntitySelector({"filter": [{"domain": "script"}]}),
            vol.Optional("ready"): selector.EntitySelector({"filter": [{"domain": "binary_sensor"}]}),
        }
        errors = {}
        if user_input is not None:
            bindings = {}
            if user_input["enabled"]:
                for key, domain in (("script", "script"), ("ready", "binary_sensor")):
                    entity_id = user_input.get(key, "")
                    candidate = self._inputs.candidate(entity_id)
                    if not candidate or candidate.disabled or entity_id.partition(".")[0] != domain:
                        errors[key] = "invalid_entity"
                    else:
                        bindings[key] = self._inputs.bind(entity_id)
            if not errors:
                self._replace_settings((FLEET,), {FLEET: bindings} if bindings else {})
                return self._finish()
        return self._form("fleet_dispatch", fields, user_input if user_input is not None else values, errors)

    async def async_step_battery_controller(self, user_input=None):
        battery = self._profile[BATTERIES][self._battery_index]
        previous = battery.get(CONTROL, {})
        values = {key: self._inputs.entity_id(previous[key]) for key in ("entity", "guard") if previous.get(key)}
        values["enabled"] = bool(previous.get("enabled"))
        if "entity" not in values:
            source = self._inputs.entity_id(battery[BINDINGS]["battery_power"])
            device = self._sources.device_for_source(source)
            strategies = [entry.entity_id for entry in er.async_entries_for_device(self._inputs.entities, device)
                          if not entry.disabled_by and entry.platform == "sessy" and entry.domain == "select"
                          and entry.translation_key == "battery_strategy"] if device else []
            if len(strategies) == 1:
                values["entity"] = strategies[0]
        fields = {
            vol.Required("enabled"): selector.BooleanSelector(),
            vol.Optional("entity"): selector.EntitySelector({"filter": [{"domain": sorted(SELECT_DOMAINS)}]}),
            vol.Optional("guard"): selector.EntitySelector({"filter": [{"domain": "automation"}]}),
        }
        errors = {}
        if user_input is not None:
            if not user_input["enabled"]:
                if previous:
                    battery[CONTROL] = {**previous, "enabled": False}
                return self._finish()
            entity_id = user_input.get("entity", "")
            options = mode_options(self.hass.states.get(entity_id))
            candidate = self._inputs.candidate(entity_id)
            if entity_id.partition(".")[0] not in SELECT_DOMAINS or not candidate or candidate.disabled or not options:
                errors["entity"] = "control_entity_unavailable"
            elif any(
                index != self._battery_index and other.get(CONTROL, {}).get("entity")
                and self._inputs.entity_id(other[CONTROL]["entity"]) == entity_id
                for index, other in enumerate(self._profile[BATTERIES])
            ):
                errors["entity"] = "control_entity_conflict"
            guard = user_input.get("guard")
            if not guard and entity_id.startswith("input_select."):
                errors["guard"] = "control_guard_required"
            if guard:
                candidate = self._inputs.candidate(guard)
                if not guard.startswith("automation.") or not candidate or candidate.disabled:
                    errors["guard"] = "invalid_entity"
            if not errors:
                self._control_draft = {"enabled": True, "entity": self._inputs.bind(entity_id)}
                if guard:
                    self._control_draft["guard"] = self._inputs.bind(guard)
                self._control_original = previous.get("modes", {}) if values.get("entity") == entity_id else {}
                return await self.async_step_battery_control_modes()
        return self._form("battery_controller", fields, user_input if user_input is not None else values, errors)

    async def async_step_battery_control_modes(self, user_input=None):
        entity_id = self._inputs.entity_id(self._control_draft["entity"])
        options = mode_options(self.hass.states.get(entity_id))
        if not options:
            return self.async_abort(reason="control_entity_unavailable")
        fields = {vol.Optional(mode): self._choice({option: option for option in options}) for mode in MODES}
        errors = {}
        if user_input is not None:
            modes = {mode: user_input[mode] for mode in MODES if user_input.get(mode)}
            if not modes:
                errors["base"] = "control_modes_required"
            elif any(option not in options for option in modes.values()):
                errors["base"] = "control_entity_unavailable"
            elif len(set(modes.values())) != len(modes):
                errors["base"] = "control_modes_conflict"
            if not errors:
                self._profile[BATTERIES][self._battery_index][CONTROL] = {**self._control_draft, "modes": modes}
                return self._finish()
        defaults = {mode: option for mode, option in self._control_original.items() if option in options}
        return self._form("battery_control_modes", fields, user_input if user_input is not None else defaults, errors)

    def _finish(self):
        if self._previous != self.config_entry.data:
            return self.async_abort(reason="settings_changed")
        # The profile lives in entry.data; options stay empty.
        if self.hass.config_entries.async_update_entry(self.config_entry, data=self._profile):
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
        return self.async_create_entry(title="", data={})
