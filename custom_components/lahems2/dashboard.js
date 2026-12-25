const VIEWS = ["actual", "proposed", "energy_balance", "data_status"];

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function usableState(entity, fallback) {
  return entity && !["unknown", "unavailable"].includes(entity.state)
    ? entity.state
    : fallback;
}

const STYLES = `
  :host {
    display: block; height: 100%; overflow: auto;
    color: var(--primary-text-color, #172421);
    background: var(--primary-background-color, #f2f5f3);
    --energy-house-color: #6b7b99;
    --energy-solar-color: #d7a72b;
    --energy-grid-import-color: #466bc7;
    --energy-grid-export-color: #2b9689;
    --energy-ev-color: #8268c8;
    --energy-battery-in-color: #00897b;
    --energy-battery-out-color: #d4622f;
    --energy-heat-color: #8268c8;
  }
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  :host([embedded]) { height: auto; overflow: visible; background: transparent; }
  :host([embedded]) main { max-width: none; padding: 0; }
  :host([embedded]) section { margin-top: 0; }
  header {
    display: flex; align-items: center; gap: 12px; padding: 0 20px; min-height: 56px;
    color: var(--app-header-text-color, var(--primary-text-color, #172421));
    background: var(--app-header-background-color, var(--card-background-color, #fff));
  }
  header strong { font-size: 20px; }
  header a { color: inherit; margin-inline-start: auto; }
  header a:focus-visible { outline: 2px solid var(--primary-color, #00796b); outline-offset: 2px; }
  main { max-width: 1320px; margin: auto; padding: clamp(12px, 3vw, 32px); }
  .intro { border-inline-start: 4px solid var(--primary-color, #00796b); padding-inline-start: 16px; margin-bottom: 20px; }
  h1, h2, p { margin: 0; }
  h1 { font-size: clamp(25px, 4vw, 34px); line-height: 1.15; margin-bottom: 6px; }
  h2 { font-size: 19px; margin-bottom: 10px; }
  p, li { line-height: 1.5; }
  .detail { color: var(--secondary-text-color, #465753); }
  .lines, dd { white-space: pre-line; }
  .cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr)); gap: 12px; }
  section {
    min-width: 0; padding: clamp(14px, 2vw, 20px);
    background: var(--card-background-color, #fff);
    border: 1px solid var(--divider-color, #d3dfda); border-radius: 12px;
  }
  .schedule, .shadow-plan { margin-top: 12px; }
  dl { margin: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(105px, 1fr)); gap: 12px; }
  dt { color: var(--secondary-text-color, #465753); }
  dd { margin: 2px 0 0; font-size: 17px; font-weight: 600; }
  .schedule-head { display: flex; flex-wrap: wrap; align-items: start; gap: 8px 16px; justify-content: space-between; }
  select { font: inherit; color: inherit; background: inherit; border: 1px solid var(--divider-color, #b2bfba); border-radius: 6px; padding: 6px; }
  select:focus-visible {
    outline: 2px solid var(--primary-color, #00796b);
    outline-offset: 2px;
  }
  .schedule dl { margin: 14px 0; }
  .shadow-plan dl { margin-block: 12px; }
  .strategy-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 190px), 1fr)); gap: 10px; margin-block: 14px; }
  .strategy {
    display: grid; gap: 5px; text-align: start; border: 1px solid var(--divider-color, #d3dfda);
    border-radius: 12px; padding: 12px; color: inherit; background: transparent; cursor: pointer; font: inherit;
  }
  .strategy:focus-visible {
    outline: 2px solid var(--primary-color, #00796b);
    outline-offset: 2px;
  }
  .strategy[aria-pressed="true"] { border-color: var(--primary-color, #00796b); box-shadow: inset 0 0 0 1px var(--primary-color, #00796b); }
  .strategy strong { font-size: 15px; }
  .strategy .strategy-cost { font-weight: 700; font-size: 22px; font-variant-numeric: tabular-nums; }
  .strategy small { color: var(--secondary-text-color, #465753); }
  .flow-timeline { display: grid; gap: 4px; margin-block: 16px; }
  .flow-lane { display: grid; gap: 8px; grid-template-columns: clamp(65px, 14%, 105px) minmax(0, 1fr); align-items: center; }
  .flow-lane span { font-size: 12px; }
  .flow-plot {
    height: 36px; position: relative; display: flex; align-items: stretch; isolation: isolate;
    background: var(--secondary-background-color, #f0f4f4); border-radius: 5px; cursor: crosshair;
  }
  .flow-plot::before { content: ""; position: absolute; inset: 50% 0 auto; border-top: 1px solid var(--divider-color, #9aadb1); z-index: -1; }
  .flow-column { flex: 1; position: relative; min-width: 0; }
  .flow-bar { position: absolute; inset-inline: 0 1px; opacity: .92; border-radius: 1px; }
  .flow-plot .flow-marker { position: absolute; inset-block: 0; border-inline-start: 2px solid var(--primary-text-color, #172421); pointer-events: none; }
  .flow-ticks { grid-column: 2; display: flex; justify-content: space-between; color: var(--secondary-text-color, #465753); }
  .shadow-plan h3 { margin: 16px 0 6px; }
  .room-forecast { display: block; width: 100%; max-width: 680px; margin-block: 10px; }
  .schedule-chart { margin-top: 14px; }
  .chart-grid {
    direction: ltr; display: grid; grid-template-columns: auto minmax(0, 1fr);
    grid-template-rows: 126px auto; gap: 4px 8px;
    font-size: 12px; color: var(--secondary-text-color, #465753);
    font-variant-numeric: tabular-nums;
  }
  .chart-scale { display: flex; flex-direction: column; justify-content: space-between; text-align: end; }
  .chart-plot {
    position: relative; border-block: 1px solid var(--divider-color, #d3dfda);
    background: var(--secondary-background-color, var(--primary-background-color, #f2f5f3));
    cursor: crosshair;
  }
  .chart-plot:focus-visible { outline: 2px solid var(--primary-color, #00796b); outline-offset: 3px; }
  .chart-zero { position: absolute; inset: 50% 0 auto; border-top: 1px solid currentColor; }
  .chart-bar { position: absolute; top: 50%; }
  .charge { background: var(--energy-battery-in-color, #00897b); }
  .discharge { background: var(--energy-battery-out-color, #d4622f); }
  .chart-idle { background: currentColor; }
  .chart-marker {
    position: absolute; inset-block: 0; border-inline-start: 1px dashed currentColor;
    pointer-events: none;
  }
  .chart-time { grid-column: 2; display: flex; justify-content: space-between; gap: 4px; }
  .chart-legend { display: flex; flex-wrap: wrap; gap: 4px 14px; }
  .chart-legend span::before {
    content: ""; display: inline-block; width: 9px; height: 9px; margin-inline-end: 5px;
    border-radius: 2px;
  }
  .chart-legend .legend-charge::before { background: var(--energy-battery-in-color, #00897b); }
  .chart-legend .legend-discharge::before { background: var(--energy-battery-out-color, #d4622f); }
  .chart-reading { min-height: 2.8em; margin-top: 4px; }
  @media (max-width: 480px) {
    .chart-time span:nth-child(even) { display: none; }
  }
  .attention { margin-top: 12px; }
  .attention li + li { margin-top: 10px; }
  .attention li p { overflow-wrap: anywhere; }
  ul { margin: 8px 0 0; padding-inline-start: 20px; }
`;

