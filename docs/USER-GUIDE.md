# LAHEMS2 user guide

Step-by-step instructions for installing, setting up and using LAHEMS2. For an
overview of what LAHEMS2 does, the roadmap and how to contribute, see the
[README](../README.md).

## Operating mode

Use **Configure LAHEMS2 → Operating mode** to select **Shadow Mode** or
**Live Mode**. Live Mode allows administrators to send mapped manual battery
commands or submit one reviewed quarter to a configured fleet controller.
Changing modes does not send a device command. On return to Shadow Mode, new
commands are blocked. A quarter already accepted by an external controller
remains under that controller until its expiry.

### Battery readiness check (commissioning)

Before Live Mode is saved, LAHEMS2 checks every home battery and lists the
result on the confirmation form. The check only reads Home Assistant states
and the entity registry; it sends no command and is safe in Shadow Mode. A
battery passes when:

- measured power and state of charge are numbers reported in the last
  2 minutes (state of charge between 0 and 100 %);
- the power sign is set and the charge and discharge limits are above 0 W;
- its controller is owned: either Fleet dispatch is configured, or the mapped
  mode entity is used by this battery only and is a select on the battery's
  own device or has the automation that applies it;
- its measured power is not the EV power. The EV charger stays under
  V2G Liberty and is never commissioned for LAHEMS2 control.

If a battery fails, LAHEMS2 stays in Shadow Mode. Fix the listed items and
confirm again. When all batteries pass, LAHEMS2 records the check for each
battery with its readings. The record survives restarts. Changing a battery's
sensors, sign, limits, phase or controller voids its record: manual modes and
fleet quarters are then blocked with **Run the Live Mode readiness check for
this battery** until you select Live Mode and confirm again.

**After updating from an earlier version:** a Live Mode profile saved before
this check keeps Live Mode, but commands stay blocked until you open
**Operating mode**, select Live Mode and confirm once.

**Hardware validation.** The check proves the mapping and fresh telemetry,
not the device's behaviour. After the first pass on each battery model, send
**Pause** and one **Max charge** request while watching the device app:
confirm the measured power moves in the direction its sign promises, stays
within the limits, and that no vendor app, cloud schedule or other automation
overrides the mode.

## Install on a test instance

The verification target is Home Assistant Core **2026.11.1**. To try this
development build, copy `custom_components/lahems2` into the test instance's
`config/custom_components` directory and restart Home Assistant. Open
**Settings → Devices & services → Add integration**, then select **LAHEMS2**.

After a public GitHub release is available, use **Settings → Marketplace → Add
from link**. Connect GitHub if prompted, enter
`https://github.com/johannesdeboer/lahems2`, and install the integration.
Start the same setup wizard from **Add integration**.

## Set up and edit your profile

1. Choose a preferred Home Assistant area if you want area suggestions. LAHEMS2
   checks the entity's area first and uses the device's area when the entity
   has none. It ranks likely room-air sensors ahead of equipment sensors.
   Confirm the actual room sensor. The **All areas** step includes unassigned
   temperature sensors and lets you replace the suggested sensor or add a backup.
   Set the **Temperature freshness limit** for all temperature inputs.
2. Select the heat pump thermostat. LAHEMS2 reads its current setpoint for the
   comfort baseline. Add separate power or energy measurement entities where
   available. **Pellet Heat Request** accepts a switch that reports **On** or
   **Off**, such as an ESPHome relay. A separate heat-demand entity and a
   temperature sensor near the stove are optional.
3. Confirm one grid power or energy sensor. Review any suggested price and
   solar sources. Suggestions use Home Assistant device classes and entity
   names, so confirm each against the measurement you want. Use separate import
   and export price entities where rates differ, or select the same entity when
   one published rate applies to both. Set the **Tariff freshness limit** to match
   how often the price entities report. You can also add
   an external EV power source and schedule. For each battery, specify its
   power sign convention.
4. Review the selected entities, readings and availability, then save.

**Short setup for a battery-only home.** Turn off **Set up heating** on the first
screen. LAHEMS2 then skips the temperature and heating screens, and the grid
meter becomes optional: choose an import price, add one battery, review and
save (four screens). Heating advice and the room forecast show as unavailable,
Data Status lists the indoor temperature, thermostat and grid meter as
**Missing source**, and the battery plans hold. Without a grid meter LAHEMS2
stays in Shadow Mode: **Operating mode** refuses Live Mode until you add one
under **Grid and tariffs**. You can add heating inputs later under Configure.