class Lahems2Overview extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"});
    this.hours = 6;
    this.sources = {};
    this.cards = {};
    const style = element("style", STYLES);
    const header = element("header");
    this.labels = [];
    const bind = (node, text, attribute) => {
      this.labels.push(() => {
        if (attribute) node.setAttribute(attribute, text());
        else node.textContent = text();
      });
      return node;
    };
    this.menu = element("ha-menu-button");
    this.labels.push(() => { this.menu.label = this.t("open_home_assistant_menu", "Open Home Assistant menu"); });
    this.settings = bind(element("a"), () => this.t("configure_lahems2", "Configure LAHEMS2"));
    this.settings.href = "/config/integrations/integration/lahems2";
    this.settings.hidden = true;
    header.append(this.menu, element("strong", "LAHEMS2"), this.settings);
    const main = element("main");
    const intro = element("div", undefined, "intro");
    this.operatingMode = element("p", undefined, "detail lines");
    intro.append(bind(element("h1"), () => this.t("energy_overview", "Energy overview")), this.operatingMode);
    const cards = element("div", undefined, "cards");
    for (const [key, label] of [["flow", () => this.t("power_now", "Power now")], ["heat", () => this.t("heating", "Heating")], ["ev", () => this.t("electric_vehicle", "Electric vehicle")]]) {
      const section = element("section");
      this.cards[key] = element("div");
      section.append(bind(element("h2"), label), this.cards[key]);
      cards.append(section);
    }
    this.pelletCard = element("section");
    this.pelletCard.hidden = true;
    cards.append(this.pelletCard);
    const schedule = element("section", undefined, "schedule");
    const scheduleHead = element("div", undefined, "schedule-head");
    this.horizon = element("select");
    bind(this.horizon, () => this.t("ev_schedule_time_range", "EV schedule time range"), "aria-label");
    for (const hours of [6, 24]) {
      const option = bind(element("option"), () => this.t("next_hours", "Next {hours} hours", {hours}));
      option.value = String(hours);
      this.horizon.append(option);
    }
    this.horizon.addEventListener("change", () => {
      this.hours = Number(this.horizon.value);
      this.renderSchedule();
    });
    scheduleHead.append(bind(element("h2"), () => this.t("accepted_ev_schedule", "Accepted EV schedule")), this.horizon);
    this.schedule = element("div");
    schedule.append(scheduleHead, this.schedule);
    this.shadowPlan = element("section", undefined, "shadow-plan");
    this.shadowPlan.hidden = true;
    this.attention = element("section", undefined, "attention");
    this.header = header;
    this.intro = intro;
    this.sections = {overview: cards, schedule, shadow: this.shadowPlan, status: this.attention};
    main.append(intro, cards, this.shadowPlan, schedule, this.attention);
    this.shadowRoot.append(style, header, main);
  }

  set narrow(value) {
    this.menu.narrow = value;
  }

  setConfig(config) {
    const section = config.section ?? "overview";
    if (!Object.hasOwn(this.sections, section)) throw new Error(this.t("choose_overview_schedule_shadow_or_status", "Choose overview, schedule, shadow or status."));
    this.dashboardSection = section;
    this.entityIds = config.entities ?? {};
    this.setAttribute("embedded", "");
    this.header.hidden = true;
    this.intro.hidden = true;
    for (const [name, node] of Object.entries(this.sections)) node.hidden = name !== section;
    this.formatKey = undefined;
    if (this._hass) this.hass = this._hass;
  }

  static getStubConfig() { return {section: "overview"}; }

  connectedCallback() { this.subscribeSnapshot(); }

  disconnectedCallback() { this.unsubscribeSnapshot(); }

  subscribeSnapshot() {
    const connection = this._hass?.connection;
    if (!this.isConnected || !connection || this.snapshotConnection === connection) return;
    this.unsubscribeSnapshot();
    this.snapshotConnection = connection;
    const subscription = {};
    this.snapshotSubscription = subscription;
    connection.subscribeMessage(snapshot => {
      if (this.snapshotSubscription !== subscription) return;
      this.snapshot = snapshot;
      if (this.formatKey) this.renderSections();
    }, {type: "lahems2/subscribe_snapshot"}).then(unsubscribe => {
      if (this.snapshotSubscription === subscription) subscription.unsubscribe = unsubscribe;
      else return unsubscribe();
    }).catch(error => {
      if (this.snapshotSubscription === subscription) this.unsubscribeSnapshot();
      console.warn("LAHEMS2 snapshot subscription", error);
    });
  }

  unsubscribeSnapshot() {
    const unsubscribe = this.snapshotSubscription?.unsubscribe;
    this.snapshotSubscription = undefined;
    this.snapshotConnection = undefined;
    this.snapshot = undefined;
    unsubscribe?.().catch(() => {});
  }

  t(key, fallback, values = {}) {
    const id = "component.lahems2.common.panel_" + key;
    const localized = this._hass?.localize?.(id, values);
    if (localized && localized !== id) return localized;
    const message = this.resources?.[id] ?? fallback;
    return message.replace(/\{(\w+)\}/g, (_, name) => values[name]);
  }

  // Custom panels may not have the integration's common strings in hass.localize.
  async loadLabels(hass, language) {
    this.language = language;
    this.resources = undefined;
    this.labels.forEach(update => update());
    if (!hass.callWS) return;
    try {
      const {resources} = await hass.callWS({
        type: "frontend/get_translations", integration: ["lahems2"], category: "common", language,
      });
      if (language !== this.language) return;
      this.resources = resources;
    } catch (error) {
      console.warn("LAHEMS2 translations", error);
      return;
    }
    this.labels.forEach(update => update());
    this.scheduleKey = this.shadowPlanKey = undefined;
    this.renderSections();
  }

  set hass(hass) {
    this._hass = hass;
    const language = hass.locale?.language ?? hass.language ?? "en";
    if (language !== this.language) this.loadLabels(hass, language);
    this.subscribeSnapshot();
    this.menu.hass = hass;
    this.settings.hidden = !hass.user?.is_admin;
    const previous = this.sources;
    const sources = {};
    const missing = new Set(VIEWS);
    for (const view of VIEWS) {
      if (this.entityIds?.[view]) {
        sources[view] = hass.states[this.entityIds[view]];
        missing.delete(view);
        continue;
      }
      const entity = hass.states[previous[view]?.entity_id];
      if (entity?.attributes.lahems2_view === view) {
        sources[view] = entity;
        missing.delete(view);
      }
    }
    if (missing.size) {
      for (const entity of Object.values(hass.states)) {
        const view = entity.attributes.lahems2_view;
        if (missing.delete(view)) sources[view] = entity;
        if (!missing.size) break;
      }
    }
    const formatKey = `${language}/${hass.config.time_zone}`;
    if (formatKey === this.formatKey && VIEWS.every((view) => previous[view] === sources[view])) return;
    this.sources = sources;
    this.formatKey = formatKey;
    this.number = new Intl.NumberFormat(language, {maximumFractionDigits: 2});
    this.clock = new Intl.DateTimeFormat(language, {
      timeZone: hass.config.time_zone, month: "short", day: "numeric",
      hour: "2-digit", minute: "2-digit", timeZoneName: "short",
    });
    this.axisClock = new Intl.DateTimeFormat(language, {
      timeZone: hass.config.time_zone, hour: "2-digit", minute: "2-digit",
    });
    this.renderSections();
  }

  renderSections() {
    if (!this.dashboardSection || ["overview", "status"].includes(this.dashboardSection)) this.renderOverview();
    if (!this.dashboardSection || this.dashboardSection === "schedule") this.renderSchedule();
    if (!this.dashboardSection || this.dashboardSection === "shadow") this.renderShadowPlan();
  }

  money(value, currency) {
    if (!/^[A-Za-z]{3}$/.test(currency ?? "") || value == null || value === "" || !Number.isFinite(Number(value))) {
      return this.quantity(value, currency ?? "");
    }
    return new Intl.NumberFormat(this.language, {style: "currency", currency}).format(value);
  }

  quantity(value, unit) {
    if (value == null || value === "" || !Number.isFinite(Number(value))) return this.t("unavailable", "Unavailable");
    return `${this.number.format(value)} ${unit}`.trim();
  }

  flow(watts, positive, negative) {
    if (!Number.isFinite(watts)) return this.t("unavailable", "Unavailable");
    if (watts === 0) return this.t("idle", "Idle");
    return `${watts > 0 ? positive : negative} ${this.quantity(Math.abs(watts) / 1000, "kW")}`;
  }

  metrics(rows) {
    const list = element("dl");
    for (const [label, value] of rows) {
      const item = element("div");
      item.append(element("dt", label), element("dd", value));
      list.append(item);
    }
    return list;
  }

  dataStatusLabel(entity) {
    if (!entity) return this.t("waiting_for_lahems2", "Waiting for LAHEMS2");
    const label = this._hass.formatEntityState?.(entity);
    if (label && label !== entity.state) return label;
    switch (entity.state) {
      case "ready": return "Ready";
      case "check_inputs": return "Check inputs";
      case "unavailable": return this.t("unavailable", "Unavailable");
      default: return this.t("unknown", "Unknown");
    }
  }

  renderOverview() {
    const {actual, proposed, energy_balance: balance, data_status: status} = this.sources;
    const power = {...balance?.attributes, ...this.snapshot?.energy_balance};
    this.operatingMode.textContent = power.live_mode ? this.t("live_mode_battery_commands_available", "Live Mode\nBattery commands available") :
      this.t("shadow_mode_monitoring_and_planning_only", "Shadow Mode\nMonitoring and planning only");
    const heat = {...actual?.attributes, ...this.snapshot?.actual};
    const batteries = Array.isArray(power.batteries) ? power.batteries : [];
    this.cards.flow.replaceChildren(this.metrics([
      [this.t("grid", "Grid"), this.flow(power.grid_w, this.t("importing", "Importing"), this.t("exporting", "Exporting"))],
      [this.t("solar", "Solar"), this.quantity(power.pv_w == null ? null : power.pv_w / 1000, "kW")],
      ...batteries.map((battery, index) => [
        this.t("home_battery_number", "Home battery {number}", {number: index + 1}), this.flow(battery.power_w, this.t("charging", "Charging"), this.t("discharging", "Discharging")),
      ]),
    ]));
    this.cards.heat.replaceChildren(
      this.metrics([
        [this.t("indoor_temperature", "Indoor temperature"), this.quantity(heat.indoor_temperature, heat.indoor_temperature_unit || "")],
        [this.t("setpoint", "Setpoint"), this.quantity(heat.comfort_target, heat.comfort_target_unit || "")],
        [this.t("heat_pump_electrical_power", "Heat pump electrical power"), this.quantity(heat.heat_pump_power_w == null ? null : heat.heat_pump_power_w / 1000, "kW")],
      ]),
      element("p", this.t("proposal", "Proposal: {state}", {state: usableState(proposed, this.t("unavailable", "Unavailable"))})),
      element("p", proposed?.attributes.reason || "", "detail"),
    );
    const pellet = heat.pellet_stove;
    this.pelletCard.hidden = !pellet;
    if (pellet) {
      const rooms = Object.values(pellet.rooms);
      this.pelletCard.replaceChildren(
        element("h2", this.t("pellet_stove", "Pellet stove")),
        element("p", pellet.status, "detail"),
        this.metrics([
          [this.t("estimated_fuel_stock", "Estimated fuel stock"), this.quantity(pellet.stock_kg, "kg")],
          ...rooms.map((room) => [
            room.name,
            room.comfort_target != null ? this.t("setpoint_target", "Setpoint: {target}", {target: this.quantity(room.comfort_target, room.comfort_target_unit || "")})
              : room.usable ? this.quantity(room.reading, room.unit || "") : room.status,
          ]),
        ]),
      );
    }
    this.cards.ev.replaceChildren(this.metrics([
      [this.t("connection", "Connection"), power.ev_connected === true ? this.t("connected", "Connected") : power.ev_connected === false ? this.t("disconnected", "Disconnected") : this.t("unknown", "Unknown")],
      [this.t("state_of_charge", "State of charge"), this.quantity(power.ev_soc_percent, "%")],
      [this.t("charger_power", "Charger power"), this.flow(power.ev_w, this.t("charging", "Charging"), this.t("discharging", "Discharging"))],
    ]));
    const issues = Object.entries(this.snapshot?.data_status?.roles ?? status?.attributes.roles ?? {})
      .filter(([, reading]) => !["Available", "Not configured"].includes(reading.status));
    const list = element("ul");
    for (const [name, reading] of issues) {
      const item = element("li");
      item.append(element("strong", `${reading.display_name ?? name}: ${reading.status}`));
      if (reading.entity_id) {
        const source = reading.entity_name && reading.entity_name !== reading.entity_id
          ? `${reading.entity_name} (${reading.entity_id})` : reading.entity_id;
        item.append(element("p", source, "detail"));
      }
      if (reading.reading != null) {
        item.append(element("p", this.t("last_value", "Last value: {value}{unit}", {value: reading.reading, unit: reading.unit ? ` ${reading.unit}` : ""}), "detail"));
      }
      if (reading.last_reported) {
        item.append(element("p", this.t("last_reported", "Last reported: {time}", {time: this.clock.format(new Date(reading.last_reported))}), "detail"));
      }
      if (reading.status === "Stale reading" && reading.max_age_minutes != null) {
        item.append(element("p",
          this.t("reading_expiry", "LAHEMS2 stops using this reading after {minutes} minutes without a new report.", {minutes: reading.max_age_minutes}),
          "detail",
        ));
      }
      if (reading.status === "Missing source") {
        item.append(element("p", this.t("select_a_source_for_this_input", "Select a source for this input in Configure LAHEMS2."), "detail"));
      }
      if (reading.entity_renamed && reading.previous_entity_id) {
        item.append(element("p", this.t("previous_entity_id", "Previous entity ID: {id}", {id: reading.previous_entity_id}), "detail"));
      }
      if (reading.area_changed) {
        item.append(element("p", this.t("area_changed_from_to", "Area changed from {previous} to {current}.", {previous: reading.previous_area, current: reading.current_area}), "detail"));
      }
      list.append(item);
    }
    this.attention.replaceChildren(element("h2", this.t("data_status", "Data status")), element("p", this.dataStatusLabel(status)));
    if (issues.length) this.attention.append(list);
  }

  renderSchedule() {
    const balance = this.sources.energy_balance;
    if (!this.clock) return;
    const state = usableState(balance, this.t("schedule_source_unavailable", "Schedule source unavailable"));
    const windows = this.snapshot?.energy_balance?.external_ev_schedule ?? balance?.attributes.external_ev_schedule;
    const now = Date.now();
    const key = JSON.stringify([this.formatKey, this.hours, Math.floor(now / 60_000), state, windows]);
    if (key === this.scheduleKey) return;
    this.scheduleKey = key;
    const hadFocus = this.shadowRoot.activeElement?.classList.contains("chart-plot");
    this.schedule.replaceChildren(element("p", state, "detail"));
    if (!Array.isArray(windows) || !windows.length) return;
    const until = now + this.hours * 3_600_000;
    const rows = [];
    let charge = 0;
    let discharge = 0;
    let covered = 0;
    for (const entry of windows) {
      const start = Date.parse(entry.start);
      const end = Date.parse(entry.end);
      const length = Math.min(end, until) - Math.max(start, now);
      if (!(length > 0) || !Number.isFinite(entry.power_w)) continue;
      rows.push({start, end, power: entry.power_w});
      covered += length;
      const kwh = entry.power_w * length / 3_600_000_000;
      charge += Math.max(0, kwh);
      discharge += Math.max(0, -kwh);
    }
    if (!rows.length) {
      this.schedule.append(element("p", this.t("no_schedule_intervals_in_this_time", "No schedule intervals in this time range.")));
      return;
    }
    this.schedule.append(this.metrics([
      [this.t("scheduled_charging", "Scheduled charging"), this.quantity(charge, "kWh")],
      [this.t("scheduled_discharging", "Scheduled discharging"), this.quantity(discharge, "kWh")],
      [this.t("plan_coverage", "Plan coverage"), this.t("hours_covered", "{covered} of {hours} h", {covered: this.quantity(covered / 3_600_000, "h"), hours: this.hours})],
    ]));
    if (covered < until - now) {
      this.schedule.append(element("p", this.t("blank_intervals_have_no_published_power", "Blank intervals have no published power target."), "detail"));
    }
    this.renderScheduleChart(rows, now, until, hadFocus);
  }

  renderScheduleChart(rows, start, end, restoreFocus) {
    const chart = element("div", undefined, "schedule-chart");
    const grid = element("div", undefined, "chart-grid");
    const scale = Math.max(1, Math.ceil(Math.max(...rows.map((row) => Math.abs(row.power))) / 1000));
    const labels = element("div", undefined, "chart-scale");
    for (const value of [scale, 0, -scale]) labels.append(element("span", this.quantity(value, "kW")));
    const plot = element("div", undefined, "chart-plot");
    plot.tabIndex = 0;
    plot.setAttribute("role", "group");
    plot.setAttribute("aria-label", this.t("schedule_description", "Scheduled EV power. Use the arrow keys to inspect quarter-hour targets."));
    plot.append(element("span", undefined, "chart-zero"));
    const duration = end - start;
    const position = (time) => (time - start) / duration * 100;
    for (const row of rows) {
      const kind = row.power > 0 ? "charge" : row.power < 0 ? "discharge" : "chart-idle";
      const bar = element("span", undefined, `chart-bar ${kind}`);
      const height = Math.abs(row.power) / (scale * 1000) * 50;
      const left = position(Math.max(row.start, start));
      bar.style.left = `${left}%`;
      bar.style.width = `${position(Math.min(row.end, end)) - left}%`;
      bar.style.height = row.power === 0 ? "2px" : `${height}%`;
      bar.style.top = `${50 - (row.power > 0 ? height : 0)}%`;
      plot.append(bar);
    }
    const marker = element("span", undefined, "chart-marker");
    plot.append(marker);
    const ticks = element("div", undefined, "chart-time");
    for (let i = 0; i <= 4; i++) {
      ticks.append(element("span", this.axisClock.format(start + i * duration / 4)));
    }
    const legend = element("div", undefined, "chart-legend detail");
    legend.append(element("span", this.t("charging", "Charging"), "legend-charge"), element("span", this.t("discharging", "Discharging"), "legend-discharge"));
    const reading = element("p", undefined, "chart-reading lines");
    reading.setAttribute("role", "status");
    const quarter = 15 * 60_000;
    const inspect = (time) => {
      this.inspectedScheduleTime = Math.max(start, Math.min(end - 1, time));
      const row = rows.find(({start, end}) => start <= this.inspectedScheduleTime && this.inspectedScheduleTime < end);
      const from = row?.start ?? Math.floor(this.inspectedScheduleTime / quarter) * quarter;
      const to = row?.end ?? from + quarter;
      marker.style.left = `${position(Math.max(start, from))}%`;
      const power = row ? this.flow(row.power, this.t("charge", "Charge"), this.t("discharge", "Discharge")) : this.t("no_published_target", "No published target");
      const detail = `${this.clock.format(from)} – ${this.axisClock.format(to)}\n${power}`;
      if (reading.textContent !== detail) reading.textContent = detail;
    };
    const inspectPointer = (event) => {
      const bounds = plot.getBoundingClientRect();
      if (bounds.width) inspect(start + (event.clientX - bounds.left) / bounds.width * duration);
    };
    plot.addEventListener("pointermove", (event) => {
      if (event.pointerType === "mouse") inspectPointer(event);
    });
    plot.addEventListener("click", inspectPointer);
    plot.addEventListener("keydown", (event) => {
      const current = this.inspectedScheduleTime;
      const times = {
        ArrowLeft: current - quarter, ArrowRight: current + quarter,
        Home: start, End: end - 1,
      };
      if (!Object.hasOwn(times, event.key)) return;
      event.preventDefault();
      inspect(times[event.key]);
    });
    inspect(this.inspectedScheduleTime ?? Math.max(start, rows[0].start));
    grid.append(labels, plot, ticks);
    chart.append(grid, legend, reading);
    this.schedule.append(chart);
    if (restoreFocus) plot.focus({preventScroll: true});
  }

  renderShadowPlan() {
    const attributes = {...this.sources.energy_balance?.attributes, ...this.snapshot?.energy_balance};
    const plan = attributes?.shadow_plan;
    this.shadowPlan.hidden = !plan && this.dashboardSection !== "shadow";
    if (!plan) {
      this.shadowPlanKey = undefined;
      if (this.dashboardSection === "shadow") this.shadowPlan.replaceChildren(
        element("p", this.t("lahems2_shadow_plan_unavailable", "LAHEMS2 shadow plan unavailable."), "detail"),
      );
      return;
    }
    const thermalNote = attributes?.thermal_note;
    const demandNote = attributes?.demand_note;
    const strategy = this.planStrategy || "trading";
    const key = JSON.stringify([this.formatKey, plan, thermalNote, demandNote, strategy]);
    if (key === this.shadowPlanKey) return;
    this.shadowPlanKey = key;
    this.shadowPlan.replaceChildren(
      element("h2", this.t("energy_strategy", "Energy strategy")),
    );
    if (demandNote) this.shadowPlan.append(element("p", demandNote, "detail"));
    if (thermalNote) this.shadowPlan.append(element("p", thermalNote, "detail"));
    if (plan.baseline_cost == null) {
      this.shadowPlan.append(element("p", plan.reason || plan.status, "detail"));
      return;
    }
    const current = plan.alternatives?.[strategy] || plan;
    if (plan.alternatives) {
      const choices = element("div", undefined, "strategy-list");
      const focused = this.shadowRoot.activeElement?.dataset.strategy;
      for (const [id, title, description] of [
        ["baseline", this.t("no_intervention", "No intervention"), this.t("baseline_description", "Keep the forecast load and accepted EV plan")],
        ["zero_grid", this.t("zero_grid_exchange", "Zero grid exchange"), this.t("minimize_import_plus_export", "Minimize import plus export")],
        ["trading", this.t("price_trading", "Price trading"), this.t("minimize_forecast_net_cost", "Minimize forecast net cost")],
      ]) {
        const preview = id === "trading" ? plan : plan.alternatives[id];
        const button = element("button", undefined, "strategy");
        button.type = "button";
        button.dataset.strategy = id;
        button.setAttribute("aria-pressed", String(id === strategy));
        const exchange = preview.totals ? this.quantity(preview.totals.import_kwh + preview.totals.export_kwh, this.t("kwh_exchanged", "kWh exchanged")) : preview.status;
        button.append(
          element("strong", title),
          element("span", this.money(preview.proposed_cost, plan.currency), "strategy-cost"),
          element("small", description),
          element("small", exchange),
        );
        button.addEventListener("click", () => {
          this.planStrategy = id;
          this.renderShadowPlan();
        });
        choices.append(button);
      }
      this.shadowPlan.append(choices);
      if (focused) choices.querySelector(`[data-strategy="${focused}"]`)?.focus({preventScroll: true});
    }
    if (current.status !== "Available") this.shadowPlan.append(element("p", current.reason, "detail"));
    const savings = current.proposed_cost == null ? null : plan.baseline_cost - current.proposed_cost;
    const totals = current.totals;
    this.shadowPlan.append(this.metrics([
      ...(totals ? [
        [this.t("grid_import_cost", "Grid import cost"), this.money(totals.import_cost, plan.currency)],
        [this.t("grid_export_revenue", "Grid export revenue"), this.money(totals.export_income, plan.currency)],
        [this.t("difference_vs_no_intervention", "Difference vs no intervention"), this.money(-savings, plan.currency)],
        ...(current.intervals.some(row => row.ev_power_w) ? [
          [this.t("ev_charging_cost", "EV charging cost"), this.money(totals.ev_charge_cost, plan.currency)],
          [this.t("ev_discharge_value", "EV discharge value"), this.money(totals.ev_discharge_value, plan.currency)],
        ] : []),
      ] : []),
      ...(current.pellet_cost ? [[this.t("proposed_pellet_cost", "Proposed pellet cost"), this.money(current.pellet_cost, plan.currency)]] : []),
    ]));
    if (totals && current.intervals.some(row => row.ev_power_w)) this.shadowPlan.append(element(
      "p", this.t("fixed_ev_description", "The accepted EV plan is fixed. EV amounts show its effect on the grid bill and are included in total cost."), "detail",
    ));
    const intervals = current.intervals;
    if (plan.heating_costs) this.renderHeatingCosts(plan.heating_costs, plan.currency);
    if (!intervals?.length) return;
    this.shadowPlan.append(element(
      "p",
      this.t("of_forecast_coverage_round_trip_efficiency", "Forecast coverage: {duration}\nRound-trip efficiency: {efficiency}", {duration: this.quantity(intervals.length / 4, "h"), efficiency: this.quantity(plan.round_trip_efficiency_percent, "%")}),
      "detail lines",
    ));
    const select = element("select");
    select.setAttribute("aria-label", this.t("inspect_a_planning_interval", "Inspect a planning interval"));
    const details = element("div");
    for (const interval of intervals) {
      const option = element("option", this.clock.format(Date.parse(interval.start)));
      option.value = interval.start;
      select.append(option);
    }
    if (intervals.some((interval) => interval.start === this.inspectedPlanStart)) select.value = this.inspectedPlanStart;
    const timeline = this.renderFlowTimeline(intervals, index => {
      select.selectedIndex = index;
      inspect();
    });
    const inspect = () => {
      const interval = intervals[select.selectedIndex];
      this.inspectedPlanStart = interval.start;
      timeline(select.selectedIndex);
      details.replaceChildren(this.metrics([
        [this.t("household_demand", "Household demand"), this.quantity(interval.household_demand_w == null ? null : interval.household_demand_w / 1000, "kW")],
        [this.t("solar_production", "Solar production"), this.quantity(interval.pv_power_w == null ? null : interval.pv_power_w / 1000, "kW")],
        [this.t("grid_exchange", "Grid exchange"), this.flow(interval.proposed_grid_w, this.t("importing", "Importing"), this.t("exporting", "Exporting"))],
        [this.t("fixed_ev_power", "Fixed EV power"), this.flow(interval.ev_power_w, this.t("charging", "Charging"), this.t("discharging", "Discharging"))],
        ...(interval.heat_pump_baseline_w == null ? [] : [
          [this.t("baseline_heat_pump", "Baseline heat pump"), this.quantity(interval.heat_pump_baseline_w / 1000, "kW")],
          [this.t("proposed_heat_pump", "Proposed heat pump"), this.quantity(interval.heat_pump_proposed_w / 1000, "kW")],
        ]),
        ...[[this.t("baseline", "Baseline"), "baseline"], [this.t("proposed", "Proposed"), "proposed"]].flatMap(([label, kind]) => {
          const temperature = interval[kind + "_indoor_end_c"];
          if (temperature == null) return [];
          const comfort = interval[kind + "_within_comfort"] ? this.t("within_comfort_band", "Within comfort band") : this.t("outside_comfort_band", "Outside comfort band");
          return [[this.t("room_temperature_at_end", "{label} room temperature at end", {label}), this.quantity(temperature, "°C") + "\n" + comfort]];
        }),
        ...(interval.pellet_remaining_kg == null ? [] : [
          [this.t("pellets_used", "Pellets used"), this.quantity(interval.pellet_used_kg, "kg")],
          [this.t("projected_pellet_stock", "Projected pellet stock"), this.quantity(interval.pellet_remaining_kg, "kg")],
        ]),
        ...interval.battery_power_w.map((power, index) => [
          this.t("home_battery_number", "Home battery {number}", {number: index + 1}),
          this.t("battery_at_end", "{flow}\n{charge} at end", {flow: this.flow(power, this.t("charge", "Charge"), this.t("discharge", "Discharge")), charge: this.quantity(interval.battery_end_soc_percent[index], "%")}),
        ]),
      ]));
    };
    select.addEventListener("change", inspect);
    inspect();
    this.shadowPlan.append(select, details);
    if (current.thermal) this.renderRoomForecast(current.thermal, intervals);
  }

  renderHeatingCosts(costs, currency) {
    this.shadowPlan.append(
      element("h3", this.t("heating_cost_estimates", "Heating cost estimates")),
      this.metrics([
        [this.t("heat_pump_electricity", "Heat pump electricity"), this.money(costs.heat_pump_cost, currency)],
        [this.t("pellet_fuel", "Pellet fuel"), this.money(costs.pellet_fuel_cost, currency)],
        [this.t("manual_wood_stove_fuel", "Manual wood stove fuel"), this.money(costs.wood_fuel_cost, currency)],
      ]),
      element("p", costs.useful_kwh == null
        ? this.t("heating_setup", "Configure the heat pump COP and fuel data to compare the same useful heat.")
        : this.t("fuel_estimates", "Fuel estimates for {heat} of equivalent useful heat. Wood burning is manual; room coverage is not modelled.", {heat: this.quantity(costs.useful_kwh, "kWh")}), "detail"),
    );
  }

  renderFlowTimeline(rows, choose) {
    const lanes = [
      [this.t("house", "House"), "var(--energy-house-color)", "var(--energy-house-color)", row => row.household_demand_w],
      [this.t("solar_pv", "Solar PV"), "var(--energy-solar-color)", "var(--energy-solar-color)", row => row.pv_power_w],
      [this.t("grid", "Grid"), "var(--energy-grid-import-color)", "var(--energy-grid-export-color)", row => row.proposed_grid_w],
      [this.t("ev", "EV"), "var(--energy-ev-color)", "var(--energy-ev-color)", row => row.ev_power_w],
      ...rows[0].battery_power_w.map((_, index) => [
        this.t("battery_number", "Battery {number}", {number: index + 1}), "var(--energy-battery-in-color)", "var(--energy-battery-out-color)", row => row.battery_power_w[index],
      ]),
    ];
    const timeline = element("div", undefined, "flow-timeline");
    const maximum = Math.max(1, ...lanes.flatMap(([, , , value]) => rows.map(row => Math.abs(value(row) || 0))));
    const markers = [];
    for (const [label, positive, negative, value] of lanes) {
      const lane = element("div", undefined, "flow-lane");
      const plot = element("div", undefined, "flow-plot");
      plot.setAttribute("aria-hidden", "true");
      for (const row of rows) {
        const column = element("div", undefined, "flow-column");
        const watts = value(row) || 0;
        if (watts) {
          const bar = element("div", undefined, "flow-bar");
          bar.style.height = `${Math.abs(watts) / maximum * 48}%`;
          bar.style[watts > 0 ? "bottom" : "top"] = "50%";
          bar.style.backgroundColor = watts > 0 ? positive : negative;
          column.append(bar);
        }
        plot.append(column);
      }
      const marker = element("i", undefined, "flow-marker");
      markers.push(marker);
      plot.append(marker);
      plot.addEventListener("click", event => {
        const bounds = plot.getBoundingClientRect();
        if (bounds.width) choose(Math.max(0, Math.min(rows.length - 1, Math.floor((event.clientX - bounds.left) / bounds.width * rows.length))));
      });
      lane.append(element("span", label), plot);
      timeline.append(lane);
    }
    const axis = element("div", undefined, "flow-lane");
    const ticks = element("div", undefined, "flow-ticks");
    for (const index of new Set([0, Math.floor(rows.length / 2), rows.length - 1])) {
      ticks.append(element("span", this.axisClock.format(Date.parse(rows[index].start))));
    }
    axis.append(ticks);
    timeline.append(axis);
    this.shadowPlan.append(
      element("h3", this.t("forecast_energy_flows", "Forecast energy flows")),
      element("p", this.t("shared_scale_above_zero_demand_generation", "Shared scale ±{scale}. Above zero: demand, generation, import or charging. Below zero: export or discharging.", {scale: this.quantity(maximum / 1000, "kW")}), "detail"),
      timeline,
    );
    return index => markers.forEach(marker => { marker.style.left = `${(index + 0.5) / rows.length * 100}%`; });
  }

  renderRoomForecast(thermal, intervals) {
    const rows = intervals.slice(0, thermal.quarters);
    const range = this.t("temperature_range", "{min} to {max}", {min: this.quantity(thermal.comfort_min_c, "°C"), max: this.quantity(thermal.comfort_max_c, "°C")});
    this.shadowPlan.append(
      element("h3", this.t("room_temperature_forecast", "Room temperature forecast")),
      element("p", thermal.reason, "detail"),
      this.metrics([
        [this.t("comfort_band", "Comfort band"), range],
        [this.t("outdoor_input", "Outdoor input"), thermal.outdoor_source],
        [this.t("mean_2_hour_validation_error", "Mean 2-hour validation error"), this.quantity(thermal.validation_mae_c, "°C")],
        [this.t("calibration", "Calibration"), this.quantity(thermal.sample_count, this.t("quarters", "quarters"))],
      ]),
    );
    if (rows.length < 2) return;
    const canvas = element("canvas", undefined, "room-forecast");
    canvas.width = 680;
    canvas.height = 155;
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", this.t("temperature_chart_description", "Room temperature by quarter. Inspect each interval for exact values."));
    this.shadowPlan.append(canvas);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const styles = getComputedStyle(this);
    const axis = styles.getPropertyValue("--secondary-text-color").trim() || "#465753";
    const accent = styles.getPropertyValue("--primary-color").trim() || "#00796b";
    const values = rows.flatMap(row => [row.baseline_indoor_end_c, row.proposed_indoor_end_c]).filter(Number.isFinite);
    const low = Math.min(thermal.comfort_min_c, ...values) - 0.25;
    const high = Math.max(thermal.comfort_max_c, ...values) + 0.25;
    const y = value => 10 + (high - value) / (high - low) * 112;
    const x = index => 46 + index / (rows.length - 1) * 596;
    ctx.globalAlpha = 0.16;
    ctx.fillStyle = accent;
    ctx.fillRect(x(0), y(thermal.comfort_max_c), x(rows.length - 1) - x(0), y(thermal.comfort_min_c) - y(thermal.comfort_max_c));
    ctx.globalAlpha = 1;
    ctx.fillStyle = axis;
    ctx.font = "14px sans-serif";
    for (const value of [thermal.comfort_max_c, thermal.comfort_min_c]) {
      ctx.fillText(this.number.format(value) + "°", 1, y(value) + 5);
    }
    for (const [field, label, color, dash, legendX] of [
      ["baseline_indoor_end_c", this.t("baseline", "Baseline"), axis, [6, 4], 46],
      ["proposed_indoor_end_c", this.t("proposed", "Proposed"), accent, [], 170],
    ]) {
      if (rows[0][field] == null) continue;
      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      ctx.setLineDash(dash);
      ctx.beginPath();
      rows.forEach((row, index) => {
        if (index === 0) ctx.moveTo(x(index), y(row[field]));
        else ctx.lineTo(x(index), y(row[field]));
      });
      ctx.moveTo(legendX, 142);
      ctx.lineTo(legendX + 24, 142);
      ctx.stroke();
      ctx.fillText(label, legendX + 30, 147);
    }
  }
}

if (!customElements.get("lahems2-overview-panel")) customElements.define("lahems2-overview-panel", Lahems2Overview);