### Edit one section or reuse Home Assistant Energy

Open **Settings → Devices & services → LAHEMS2 → Configure**. Choose
**Temperature & comfort**, **Heating**, **Pellet stove**, **Grid & tariffs**,
**Solar**, **EV**, or **Home batteries**. Saving one section preserves the other sections. To
change or remove a battery, select that battery in **Home batteries**.

- **Use Home Assistant Energy sources** previews proposed net grid power,
  tariff entities and measured solar sources. Select the sections to update.
- In **Heating**, choose a device to suggest a thermostat and its meters, or
  select a meter already assigned to an individual device in Energy.
- In **Home batteries**, adding a battery lets you choose an existing Energy
  storage source or a Home Assistant device. Review the suggested power and
  state of charge. Energy can also supply the rated capacity when configured.
- In **EV**, choose a device or request suggestions for V2G Liberty. If the EV
  appears as a battery in Energy, select its row here. LAHEMS2 checks that
  it is only configured once. If necessary, remove it from **Home batteries**
  before saving the EV section.

You can edit suggested entity selections before saving. LAHEMS2 saves entity
references and planning settings, then reads current values from Home Assistant.
It does not write Energy preferences, store a second measurement history, or
send commands in Shadow Mode. Energy's water sources and historical statistics
are not imported by this setup flow.

## Read Data Status

The **LAHEMS2** sidebar shows why each input needs attention. For a stale
reading, it shows the source entity, last reported value and time, and the
configured age limit. Home Assistant can report an unchanged value again,
so staleness is based on the last report rather than the last value change.

Under **Settings → Devices & services → LAHEMS2 → Devices**, the integration
groups configured readings under their equipment or purpose. The Pellet stove
device can show the room temperatures, thermostats, fuel estimate and heat
request. Other groups include the heat pump, electricity grid, solar, EV,
planning forecasts and each home battery. These are read-only views of the
selected Home Assistant entities. Their attributes identify the source.

Open **Data Status** from the integration's entities. Its attributes show each
role's selected entity, latest reading, unit, availability and whether that
reading can be used. Inspect the complete attributes under **Developer Tools →
States**. The sensor shows **Ready** if all required or configured sources
are readable and all watched bindings match their configured area and entity
ID. **Check inputs** means at least one role needs attention.

| Status | Meaning |
| --- | --- |
| Available | The entity has a usable reading for this role. |
| Not configured | The role is optional and has no binding. |
| Missing source | A required source or an import/export price is unbound. Other valid inputs remain usable. |
| Unavailable / Unknown | Home Assistant has no usable current state for the bound entity. |
| Entity disabled / removed / missing | The binding needs attention in the entity registry or in **Configure**. |
| Moved to a different area / Entity renamed | The identity or area changed after setup. A valid reading continues to be used. Save the binding again to record the new area or name. |
| Stale reading | Time since Home Assistant last reported the temperature or tariff has reached its configured limit. |
| Unexpected entity type / Invalid reading | The entity no longer matches the role or its reading is invalid. |

The active indoor reading comes from the primary sensor when usable and falls
back to the explicitly configured backup. If both are unusable, the active
reading is empty. A temperature, heat-pump reading, or other valid input
remains visible when a price source is missing. Diagnostics use the latest
reported state. Temperature and tariff freshness limits both default to 15 minutes.
Set them independently in **Configure** to suit your sources. A sensor that only
reports when its value changes can go stale even if the value remains correct.
Data Status checks for staleness every minute and when a bound entity changes.
Forecast and schedule bindings report availability and leave
interpretation of future values to the planner.

## Home batteries

Open **Home batteries** in the sidebar or visit `/lahems2-batteries`. The
panel uses the batteries added under **Configure → Home batteries**. Select
all batteries or a single unit. The battery cards show live state of charge,
power direction and the configured reserve. The full-width outlook chart marks
**Now** between the last five hours and the next nineteen hours. Filled lines
show recorded SoC, dashed lines show projected SoC, and the amber line shows the
buy price on a separate scale. Use **Inspect time** to read the values at a
specific time. EcoFlow controls and live grid phases are below the chart.

Outlook shows a signed power chart under the SoC chart. Positive power means
charging and negative power means discharging. Use **All batteries** for
net battery power or select one battery. **Inspect time** shows scheduled
power per selected battery, total charging and discharging, estimated net
grid exchange, and the fleet's expected mode for that quarter. A partial
fleet forecast shows the known subtotal and its coverage. The mode band
uses **NoM** when the Zero grid preview projects exchange within 50 W of
zero. The Lovelace card can override this with `nom_tolerance_w`.

### Battery profile evidence

The bundled profiles describe measured power (W) and state of charge (%).
They do not bind entities automatically or grant control. Select both readings
from the same device and check the power sign during a known charge.

- EcoFlow Cloud (`ecoflow_cloud`) lists [Stream AC, Stream PRO, Stream Ultra and Stream Ultra X](https://github.com/tolwi/hassio-ecoflow-cloud/blob/dbfe3bf18097417fced568e2e2cdcdc8f5d90eeb/custom_components/ecoflow_cloud/devices/registry.py).
  Its [public API sensors](https://github.com/tolwi/hassio-ecoflow-cloud/blob/dbfe3bf18097417fced568e2e2cdcdc8f5d90eeb/custom_components/ecoflow_cloud/devices/public/stream_ac.py)
  use `powGetBpCms` and `soc`. The secondary `cmsBattSoc` can report zero on Ultra models.
- Sessy (`sessy`) registers a [Sessy Battery device](https://github.com/PimDoos/ha-sessy/blob/e33c750ad33b62a3a83e4144e449ac3006ac3952/custom_components/sessy/device.py)
  with [Power and State of Charge sensors](https://github.com/PimDoos/ha-sessy/blob/e33c750ad33b62a3a83e4144e449ac3006ac3952/custom_components/sessy/sensor.py).
  Use measured Power, never the setpoint.

These mappings come from integration source code. Hardware verification is
still open. Victron, Huawei, SolarEdge, Zendure and HomeWizard are unverified.
For these brands and unknown models, use the same manual setup.

### Read a battery controller's own forecast

Under **Configure LAHEMS2 → Home batteries**, open an individual battery and
select its **External power schedule**. Use **Device schedules** in Outlook
to view it, including projected SoC when the current SoC and capacity are
known. That SoC projection stops at the first uncovered interval.

For Sessy, check for **Power Schedule** under the battery device in Home
Assistant. If it provides the `dynamic_schedule` attribute, confirm your
controller's 15- or 60-minute interval length and the schedule's power sign.
The schedule can contain future slots while its current value is unavailable.
For other providers, use a sensor with an `intervals` attribute containing
timezone-aware `start`, `end` and signed `power_w` for each interval, as in
the [external EV schedule format](#read-energy-balance). Select the sign of
the schedule independently from the measured power sensor. Legacy date-only
Sessy schedules need a source that supplies timestamped intervals.

Trading, Zero grid and Baseline continue to use LAHEMS2's simulations.
Device schedules displays the selected controller forecasts. It can estimate
grid exchange when all batteries have a schedule and a matching household
baseline is available.

LAHEMS names each battery device after the source device, for example
**LAHEMS EcoFlow** or **LAHEMS Sessy Top**. If the source device is unnamed,
the measured power entity provides the name. Duplicate names are
disambiguated. New mirror entity IDs include the device name. Existing entity
IDs and names edited in Home Assistant are preserved.

**Trading**, **Zero grid** and **Baseline** let you preview the joint LAHEMS2
plan. The planner uses the accepted external EV schedule when the EV is
connected. Each battery has separate limits, capacity and reserve. When a
required input is missing, the panel shows why the LAHEMS2 forecast is waiting.

The panel can display the existing EcoFlow controller’s operating mode and
SoC forecast before EcoFlow is added to the joint LAHEMS2 plan. The limits and
restart settings open their Home Assistant entity dialogs. To send a command
from LAHEMS2, add EcoFlow as a home battery and map its mode helper under
**Battery controls**. The LAHEMS2 strategy buttons select a preview.

### Manual controls for individual batteries

Open **Configure LAHEMS2 → Battery controls**. Choose a battery, enable
manual control, and select its Home Assistant mode entity. Map the exact
controller options you want to expose as **Pause**, **NoM**, **Max charge**,
**Max discharge**, or **Maximise profit**. Leave unavailable modes blank.
Each controller entity belongs to one battery. Saving this configuration
does not send a command.

For Sessy, use the battery's **Power Strategy** select entity. LAHEMS2
suggests it when the measured power sensor belongs to the same Sessy device.
Only map strategies offered by the controller. If maximum charge or
discharge requires changing the separate Sessy Power Setpoint, leave those
mappings blank. For an existing EcoFlow setup, select
`input_select.ecoflow_stream_mode` and pair it with the automation that
applies that helper to the battery. Other Home Assistant controllers can
use a native select or their own input select with an application automation.

The mapped modes appear on the corresponding battery card. Administrators
can send one manual request at a time. LAHEMS2 displays the mode the
controller reports. An input select reports the requested helper value,
and measured power remains visible alongside it. NoM is blocked if a
different mapped controller is already in NoM or its current mode cannot
be verified. Keep other battery-writing automations under the selected
controller's ownership.

Manual mode requests are available in Live Mode. Shadow Mode continues
to show planning previews and accepts configuration of controller mappings.

A manual mode request also needs current battery telemetry. If the battery's
measured power or state of charge is missing, unavailable, or older than two
minutes, the mode buttons are disabled and the card says which reading is not
fresh. LAHEMS2 then sends nothing: the battery keeps the mode its controller
already has, and any change must be made on the controller itself until both
readings update again.

### Coordinated battery dispatch

The **Coordination** card previews **Trading**, **NoM**, **Pause**,
**Max charge** and **Max discharge** for the next full quarter. Max modes
allocate available headroom across the batteries using their power, reserve
and grid limits. NoM previews the existing zero-grid strategy for that
quarter. V2G Liberty remains in charge of the EV.

An administrator can enable **Configure LAHEMS2 → Fleet dispatch** with a
supervised Home Assistant script and its readiness binary sensor. In Live Mode,
when ready, **Submit this quarter to fleet controller** sends one reviewed batch.
LAHEMS2 checks a fresh snapshot, phase current availability, battery limits,
and intermediate states in which only some batteries apply their targets.
The reviewed targets must still match. The script can accept the batch or
decline it. Acceptance confirms receipt of the request.

The script is specific to the installation and must implement an independent
watchdog. It receives a `lahems2_request` dictionary with `request_id`,
`mode`, `start`, `expires_at`, `expected_ev_w`, `limits_w`, and `targets`.
Targets identify the battery by its measured-power entity and provide
`target_w` with positive watts for charging. The script must authenticate the
mapping locally, own those battery controllers, return promptly with
`request_id` and a boolean `accepted`, and enforce the start and expiry
times. Before and during the quarter the controller must recheck P1, phase
current, SoC, EV power and device readback. On a safety failure, partial
application, cancellation or expiry it must stop the batch and return all
participating batteries to verified safe control independently of LAHEMS2,
including on restart. The readiness sensor should be on only when that
controller and its watchdog are operational. Test the script on your hardware
before enabling the handoff.

### Fleet test on your Home Assistant installation

On the test build, sign in as an administrator and open
**Home Batteries → Coordination → Open Fleet test**, or go to
`/lahems2-fleet-test`. Select **Pause** first and run the test. The panel
refreshes the LAHEMS2 inputs and shows total/phase readings, EV power,
battery SoC and measured power, the proposed target and any hold reason.
It rehearses the batch without calling an HA service or arming a lease.

1. Check that the selected P1 meter reports the total, signed power and
   current for all three phases. Check that connected EV measurements and
   the accepted EV schedule agree with V2G Liberty.
2. Expand **Possible device controls** and match one battery's measured
   power entity to its controller. Possible controls are suggestions from
   the same HA device. For a controller whose command entity is listed under
   another HA device, check its existing dashboard or integration.
3. Use **Run on current readings** before and after a separately supervised
   device test. The panel shows the change in measured power from the
   previous check. **Copy test report** captures both snapshots for comparison.
   The test panel itself does not change modes or setpoints.
4. Repeat the rehearsal with NoM or Trading after forecasts are available.
   The panel reports the status of the live handoff separately. Device-side
   monitoring, safe stop and expiry still need to be verified on each model
   before submitting a real quarter.

### Battery coordination and forecast accuracy

Open **Home batteries → Coordination** to compare joint battery setpoints for
**Trading** or **Zero grid**. The next-quarter preview replaces current
battery power in the live grid measurement with the proposed setpoints and
accounts for the accepted EV schedule. The preview holds if live measurements
are stale, phase assignments or grid limits are missing, or the proposal would
exceed configured limits. This tab runs in Shadow Mode.

LAHEMS2 freezes the first valid Trading forecast for each upcoming quarter and
retains up to seven days of those forecasts. It reads actual charge and power
from Home Assistant Recorder. Include the configured battery sensors in
Recorder to see comparisons. The accuracy panel shows measured versus forecast
percentages and mean absolute error in percentage points.

After at least eight comparable quarters per battery and direction, the panel
shows a separate calibrated next-quarter estimate. It uses the median
charge-change error from quarters with comparable measured power and caps
the correction at two percentage points. The dispatch planner continues to use
the configured battery model.

### Grid and phase limits

In **Configure → Grid & tariffs**, set the total import and export limits in W
and the import and export limits that apply individually to L1, L2 and L3.
Confirm the wired phase for each battery in **Home batteries** and for the
charger in **EV**. Select **All three phases (balanced)** only for devices that
distribute their power evenly across the three phases.

The planner checks each phase and the whole connection in every 15-minute
interval. When phase limits are enabled, import and export across different
phases count separately toward their respective whole-home limits. The
accepted EV schedule takes up headroom on the charger's phase.

Open **Configure → Primary P1 meter** and choose the Home Assistant device.
LAHEMS2 proposes the total and phase sensors it can identify from names and units.
For each phase, choose **Net power**, **Consumed and produced power**, or
**No power sensor**. The next screen shows the matching power fields and the
optional current field.
Review the suggested entities and fill or correct any field. Continue without a
device to edit your current selections manually. Each phase supports current in
A or mA, signed power in W or kW, or an import and export pair. **Check readings**
opens a Home Assistant panel with live values and the age of the last report.
When the browser blocks the automatic tab, use the button in the Configure
dialog to open it. **Continue** becomes available when each selected sensor
reports a fresh value, including zero. Enable **Continue without all fresh
readings** for a sensor that only reports when import or export resumes.
Return to the original Configure tab to confirm the result.

### Backup P1 meter

Select a reserve device under **Configure → Backup P1 meter** and review its net
power and equivalent phase readings for the same grid connection.
The reserve can use another integration, units, and sign convention. Set the
shared live freshness limit under **Primary P1 meter** and the primary recovery
delay (30 seconds by default) under **Backup P1 meter**.

LAHEMS2 switches profiles when a required primary reading is unavailable or
stale. It returns after the primary reports a newer complete sample and stays
valid throughout the recovery delay. A partial profile can supply total power
and usable phase values for monitoring. The battery dashboard shows missing
phase readings with their reason and report age where available. Coordination
requires a complete meter profile. If both total readings are unavailable,
live grid power is unknown. The battery dashboard and Data Status show the
active source and its health. The LAHEMS2 device list also includes **Primary P1 meter** and
**Backup P1 meter** for the configured sources, with measurement entities and
status for each. This monitoring runs in Shadow Mode.

With no phase forecast source, the planner allows for all household demand or
all PV generation landing on any single phase. To use a tighter envelope,
select a phase forecast sensor whose `intervals` attribute contains complete
quarter-hours with `start`, `end`, `l1_w`, `l2_w` and `l3_w`. Those powers
describe household demand minus PV before EV and home-battery flows. Positive
values indicate import. A gap in a selected source ends the verified horizon.

These are quarter-hour planning limits in Shadow Mode. Live dispatch will
also need fresh per-phase current and whole-home measurements, verified
charger and battery mappings, and a stop response when data becomes stale.

## Import the editable LAHEMS2 dashboard

The [dashboard YAML](../custom_components/lahems2/lahems2-dashboard.yaml) creates
four editable tabs in a single Home Assistant dashboard.

1. In **Settings → Dashboards**, add a new dashboard from scratch. Use the
   title **LAHEMS2**, URL path **lahems2-home**, and enable **Show in sidebar**.
2. With **Advanced mode** enabled on your Home Assistant profile, open
   **Settings → Dashboards → Resources** and add `/lahems2-assets/lovelace.js`
   as a **JavaScript module**. If your resources are configured in YAML, add
   the module to that resources list instead and reload resources.
3. Open the new dashboard, enter edit mode, and choose **Raw configuration
   editor** from the overflow menu. Paste the dashboard YAML and save.
   The installed integration also serves the template at
   `/lahems2-assets/lahems2-dashboard.yaml` on your Home Assistant host.
4. Once all four tabs open, use **Configure LAHEMS2 → Dashboard** to hide the
   original LAHEMS2 and Home batteries sidebar entries. Their direct links
   remain available during migration. The separate EcoFlow dashboard can be
   hidden in Home Assistant once you have copied any layouts you want to keep.

In the visual editor you can move or remove the supplied cards and add your
own. Edit a LAHEMS2 card's `section` in its YAML configuration to change what
it displays. The cards discover LAHEMS2 sensors by their role, including after
entity renames. To choose a specific sensor, set `entity` on a battery card
or use the relevant keys in `entities` on an overview card: `actual`,
`proposed`, `energy_balance` and `data_status`. Integration upgrades update
the template. The imported dashboard and your layout changes stay in
Home Assistant.

The EcoFlow tab displays configured EcoFlow batteries and reuses the existing
EcoFlow mode helper, automation and controller forecast when available.

## Open the LAHEMS2 dashboard

After setting up the integration, select **LAHEMS2** in the Home Assistant
sidebar. The panel shows current household power, the heating proposal,
EV status, and any inputs that need attention. The **Accepted EV schedule**
chart shows charging above zero and discharging below it. Choose 6 or 24
hours, then hover, tap, or use the arrow keys to inspect an individual
quarter-hour in your Home Assistant time zone. Blank intervals have no
published target. The totals cover published intervals only.
Use **Configure LAHEMS2** to bind a schedule source and other inputs.

## View Actual and Proposed

Open the LAHEMS2 integration in **Settings → Devices & services** and select
**Actual** or **Proposed**. In **Developer Tools → States**, you can see
their full attributes. For an at-a-glance view, edit a Home Assistant dashboard,
choose **Add card → Manual**, and paste the
[Shadow Mode card YAML](shadow-mode-card.yaml). Use your actual entity
IDs if Home Assistant assigned different ones.

**Actual** displays the active indoor temperature, thermostat setpoint and
readings from your configured sources. **Proposed** explains the current
comfort check and, when configured, compares the current import tariff to the
pellet threshold. Enter the threshold in your Home Assistant currency per kWh.
Configure the ESPHome pellet switch to enable this comparison. **Review pellet heat**
is a prompt for manual review. The proposal does not model pellet budget,
shared-circuit constraints, future tariffs, PV forecasts, or EV schedules.

## Read Energy Balance

Open **Settings → Devices & services → LAHEMS2 → Configure** to add the
optional EV connection, charge level, departure timestamp and required
departure charge. Set the grid and EV power signs for your meters and enter
import and export limits in watts if known. Existing profiles default to
positive grid import and positive EV charging. Batteries keep their own
configured sign convention.

**Energy Balance** shows grid, solar, EV and stationary battery power
separately. Positive storage power means charging. The unallocated load is
grid plus measured PV minus measured EV and battery power. It includes any
unmetered loads or generation. It is unknown if the grid source is an energy
counter or a configured flow has no usable power reading.

For a future EV plan, select a Home Assistant sensor whose `intervals` attribute
contains rows such as:

```yaml
intervals:
  - start: "2027-01-01T02:00:00+00:00"
    end: "2027-01-01T02:30:00+00:00"
    power_w: 2000
```

The schedule uses the configured EV sign. LAHEMS2 averages power over each
fully covered 15-minute interval for up to 48 hours. Gaps remain unknown.
Expired schedules and disconnected EVs supply no schedule intervals.
A current-power setpoint or a calendar state alone supplies no future plan.
The external controller continues to own the EV schedule. The
[V2G Liberty fork](https://github.com/johannesdeboer/addon-v2g-liberty) publishes
it as `sensor.v2g_liberty_accepted_ev_schedule`. Select that sensor as
**Scheduled EV power from the external controller** in **Configure**.
[Accepted schedule export](v2g-liberty-schedule.md).

To uninstall, remove the LAHEMS2 integration entry in **Devices & services**
and then remove the component through the Marketplace or remove the manually
copied component folder and restart. Configuration is stored with the Home
Assistant entry and survives integration updates.

## Shadow planning

### Compare a stationary battery plan in Shadow Mode

In **Configure → Shadow planning**, check the sources listed for empty fields.
LAHEMS2 can reuse the linked tariff sensors when they contain future prices.
Select PV forecasts under **Solar** if you have configured solar production.

With no household forecast selected, LAHEMS2 estimates demand from Recorder.
It uses grid power plus solar production, less EV and battery charging (with
discharging counted in the opposite direction). This includes existing heating
load. An estimate for a quarter needs readings from at least two comparable
days in the past seven days, using the same local time on weekdays or weekends.
In the first week the dashboard shows when LAHEMS2 is still learning. The
energy plan starts once the next quarter has enough history and may initially
cover fewer hours. Heating comparisons appear as enough heat pump data becomes
available. Select an explicit forecast to skip the learning period. A forecast sensor
provides a list in its `intervals` attribute:

```yaml
intervals:
  - start: "2027-01-01T02:00:00+00:00"
    end: "2027-01-01T02:15:00+00:00"
    power_w: 2000
```

Use average watts for demand and PV. For prices, replace `power_w` with
`price_per_kwh` and give the sensor a unit such as `EUR/kWh`. Demand includes
heating and excludes separate EV, solar and battery flows. If the EV is
connected, the accepted external schedule is fixed in both plans. LAHEMS2
compares contiguous complete quarters starting with the next full quarter, up
to 24 hours, and stops at the first missing input.

The ENTSO-e integration's **Average electricity price** entity can supply native
quarter-hour prices. Select it for the applicable forecast and configure the
other tariff independently. Forecast.Solar is available through **Configure →
Solar**. Select one sensor per Forecast.Solar installation. LAHEMS2 reads Home
Assistant's cached forecast, distributes each hourly Wh estimate evenly over
its four quarters, and counts each installation once. Uncovered hours remain
unknown.

AIO Energy Management's cheapest-hours entities can inform scheduling rules.
Their on/off windows do not carry prices or expected demand. Day Ahead Optimizer
forecast data can be exposed through the generic interval format when the
source has been verified as household demand before EV and battery dispatch.

The sidebar shows the idle-battery baseline and estimated cost of the proposal.
Select a quarter to see its net grid power, battery targets and projected
state of charge. The proposal respects battery power limits, reserve and
configured grid limits. It models charge/discharge losses using a configurable
round-trip efficiency (90% by default) and preserves starting battery energy
at the end. Battery charge during EV export is limited to independent PV
surplus. Batteries are planned in configured order with discrete energy
levels. The battery-only comparison keeps the demand forecast fixed, including heating.
LAHEMS2 only reads the Home Assistant entities and excludes proposed intervals
from Recorder attributes.

The **Energy strategy** section compares the following plans using the same
forecasts and accepted EV schedule. Selecting a strategy previews its estimated
net cost, grid exchange and quarter-hour power flows in Shadow Mode.

| Strategy | What changes in the simulation |
| --- | --- |
| No intervention | Keeps the demand forecast and external EV schedule, with LAHEMS2-controlled batteries idle. |
| Zero grid exchange | Prioritises less total grid import plus export, then lower net cost. Remaining exchange is shown per quarter. |
| Price trading | Prioritises lower forecast net cost. When enabled, it can also propose earlier space heating within the comfort band. |

Grid cost and revenue use the configured energy tariffs. EV charging cost and
discharge value are the difference to the grid bill with the accepted EV power
removed from each selected quarter. This includes effects on self-consumption.
Those figures are already included in the strategy total. The comparison does
not model equipment wear or fixed fees.

### Include the heat pump and pellet stove in Shadow Mode

The **Heating** card shows measured electrical power when you link the heat
pump meter. Its future electricity use is part of the household demand
forecast. For quarter-hour detail, use the Recorder estimate from the configured
space-heating power meter or select a **Heat pump electrical demand forecast**
under **Configure → Shadow planning**. Use a meter or forecast for space
heating only. This power is already included in household demand. An explicit
forecast uses the same `power_w` format.

In **Configure → Pellet stove**, attach the thermostats and temperature sensors
in the rooms the stove can heat. The stove appears as its own Home Assistant
device and dashboard card. If your stove has no fuel sensor, leave stock blank
or link a Home Assistant Number helper in kilograms and update your estimate
when you refill or check the hopper. A source in percent needs the full hopper
size in kilograms. Zero is an empty stock estimate. A missing reading means
stock is unknown. A stove that is off or has no heat request gives no evidence
of remaining fuel.

To compare pellet heat, enter the fuel price, useful heat per kilogram, stove
thermal output and representative heat-pump COP. Enable stove replacement
only if the heat-pump forecast covers the load the pellet stove can actually
serve. The proposal uses the reported stock estimate in its calculation and stops
allocating pellets when it cannot cover another interval. Heater load outside
the selected forecast stays in the household demand.

### Predict room temperature and compare space-heating costs

Under **Configure → Shadow planning**, enable **Compare space-heating schedules
using Recorder history** and review the allowed deviation from the thermostat
setpoint. Bind the room and outdoor temperature sensors, thermostat, and a power
meter that covers the space-heating heat pump. Keep domestic-hot-water equipment
out of the space-heating power measurement and its forecast.

LAHEMS2 fits a single room model from up to three days of Home Assistant Recorder
data. It needs heating and passive-cooling periods and validates two-hour
predictions against later history. It reads the existing history and keeps only
the fitted model in memory. If a pellet stove is configured, its linked heat
request must be available and off for the forecast. Calibration excludes
quarters with a pellet request. Heat from a manual stove or other unmeasured
sources may affect the model.

Use the space-heating power estimate included in household demand. For
outdoor temperature, select any Home Assistant weather entity whose provider
supports hourly forecasts, or a forecast sensor with quarter timestamps and a
`temperature_c` field. LAHEMS2 applies each hourly forecast to its four
quarters. Leave the field empty to hold the current outdoor temperature
constant. The room forecast covers up to six hours.
Temperature and comfort at the end of each quarter are available in the
dashboard. Price trading can move heat-pump demand up to two hours earlier,
preserving the forecast electrical energy and checking comfort, grid limits,
and the available heat-pump power estimated from the calibration period.

The heating cost comparison prices the same estimated useful heat across
the heat pump, pellets and a manual wood stove. Set COP under **Heating** and
pellet fuel assumptions under **Pellet stove**. Under **Wood stove**, enter the
price and useful heat per kilogram to add the optional device in Home Assistant.
Clear both fields to remove it. Wood is an estimate of fuel cost
for energy-equivalent heating. Room coverage and the stove's heat release over
time are outside this cost comparison.

The proposal shows heat-pump power, pellets used, projected stock and pellet
cost. Projected consumption does not change the Home Assistant helper.
Battery and accepted EV power enter the same net household balance.
V2G Liberty owns its schedule. The planner does not predict room temperatures,
model stove start-up or send device commands.

See the [energy planning roadmap](energy-planning-roadmap.md) for
stationary battery optimisation, bidirectional EVs and external controllers.

## GitHub testing and release

On GitHub, open **Actions → Validate LAHEMS2**. The workflow runs the Home
Assistant Core integration tests and Hassfest. When the test job passes,
download **lahems2-test-install** from the run's artifacts. Extract it and use
the manual test-instance installation above. The HACS Action runs when the
repository is public and can be validated for Marketplace.

Run the Core integration tests in a Python 3.14.2 or newer environment.

```sh
python -m pip install -r requirements-test.txt
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

Run the standalone validation and fallback tests with
`python -m unittest discover -s tests -p test_model.py`.

Before publishing a release:

- Run the Core 2026.11.1 tests, Hassfest, and the HACS Action. Set a GitHub
  repository description and topics and enable Issues for HACS validation.
- On a separate Home Assistant 2026.11.1 instance, install cleanly and complete
  setup with and without a pellet switch. Exercise the area picker, cross-area
  selection, **Configure**, and Data Status in the browser. Replace the
  installed build with the release candidate, restart, and confirm that
  bindings, entity identity, and Shadow Mode persist.
- Confirm the MIT license for publication and review any future code or
  fixtures brought over from private prototypes. The tests in this milestone
  use synthetic entities.
- Match the version in `manifest.json` to the release tag,
  publish the GitHub release, and verify installation from the repository URL
  through Marketplace. Catalog listing is optional.

[Marketplace custom repositories](https://www.home-assistant.io/integrations/marketplace/#custom-repositories)
· [Publishing a custom integration](https://contributors.home-assistant.io/marketplace/guides/integrations/)
