const PALETTE = ["#218c82", "#9d5bd0", "#ca692b", "#3974cc", "#c34679"];
const HOUR = 3600000;
const QUARTER = HOUR / 4;
const FLEET_CHOICES = [["trading", "Trading"], ["zero_grid", "NoM"], ["pause", "Pause"],
  ["max_buy", "Max charge"], ["max_sell", "Max discharge"]];
const ECO_MODE = "input_select.ecoflow_stream_mode";
const ECO_FORECAST = "input_text.ecoflow_stream_profit_forecast";
const ECO_AUTOMATION = "automation.ecoflow_stream_apply_selected_mode";
const ECO_SOC = "sensor.ecoflow_stream_system_s2_system_soc";
const ECO_POWER = "sensor.ecoflow_stream_system_s2_system_battery_power";
const ECO_STATUS = "sensor.ecoflow_stream_system_ecoflow_stream_status";
const PRICES = "sensor.consumption_prices";
const SELL_PRICES = "sensor.production_prices";
const ECO_DETAILS = [
  ["Mode after restart", "input_select.ecoflow_stream_mode_after_restart"],
  ["EcoFlow meter", "sensor.ecoflow_stream_system_s2_system_grid_power"],
  ["Grid-port target", "number.ecoflow_stream_system_s3_grid_port_target_power"],
  ["Minimum SoC", "number.ecoflow_stream_system_s3_soc_lower_limit"],
  ["Maximum SoC", "number.ecoflow_stream_system_s3_soc_upper_limit"],
];
const SVG = "http://www.w3.org/2000/svg";

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function shape(tag, attributes, text) {
  const node = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (text != null) node.textContent = text;
  return node;
}

function numeric(value) {
  return value == null || value === "" || !Number.isFinite(Number(value)) ? null : Number(value);
}

function soc(value) {
  const percent = numeric(value);
  return percent != null && percent >= 0 && percent <= 100 ? percent : null;
}

function currentPrice(state) {
  const quarter = Math.floor(Date.now() / QUARTER) * QUARTER;
  const attributes = state?.attributes;
  if (!(Date.parse(attributes?.end_of_fixed_prices_dt) >= quarter + QUARTER)) return null;
  return numeric(attributes.records?.find(row => Date.parse(row.time) === quarter)?.price);
}

function ecoForecast(states, now) {
  if (states[ECO_MODE]?.state !== "Maximise profit" || states[ECO_AUTOMATION]?.state !== "on") return [];
  const encoded = /^soc:(\d+):((?:[0-9a-z]{2}){2,78})$/.exec(states[ECO_FORECAST]?.state ?? "");
  if (!encoded) return [];
  const published = Number(encoded[1]) * 1000;
  if (now - published > 180000 || published > now + 60000) return [];
  const firstEnd = (Math.floor(published / QUARTER) + 1) * QUARTER;
  const levels = encoded[2].match(/../g).map(level => parseInt(level, 36) / 10);
  return levels.some(level => level > 100) ? [] :
    levels.map((level, index) => [index ? firstEnd + (index - 1) * QUARTER : published, level]);
}

function line(points, stepped) {
  return points.map(([x, y], i) => i && stepped ? `H${x}V${y}` : `${i ? "L" : "M"}${x},${y}`).join("");
}

function powerSummary(powers) {
  const known = powers.filter(value => value != null);
  const charge = known.reduce((sum, power) => sum + Math.max(0, power), 0);
  const discharge = known.reduce((sum, power) => sum + Math.max(0, -power), 0);
  return {charge, discharge, net: known.length ? charge - discharge : null, known: known.length, total: powers.length};
}

function systemMode(summary, powers, devices, grid, strategy, tolerance) {
  if (!summary.known || summary.known !== summary.total) return "Unknown";
  if (strategy === "zero_grid" && grid != null && Math.abs(grid) <= tolerance) return "NoM";
  if (summary.charge && summary.discharge) return "Mixed";
  const charging = summary.net > 0;
  if (summary.net === 0) return "Idle";
  const limits = devices.map(device => numeric(charging ? device.charge_limit_w : device.discharge_limit_w));
  const maximum = limits.every((limit, index) => limit != null && limit >= 0 &&
    Math.abs(Math.abs(powers[index]) - limit) <= 1);
  if (charging) return maximum ? "Max buy" : "Buy";
  return maximum ? "Max sell" : "Sell";
}

function outlookRows(devices, intervals, sources, strategy, tolerance) {
  const external = strategy === "external";
  const baseline = external ? new Map(intervals.map(row => [Date.parse(row.start), row])) : null;
  const plans = external ? devices.map(device => new Map(
    (sources[device.index]?.intervals ?? []).map(row => [Date.parse(row.start), row]),
  )) : [];
  const schedule = external ? [...new Set(plans.flatMap(plan => [...plan.keys()]))].map(start => ({
    start, end: start + QUARTER,
  })) : intervals;
  return schedule.map(slot => {
    const start = typeof slot.start === "number" ? slot.start : Date.parse(slot.start);
    const end = typeof slot.end === "number" ? slot.end : Date.parse(slot.end);
    const powers = devices.map((device, index) => numeric(
      external ? plans[index].get(start)?.power_w : slot.battery_power_w?.[device.index],
    ));
    const summary = powerSummary(powers);
    const base = baseline?.get(start);
    const basePower = base && Date.parse(base.end) === end ? numeric(base.baseline_grid_w) : null;
    const grid = external && basePower != null && summary.known && summary.known === summary.total
      ? basePower + summary.net : numeric(slot.proposed_grid_w);
    return {start, end, powers, grid, mode: systemMode(summary, powers, devices, grid, strategy, tolerance)};
  }).filter(row => Number.isFinite(row.start) && row.end > row.start).sort((a, b) => a.start - b.start);
}

function pricePoints(state, intervals, field, start, end) {
  const prices = new Map();
  const tariff = state?.attributes;
  const fixedEnd = Date.parse(tariff?.end_of_fixed_prices_dt);
  for (const record of tariff?.records ?? []) {
    const time = Date.parse(record.time);
    const value = numeric(record.price);
    if (value != null && time % QUARTER === 0 && time + QUARTER <= fixedEnd) prices.set(time, value);
  }
  for (const slot of intervals) {
    const value = numeric(slot[field]);
    if (value != null) prices.set(Date.parse(slot.start), value * 100);
  }
  const points = [];
  for (const [time, value] of [...prices].sort(([a], [b]) => a - b)) {
    if (time >= end || time + QUARTER <= start) continue;
    if (points.length && points.at(-1)[0] < time) points.push([time, null]);
    points.push([Math.max(time, start), value], [Math.min(time + QUARTER, end), value]);
  }
  return points;
}

function modeClass(mode) { return `mode-${mode.toLowerCase().replace(" ", "-")}`; }

class Lahems2BatteryPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"});
    this.scope = "all";
    this.strategy = "trading";
    this.nomTolerance = 50;
    this.history = new Map();
    this.modeRequests = new Map();
    const styles = element("style", `
      :host {
        display: block; height: 100%; overflow: auto;
        color: var(--primary-text-color, #17252d); background: var(--primary-background-color, #f3f6f7);
        --surface: var(--card-background-color, white);
        --line: var(--divider-color, #dde5e8);
        --muted: var(--secondary-text-color, #53676f);
        --accent: var(--primary-color, #087e83);
        --forecast: color-mix(in srgb, var(--accent) 6%, var(--surface));
      }
      * { box-sizing: border-box; }
      [hidden] { display: none !important; }
      :host([embedded]) { height: auto; overflow: visible; background: transparent; }
      :host([embedded]) main { max-width: none; padding: 0; }
      header {
        min-height: 56px; display: flex; align-items: center; gap: 12px; padding: 0 16px;
        background: var(--app-header-background-color, var(--surface));
        color: var(--app-header-text-color, inherit); border-bottom: 1px solid var(--line);
      }
      header strong { font-size: 19px; } header a { margin-inline-start: auto; color: inherit; }
      main { max-width: 1340px; padding: clamp(14px, 3vw, 36px); margin: auto; }
      h1, h2, p { margin: 0; }
      h2 { font-size: 20px; letter-spacing: -.025em; }
      .muted, small { color: var(--muted); line-height: 1.5; }
      .tabs, .group, .chart-header { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
      .tabs { margin-bottom: 12px; }
      button {
        font: inherit; color: inherit; background: var(--surface); border: 1px solid var(--line);
        border-radius: 999px; padding: 8px 13px; cursor: pointer;
      }
      button[aria-pressed=true] {
        background: color-mix(in srgb, var(--accent) 12%, var(--surface));
        border-color: var(--accent); font-weight: 650;
      }
      button:focus-visible, a:focus-visible, input:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
      button:disabled { opacity: .5; cursor: default; }
      .metrics { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,210px),1fr)); gap: 12px; }
      section, .metric {
        min-width: 0; background: var(--surface); border: 1px solid var(--line);
        border-radius: 16px; padding: clamp(12px, 2vw, 22px);
      }
      .metric { --track: color-mix(in srgb, var(--ink) 13%, var(--surface)); }
      .battery-name { font-weight: 650; display: flex; align-items: center; gap: 8px; overflow-wrap: anywhere; }
      .battery-name::before { content: ""; flex: 0 0 9px; height: 9px; border-radius: 50%; background: var(--ink); }
      .charge { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; margin: 8px 0; }
      .charge b { font-size: clamp(22px, 3vw, 34px); letter-spacing: -.05em; font-variant-numeric: tabular-nums; }
      .charge span { font-size: 13px; text-align: right; line-height: 1.4; }
      .gauge { position: relative; height: 7px; background: var(--track); border-radius: 999px; }
      .gauge span { display: block; height: 100%; background: var(--ink); border-radius: inherit; }
      .gauge i { position: absolute; top: -2px; height: 11px; border-inline-start: 2px solid var(--primary-text-color); }
      .reserve { display: block; margin-top: 5px; font-size: 11px; }
      .manual-control { border-top: 1px solid var(--line); margin-top: 12px; padding-top: 10px; }
      .manual-control .group { margin-top: 6px; }
      .manual-control button { font-size: 12px; }
      .chart-card { margin: 14px 0; }
      .chart-header { justify-content: space-between; align-items: flex-start; margin-bottom: 10px; }
      .chart-header p { margin-top: 3px; }
      .plan-picker { display: flex; flex-direction: column; gap: 5px; }
      .chart { display: block; width: 100%; height: auto; }
      .chart text { fill: var(--muted); font: 12px system-ui; }
      .chart .period { font-weight: 600; fill: currentColor; }
      .guide { stroke: var(--line); } .forecast { fill: var(--forecast); }
      .now, .cursor { stroke: var(--muted); stroke-dasharray: 4 4; }
      .cursor { stroke: var(--accent); }
      .power-chart { margin-bottom: 8px; }
      .power-chart .partial { opacity: .5; stroke-dasharray: 2 2; }
      .mode-idle { --ink: var(--muted); }
      .mode-nom { --ink: var(--accent); }
      .mode-buy { --ink: #3974cc; }
      .mode-max-buy { --ink: #153f85; }
      .mode-sell { --ink: #ca692b; }
      .mode-max-sell { --ink: #973a13; }
      .mode-mixed { --ink: #9d5bd0; }
      .mode-unknown { --ink: var(--line); }
      .power-chart .mode-band { fill: var(--ink); }
      .legend, .reading-values { display: flex; gap: 8px 16px; flex-wrap: wrap; }
      .legend { margin: 4px 0 10px; color: var(--muted); font-size: 12px; }
      .legend span::before, .reading-values span::before {
        content: ""; display: inline-block; width: 14px; border-top: 3px solid var(--ink);
        margin-inline-end: 6px; vertical-align: middle;
      }
      .legend .dashed::before, .reading-values .dashed::before { border-top-style: dashed; }
      .timeline { display: grid; grid-template-columns: auto minmax(100px, 1fr) auto; gap: 10px; align-items: center; }
      .timeline label, .timeline output { font-size: 12px; color: var(--muted); }
      .timeline input { width: 100%; margin: 0; accent-color: var(--accent); }
      .reading-values { min-height: 34px; padding: 8px 0; font-size: 12px; font-variant-numeric: tabular-nums; }
      .plan-note { border-top: 1px solid var(--line); padding-top: 10px; font-size: 12px; }
      .details-grid { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,390px),1fr)); gap: 12px; }
      .details-grid section { align-self: start; }
      .details-grid h2 { margin-bottom: 10px; }
      .controls .group { margin-bottom: 8px; }
      .control-notes { margin-top: 8px; font-size: 12px; }
      .settings-list { margin-top: 12px; border-top: 1px solid var(--line); padding-top: 10px; }
      summary { cursor: pointer; font-weight: 550; }
      .settings-list .group { margin-top: 10px; }
      .phase-cards { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 8px; margin: 12px 0; }
      .phase { background: var(--primary-background-color, #f3f6f7); border-radius: 9px; padding: 9px; }
      .phase b, .phase span { display: block; font-size: 12px; overflow-wrap: anywhere; }
      .phase p { font-size: 14px; font-weight: 650; margin: 3px 0; }
      .coordination-page { display: grid; gap: 14px; }
      .coordination-page h2 { margin-bottom: 5px; }
      .coordination-status { margin-top: 14px; font-weight: 650; }
      .coordination-table { overflow: auto; margin: 10px 0; }
      table { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
      th, td { padding: 8px; border-bottom: 1px solid var(--line); text-align: left; }
      th { color: var(--muted); font-weight: 550; }
      .review-card { padding: 12px 0; border-top: 1px solid var(--line); }
      .review-card:first-of-type { margin-top: 12px; }
      .review-card p { margin-top: 4px; }
      .coordination-page .group { margin-top: 10px; }
      @media (max-width: 600px) {
        .chart-header { gap: 10px; }
        .chart-header button, .tabs button { font-size: 12px; }
        .metrics { grid-template-columns: repeat(auto-fit,minmax(min(100%,145px),1fr)); }
        .charge { flex-direction: column; align-items: flex-start; gap: 0; }
        .charge span { text-align: left; }
      }
    `);
    this.menu = element("ha-menu-button");
    const header = element("header");
    const overview = element("a", "LAHEMS2 overview");
    overview.href = "/lahems2-overview";
    header.append(this.menu, element("strong", "Home batteries"), overview);
    const main = element("main");
    const navigation = element("div", null, "tabs");
    navigation.setAttribute("role", "group");
    navigation.setAttribute("aria-label", "Home batteries view");
    this.overviewPage = element("div");
    this.coordinationPage = element("div", null, "coordination-page");
    this.coordinationPage.hidden = true;
    this.coordinationStrategy = "trading";
    const show = coordination => {
      this.overviewPage.hidden = coordination;
      this.coordinationPage.hidden = !coordination;
      overviewTab.setAttribute("aria-pressed", String(!coordination));
      coordinationTab.setAttribute("aria-pressed", String(coordination));
      if (this._hass) this.render();
    };
    const overviewTab = this.button("Overview", true, () => show(false));
    const coordinationTab = this.button("Coordination", false, () => show(true));
    navigation.append(overviewTab, coordinationTab);
    this.tabs = element("div", null, "group");
    this.tabs.setAttribute("aria-label", "Batteries");
    this.tabs.setAttribute("role", "group");
    this.tabs.className = "tabs";
    this.metrics = element("div", null, "metrics");
    this.phaseMeters = element("section");
    this.controls = element("section", null, "controls");
    this.chart = element("section", null, "chart-card");
    this.chartHeader = element("div");
    this.chartPlot = element("div");
    this.timeline = element("div", null, "timeline");
    const timeLabel = element("label", "Inspect time");
    timeLabel.htmlFor = "battery-time";
    this.timeInput = element("input");
    Object.assign(this.timeInput, {type: "range", id: timeLabel.htmlFor, min: 0, max: 96, step: 1, value: 20});
    this.timeInput.addEventListener("input", () => this.updateInspection());
    this.timeOutput = element("output");
    this.timeOutput.setAttribute("for", timeLabel.htmlFor);
    this.timeline.append(timeLabel, this.timeInput, this.timeOutput);
    this.readingValues = element("div", null, "reading-values");
    this.planNote = element("p", null, "muted plan-note");
    this.chart.append(this.chartHeader, this.chartPlot, this.timeline, this.readingValues, this.planNote);
    this.details = element("div", null, "details-grid");
    this.details.append(this.controls, this.phaseMeters);
    this.overviewPage.append(this.tabs, this.metrics, this.chart, this.details);
    main.append(navigation, this.overviewPage, this.coordinationPage);
    this.header = header;
    this.navigation = navigation;
    this.empty = element("section", null, "muted");
    this.empty.hidden = true;
    main.append(this.empty);
    this.shadowRoot.append(styles, header, main);
  }

  connectedCallback() {
    this.resize = new ResizeObserver(([entry]) => {
      const width = Math.round(entry.contentRect.width);
      if (width > 0 && width !== this.chartWidth) {
        this.chartWidth = width;
        if (this._hass) this.render();
      }
    });
    this.resize.observe(this.chart);
  }

  disconnectedCallback() {
    this.resize?.disconnect();
  }

  set narrow(value) { this.menu.narrow = value; }

  setConfig(config) {
    const section = config.section ?? "outlook";
    if (!["outlook", "coordination", "grid", "ecoflow"].includes(section)) {
      throw new Error("Choose outlook, coordination, grid or ecoflow.");
    }
    this.dashboardSection = section;
    this.configuredBalance = config.entity;
    const tolerance = numeric(config.nom_tolerance_w);
    this.nomTolerance = tolerance != null && tolerance >= 0 ? tolerance : 50;
    this.scope = "all";
    this.watched = undefined;
    this.setAttribute("embedded", "");
    this.header.hidden = true;
    this.navigation.hidden = true;
    this.overviewPage.hidden = section === "coordination";
    this.coordinationPage.hidden = section !== "coordination";
    this.chart.hidden = section === "grid";
    this.metrics.hidden = section === "grid";
    this.details.hidden = section === "outlook";
    if (this._hass) this.hass = this._hass;
  }

  static getStubConfig() { return {section: "outlook"}; }

  set hass(hass) {
    this._hass = hass;
    this.menu.hass = hass;
    const balance = this.configuredBalance ? hass.states[this.configuredBalance] :
      hass.states[this.balanceId] ??
      Object.values(hass.states).find(entity => entity.attributes.lahems2_view === "energy_balance");
    this.balanceId = balance?.entity_id;
    const watched = [balance, hass.user?.is_admin, ...[ECO_MODE, ECO_AUTOMATION, ECO_FORECAST, ECO_SOC, ECO_POWER, ECO_STATUS, PRICES,
      SELL_PRICES, ...ECO_DETAILS.map(([, id]) => id)]
      .map(id => hass.states[id])];
    if (watched.some((state, index) => state !== this.watched?.[index]) || !this.watched) {
      this.watched = watched;
      this.render();
    }
    const ids = [...new Set([
      ...(balance?.attributes.batteries ?? []).map(battery => battery.soc_entity_id),
      hass.states[ECO_MODE] && hass.states[ECO_SOC] ? ECO_SOC : null,
    ].filter(Boolean))];
    if ((this.chart.hidden || this.overviewPage.hidden) && this.dashboardSection) return;
    if (ids.length && this.isConnected && !this.loading &&
      (ids.join() !== this.historyIds || Date.now() - this.historyAt > 180000)) this.loadHistory(ids);
  }

  async loadHistory(ids) {
    this.loading = true;
    this.historyIds = ids.join();
    this.historyAt = Date.now();
    const start = new Date(this.historyAt - 5 * HOUR).toISOString();
    try {
      const result = await this._hass.callApi("GET",
        `history/period/${start}?filter_entity_id=${encodeURIComponent(ids.join(","))}&minimal_response&no_attributes`);
      this.history = new Map(result.filter(group => group[0]?.entity_id).map(group => [
        group[0].entity_id,
        group.map(row => [Date.parse(row.last_changed ?? row.last_updated), soc(row.state)])
          .filter(([time]) => Number.isFinite(time)),
      ]));
      this.historyError = false;
    } catch {
      this.historyError = true;
    } finally {
      this.loading = false;
      if (this.isConnected) this.render();
    }
  }

  button(label, selected, action) {
    const button = element("button", label);
    button.type = "button";
    button.setAttribute("aria-pressed", String(selected));
    button.onclick = action;
    return button;
  }

  render() {
    const hass = this._hass;
    const states = hass.states;
    const data = states[this.balanceId]?.attributes ?? {};
    this.fleetActive = Date.parse(data.fleet_active_until) > Date.now();
    const devices = (data.batteries ?? []).map((battery, index) => {
      const id = battery.soc_entity_id;
      const device = hass.devices?.[hass.entities?.[id]?.device_id];
      const eco = [id, battery.power_entity_id, battery.controller, battery.name, device?.manufacturer]
        .some(value => /ecoflow/i.test(value ?? ""));
      const control = data.battery_controls?.[index];
      return {...battery, index, eco, control, name: battery.name ?? device?.name_by_user ?? device?.name ??
        (eco ? "EcoFlow" : battery.controller || `Battery ${index + 1}`), color: PALETTE[index % PALETTE.length]};
    });
    if (states[ECO_MODE] && states[ECO_SOC] && !devices.some(device => device.eco)) {
      devices.push({
        index: "ecoflow", eco: true, name: "EcoFlow", color: PALETTE[devices.length % PALETTE.length],
        soc_entity_id: ECO_SOC, soc_percent: soc(states[ECO_SOC].state),
        own_power: numeric(states[ECO_POWER]?.state), own_status: states[ECO_STATUS]?.state,
      });
    }
    const fleet = devices.slice();
    if (this.dashboardSection === "ecoflow") {
      const ecoDevices = devices.filter(device => device.eco);
      this.empty.hidden = ecoDevices.length > 0;
      this.overviewPage.hidden = !this.empty.hidden;
      if (!this.empty.hidden) {
        this.empty.textContent = "No EcoFlow battery found. Add it under Configure LAHEMS2 → Home batteries.";
        return;
      }
      devices.splice(0, devices.length, ...ecoDevices);
    } else {
      this.empty.hidden = true;
    }
    if (this.scope !== "all" && !devices.some(device => device.index === this.scope)) this.scope = "all";
    const visible = devices.filter(device => this.scope === "all" || device.index === this.scope);
    this.tabs.hidden = devices.length < 2 || this.dashboardSection === "grid";
    this.tabs.replaceChildren(...[["all", "All batteries"], ...devices.map(device => [device.index, device.name])]
      .map(([id, label]) => this.button(label, id === this.scope, () => {
        this.scope = id;
        this.render();
        this.tabs.querySelector("[aria-pressed=true]")?.focus();
      })));
    const locale = hass.locale?.language ?? hass.language;
    const format = new Intl.NumberFormat(locale, {maximumFractionDigits: 1});
    const clock = new Intl.DateTimeFormat(locale, {hour: "2-digit", minute: "2-digit", timeZone: hass.config.time_zone});
    if (!this.coordinationPage.hidden) {
      this.renderCoordination(data, devices, locale, format);
      return;
    }
    this.metrics.replaceChildren(...visible.map(device => {
      const card = element("div", null, "metric");
      card.style.setProperty("--ink", device.color);
      const power = numeric(device.power_w);
      const level = soc(device.soc_percent);
      const reserve = soc(device.reserve_percent);
      const flow = device.own_power != null
        ? [device.own_status, `${format.format(device.own_power)} W`].filter(Boolean).join(" · ")
        : power == null ? "Power unavailable"
        : `${power > 30 ? "↓ Charging" : power < -30 ? "↑ Discharging" : "Idle"} · ${format.format(Math.abs(power))} W`;
      const charge = element("div", null, "charge");
      charge.append(element("b", level == null ? "—" : `${format.format(level)}%`), element("span", flow));
      card.append(element("span", device.name, "battery-name"), charge);
      if (level != null) {
        const gauge = element("div", null, "gauge");
        gauge.setAttribute("aria-hidden", "true");
        const fill = element("span");
        fill.style.width = `${level}%`;
        gauge.append(fill);
        if (reserve != null) {
          const mark = element("i");
          mark.style.left = `${reserve}%`;
          gauge.append(mark);
        }
        card.append(gauge);
      }
      if (reserve != null || level == null) {
        card.append(element("small", level == null ? "Charge level unavailable" : `Reserve ${format.format(reserve)}%`, "reserve"));
      }
      if (device.control?.configured && this.dashboardSection !== "grid") {
        card.append(this.renderManualControls(device));
      }
      return card;
    }));
    if (!this.dashboardSection || this.dashboardSection === "ecoflow") {
      this.renderControls(states, this.scope === "all" || visible.some(device => device.eco),
        !fleet.some(device => device.eco && device.control?.configured), format);
    } else {
      this.controls.hidden = true;
    }
    if (!this.dashboardSection || this.dashboardSection === "grid") {
      this.renderGrid(data, hass, locale, format);
    } else {
      this.phaseMeters.hidden = true;
    }
    if (!this.chart.hidden) this.renderChart(visible, fleet, data, states, Date.now(), clock, format);
  }

  renderManualControls(device) {
    const control = device.control;
    const wrapper = element("div", null, "manual-control");
    const reported = control.reported_option ? `Controller option: ${control.reported_option}` : null;
    wrapper.append(element("p", [reported, control.reason].filter(Boolean).join(" · ") || "Manual control", "muted"));
    const group = element("div", null, "group");
    group.setAttribute("role", "group");
    group.setAttribute("aria-label", `Manual modes for ${device.name}`);
    const request = this.modeRequests.get(control.id);
    for (const [mode, spec] of Object.entries(control.modes)) {
      const button = this.button(spec.label, control.current === mode, () => this.requestMode(control.id, mode));
      button.dataset.mode = mode;
      button.disabled = this.fleetActive || !this._hass.user?.is_admin || Boolean(spec.reason) || Boolean(request?.pending);
      button.title = spec.reason || (!this._hass.user?.is_admin ? "Administrator access required" : spec.option);
      group.append(button);
    }
    if (group.childElementCount) wrapper.append(group);
    if (request) {
      const result = element("p", request.message, "muted control-notes");
      result.setAttribute("role", "status");
      wrapper.append(result);
    }
    return wrapper;
  }

  async requestMode(battery, mode) {
    if (this.modeRequests.get(battery)?.pending) return;
    this.modeRequests.set(battery, {pending: true, message: "Sending mode request…"});
    this.render();
    try {
      const result = await this._hass.callWS({type: "lahems2/battery_mode", battery, mode});
      const message = result.helper ? "Mode requested through the Home Assistant helper." :
        result.reported ? `Controller reports ${result.option}.` : "Mode requested. Waiting for the controller to report it.";
      this.modeRequests.set(battery, {message});
    } catch (error) {
      this.modeRequests.set(battery, {message: error.message || "Mode request failed."});
    }
    if (this.isConnected) this.render();
  }

  renderGrid(data, hass, locale, format) {
    const phases = data.phase_measurements ?? {};
    const meter = data.grid_meter_status;
    this.phaseMeters.hidden = !Object.keys(phases).length && !meter && data.grid_w == null;
    if (!this.phaseMeters.hidden) {
      const live = element("div", null, "phase-cards");
      const measurementLabels = {power: "Net power", import: "Import power", export: "Export power", current: "Current"};
      for (const phase of ["l1", "l2", "l3"]) {
        const values = phases[phase];
        const card = element("div", null, "phase");
        const power = values?.net_power_w;
        const direction = power === 0 ? "Balanced" : power < 0 ? "Export" : "Import";
        const current = values?.current_a;
        const diagnostics = data.phase_diagnostics?.[phase] ?? [];
        const summary = [power == null ? null : direction, current == null ? null : `${format.format(current)} A`]
          .filter(Boolean).join(" · ");
        card.append(element("b", phase.toUpperCase()),
          element("p", power == null ? "—" : `${format.format(Math.abs(power))} W`));
        if (summary || !diagnostics.length) {
          card.append(element("span", summary || "Unavailable", "muted"));
        }
        for (const detail of diagnostics) {
          const age = detail.age_seconds == null ? (detail.entity_id ? "No report time" : null) :
            detail.age_seconds < 60 ? `${format.format(detail.age_seconds)} s ago` :
              `${format.format(Math.floor(detail.age_seconds / 60))} min ago`;
          const row = element("div", [
            measurementLabels[detail.kind], detail.status, age,
          ].filter(Boolean).join(" · "), "muted");
          if (detail.entity_id) row.title = detail.entity_id;
          card.append(row);
        }
        live.append(card);
      }
      this.phaseMeters.replaceChildren(element("h2", "Live grid"), live);
      const total = data.grid_w == null ? "" :
        `${format.format(Math.abs(data.grid_w))} W ${data.grid_w === 0 ? "" : data.grid_w < 0 ? "export" : "import"}`.trim();
      if (!meter && total) this.phaseMeters.insertBefore(element("p", total, "muted"), live);
      if (meter) {
        const source = {primary: "Primary P1", backup: "Backup P1"}[meter.source] ?? "Meter unavailable";
        const meterClock = new Intl.DateTimeFormat(locale, {
          hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: hass.config.time_zone,
        });
        const reported = meter.last_reported ? `Reported at ${meterClock.format(new Date(meter.last_reported))}` : "";
        const meterName = hass.states[meter.entity_id]?.attributes?.friendly_name ?? meter.entity_id;
        this.phaseMeters.insertBefore(element("p", [source, total].filter(Boolean).join(" · "), "muted"), live);
        const notes = [
          meterName, meter.quality === "total_only" ? "Incomplete phase data" : "",
          meter.primary_recovering ? "Waiting for stable primary reports" : "", reported,
        ];
        if (notes.some(Boolean)) this.phaseMeters.append(element("p", notes.filter(Boolean).join(" · "), "muted control-notes"));
      }
    }
  }

  renderControls(states, show, allowLegacyModes, format) {
    const state = states[ECO_MODE];
    this.controls.hidden = !show || !state?.attributes.options?.length;
    if (this.controls.hidden) return;
    const row = element("div", null, "group");
    const status = element("p", states[ECO_AUTOMATION]?.state === "on" ? "" : "EcoFlow mode automation is off.", "muted");
    status.setAttribute("role", "status");
    for (const option of allowLegacyModes ? state.attributes.options : []) {
      const button = this.button(option, option === state.state, async () => {
        try {
          await this._hass.callService("input_select", "select_option", {entity_id: ECO_MODE, option});
        } catch { status.textContent = "Could not change the EcoFlow mode."; }
      });
      button.disabled = this.fleetActive || states[ECO_AUTOMATION]?.state !== "on";
      row.append(button);
    }
    const fields = element("div", null, "group");
    for (const [label, entityId] of ECO_DETAILS) {
      const current = states[entityId];
      if (!current) continue;
      const value = numeric(current.state);
      const display = value == null ? current.state :
        `${format.format(value)} ${current.attributes.unit_of_measurement ?? ""}`.trim();
      const field = element("button", `${label} · ${display}`);
      field.type = "button";
      field.onclick = () => this.dispatchEvent(new CustomEvent("hass-more-info",
        {detail: {entityId}, bubbles: true, composed: true}));
      fields.append(field);
    }
    const prices = [[PRICES, "Buy"], [SELL_PRICES, "Sell"]].flatMap(([id, name]) => {
      const value = currentPrice(states[id]);
      return value == null ? [] : [`${name} ${format.format(value)} ct/kWh`];
    });
    this.controls.replaceChildren(element("h2", allowLegacyModes ? "EcoFlow controls" : "EcoFlow"));
    if (allowLegacyModes) this.controls.append(row, status);
    if (prices.length) this.controls.append(element("p", prices.join(" · "), "muted control-notes"));
    if (fields.childElementCount) {
      const settings = element("details", null, "settings-list");
      settings.open = this.controlsSettingsOpen;
      settings.addEventListener("toggle", () => {this.controlsSettingsOpen = settings.open;});
      settings.append(element("summary", "EcoFlow settings"), fields);
      this.controls.append(settings);
    }
  }

  renderCoordination(data, devices, locale, format) {
    const dateTime = new Intl.DateTimeFormat(locale, {
      weekday: "short", hour: "2-digit", minute: "2-digit", timeZone: this._hass.config.time_zone,
    });
    const at = value => value ? dateTime.format(new Date(value)) : "—";
    const watts = value => value == null ? "—" : `${format.format(value)} W`;
    const percent = value => `${format.format(value)}%`;
    const table = (labels, rows) => {
      const wrapper = element("div", null, "coordination-table");
      const grid = element("table");
      const header = grid.createTHead().insertRow();
      for (const label of labels) {
        const cell = element("th", label);
        cell.scope = "col";
        header.append(cell);
      }
      const body = grid.createTBody();
      for (const row of rows) body.insertRow().append(...row.map(value => element("td", value)));
      wrapper.append(grid);
      return wrapper;
    };
    const dispatch = element("section");
    dispatch.append(element("h2", "Joint battery plan"),
      element("p", "Next full quarter · Positive power charges the battery.", "muted"));
    const choices = element("div", null, "group");
    for (const [id, label] of FLEET_CHOICES) {
      choices.append(this.button(label, this.coordinationStrategy === id, () => {
        this.coordinationStrategy = id;
        this.render();
        this.coordinationPage.querySelector("[aria-pressed=true]")?.focus();
      }));
    }
    dispatch.append(choices);
    if (this._hass.user?.is_admin) {
      const test = element("a", "Open Fleet test");
      test.href = "/lahems2-fleet-test";
      choices.append(test);
    }
    const plan = data.battery_coordination?.[this.coordinationStrategy];
    dispatch.append(element("p", plan?.status ?? "Waiting for plan", "coordination-status"),
      element("p", plan?.reason ?? "Configure batteries and forecasts in LAHEMS2.", "muted"));
    if (plan?.batteries?.length) {
      dispatch.append(element("p", `${at(plan.start)} → ${at(plan.end)} · Planned EV power ${watts(plan.ev_w)}`, "muted"),
        table(["Battery", "Measured", "Proposed"], plan.batteries.map(row =>
          [row.name, watts(row.measured_w), watts(row.target_w)])),
        table(["Grid", "L1", "L2", "L3"], [[watts(plan.grid_w), ...["l1", "l2", "l3"].map(phase => watts(plan.phase_w[phase]))]]));
    }
    const offer = data.fleet_offers?.[this.coordinationStrategy];
    if (offer?.reason) dispatch.append(element("p", offer.reason, "muted"));
    if (offer?.request_id && this._hass.user?.is_admin) {
      const approve = element("button", "Submit this quarter to fleet controller");
      approve.type = "button";
      approve.disabled = Boolean(this.fleetRequest?.pending);
      approve.onclick = () => this.submitFleetQuarter(this.coordinationStrategy, offer.request_id);
      dispatch.append(approve);
    }
    if (this.fleetRequest) {
      const status = element("p", this.fleetRequest.message, "muted");
      status.setAttribute("role", "status");
      dispatch.append(status);
    }
    const review = element("section");
    review.append(element("h2", "Forecast accuracy"),
      element("p", "Trading forecast versus Home Assistant Recorder over the last seven days. Learning uses quarters when measured power followed the plan.", "muted"));
    const next = data.shadow_plan?.status === "Available" ? data.shadow_plan.intervals?.[0] : null;
    const results = data.battery_review ?? [];
    if (!results.some(result => result.samples)) {
      review.append(element("p", "Waiting for completed forecasts and matching Recorder measurements.", "coordination-status"));
    }
    for (const device of devices) {
      const result = results.find(item => item.soc_entity_id === device.soc_entity_id);
      if (!result?.samples) continue;
      const card = element("article", null, "review-card");
      card.append(element("strong", device.name),
        element("p", `${result.samples} quarters · Mean absolute error ${format.format(result.mae_pp)} percentage points`));
      const target = next?.battery_power_w?.[device.index];
      const raw = soc(next?.battery_end_soc_percent?.[device.index]);
      const learned = target ? result.learning[target > 0 ? "charge" : "discharge"] : null;
      if (raw != null && learned?.correction_pp != null) {
        const adjusted = Math.max(0, Math.min(100, raw + learned.correction_pp));
        card.append(element("p", `Next quarter · Model ${percent(raw)} · Calibrated estimate ${percent(adjusted)}`));
      }
      const samples = result.learning.charge.samples + result.learning.discharge.samples;
      card.append(element("p", `${samples} comparable quarters · At least 8 per direction are needed to calibrate.`, "muted"),
        table(["Quarter ended", "Forecast", "Measured", "Error (pp)"], result.recent.map(row => [
          at(row.end), percent(row.forecast_soc), percent(row.actual_soc),
          `${row.error_pp > 0 ? "+" : ""}${format.format(row.error_pp)}`,
        ])));
      review.append(card);
    }
    this.coordinationPage.replaceChildren(dispatch, review);
  }

  async submitFleetQuarter(mode, requestId) {
    if (this.fleetRequest?.pending) return;
    this.fleetRequest = {pending: true, message: "Submitting the reviewed quarter…"};
    this.render();
    try {
      await this._hass.callWS({type: "lahems2/fleet_dispatch", mode, request_id: requestId});
      this.fleetRequest = {message: "Fleet controller accepted the request. Check measured power after the quarter starts."};
    } catch (error) {
      this.fleetRequest = {message: error.message || "Fleet controller response is unconfirmed."};
    }
    if (this.isConnected) this.render();
  }

  renderChart(devices, fleet, data, states, now, clock, format) {
    const plan = data.shadow_plan ?? {};
    const scenario = this.strategy === "trading" ? plan : plan.alternatives?.[this.strategy];
    const intervals = scenario?.intervals ?? [];
    const external = this.strategy === "external";
    const schedules = data.battery_schedules ?? [];
    const forecasts = outlookRows(fleet, external ? plan.alternatives?.baseline?.intervals ?? [] : intervals,
      schedules, this.strategy, this.nomTolerance);
    const selected = devices.map(device => fleet.findIndex(item => item.index === device.index));
    const start = now - 5 * HOUR;
    const end = now + 19 * HOUR;
    const series = [];
    for (const device of devices) {
      const history = (this.history.get(device.soc_entity_id) ?? []).slice();
      if (device.soc_percent != null) history.push([now, device.soc_percent]);
      else history.push([now, null]);
      series.push({name: `${device.name} measured`, color: device.color, values: history, fill: true, step: true});
      const expected = external ? (schedules[device.index]?.intervals ?? []).flatMap(slot => [
        [Math.max(now, Date.parse(slot.start)), soc(slot.start_soc_percent)],
        [Date.parse(slot.end), soc(slot.end_soc_percent)],
      ]) : intervals.map(slot => [Date.parse(slot.end), soc(slot.battery_end_soc_percent?.[device.index])]);
      series.push({name: `${device.name} expected · ${external ? "Device schedule" : "LAHEMS2"}`,
        color: device.color, dashed: true, values: expected});
      if (device.eco) series.push({name: "EcoFlow controller forecast", color: "#3980c7", dashed: true, values: ecoForecast(states, now)});
    }
    const prices = [
      ["Buy price", PRICES, "import_price", "#bf8312"],
      ["Sell price", SELL_PRICES, "export_price", "#9d5bd0"],
    ].map(([name, entity, field, color]) => ({
      name, color, price: true, step: true,
      values: pricePoints(states[entity], external ? plan.intervals ?? [] : intervals, field, start, end),
    }));
    series.push(...prices);
    const priceNumbers = prices.flatMap(row => row.values.map(([, value]) => value)).filter(value => value != null);
    const low = Math.min(0, ...priceNumbers);
    const high = Math.max(low + 1, 5, ...priceNumbers);
    const width = this.chartWidth ?? 980;
    const compact = width < 560;
    const left = compact ? 35 : 48;
    const right = width - (priceNumbers.length ? compact ? 40 : 52 : 14);
    const top = 43;
    const bottom = compact ? 205 : 296;
    const x = time => left + (right - left) * (time - start) / (end - start);
    const y = percent => bottom - percent * (bottom - top) / 100;
    const chart = shape("svg", {class: "chart", viewBox: `0 0 ${width} ${bottom + 29}`,
      role: "img", "aria-label": "Measured and projected battery charge with electricity prices"});
    const plotId = "battery-outlook-plot";
    const clip = shape("clipPath", {id: plotId});
    clip.append(shape("rect", {x: left, y: top, width: right - left, height: bottom - top}));
    chart.append(clip,
      shape("rect", {class: "forecast", x: x(now), y: top, width: right - x(now), height: bottom - top}),
      shape("text", {x: left, y: 13}, "Charge"),
      shape("text", {x: (left + x(now)) / 2, y: 33, "text-anchor": "middle", class: "period"}, "Past"),
      shape("text", {x: (x(now) + right) / 2, y: 33, "text-anchor": "middle", class: "period"}, "Outlook"));
    if (priceNumbers.length) chart.append(shape("text", {x: right, y: 13, "text-anchor": "end"}, "Price · ct/kWh"));
    for (const tick of [0, 25, 50, 75, 100]) {
      chart.append(shape("line", {x1: left, x2: right, y1: y(tick), y2: y(tick), class: "guide"}),
        shape("text", {x: left - 5, y: y(tick) + 4, "text-anchor": "end"}, `${tick}%`));
      if (priceNumbers.length) chart.append(shape("text", {x: right + 5, y: y(tick) + 4}, format.format(low + (high - low) * tick / 100)));
    }
    const ticks = compact ? [0, 7, 13, 19] : [-5, 0, 5, 10, 15, 19];
    for (const delta of ticks) {
      const time = now + delta * HOUR;
      chart.append(shape("line", {x1: x(time), x2: x(time), y1: top, y2: bottom, class: delta ? "guide" : "now"}),
        shape("text", {x: x(time), y: bottom + 21, "text-anchor": "middle"}, delta ? clock.format(time) : "Now"));
    }
    const legend = element("div", null, "legend");
    const plotted = [];
    const curves = shape("g", {"clip-path": `url(#${plotId})`});
    for (const row of series) {
      const segments = [[]];
      for (const [time, value] of row.values) {
        if (!Number.isFinite(time)) continue;
        if (value == null) {
          if (segments.at(-1).length) segments.push([]);
        } else {
          segments.at(-1).push([time, value]);
        }
      }
      const visibleSegments = segments.filter(part => part.length && part[0][0] <= end && part.at(-1)[0] >= start);
      if (!visibleSegments.length) continue;
      plotted.push({...row, segments: visibleSegments});
      const item = element("span", row.name, row.dashed ? "dashed" : "");
      item.style.setProperty("--ink", row.color);
      legend.append(item);
      for (const segment of visibleSegments) {
        const points = segment.map(([time, value]) => [x(time), y(row.price ? (value - low) * 100 / (high - low) : value)]);
        const path = line(points, row.step);
        if (row.fill && points.length > 1) curves.append(shape("path",
          {d: `${path}V${bottom}H${points[0][0]}Z`, fill: row.color, opacity: .14}));
        curves.append(points.length === 1 ? shape("circle", {cx: points[0][0], cy: points[0][1], r: 3, fill: row.color}) :
          shape("path", {d: path, fill: "none", stroke: row.color, "stroke-width": row.price ? 1.8 : 2.4,
            "stroke-dasharray": row.dashed ? "6 4" : "none", "stroke-linejoin": "round"}));
      }
    }
    const cursor = shape("line", {y1: top, y2: bottom, class: "cursor", "pointer-events": "none"});
    chart.append(curves, cursor);
    const power = this.renderPower(forecasts, selected, {end, now, width, left, right, x, format});
    this.inspection = {start, end, now, plotted, x, cursor, clock, format, forecasts, fleet, selected, external,
      powerCursor: power?.cursor};

    const heading = element("div", null, "chart-header");
    const title = element("div");
    title.append(element("h2", "Battery outlook"), element("p", "5 hours of history · 19 hours ahead", "muted"));
    const strategies = element("div", null, "group");
    strategies.setAttribute("role", "group");
    strategies.setAttribute("aria-label", "LAHEMS2 plan preview");
    const choices = [["trading", "Trading"], ["zero_grid", "Zero grid"], ["baseline", "Baseline"]];
    if (schedules.some(schedule => schedule.entity_id) || external) choices.push(["external", "Device schedules"]);
    for (const [id, label] of choices) {
      strategies.append(this.button(label, id === this.strategy, () => {
        this.strategy = id;
        this.render();
        this.chart.querySelector("[aria-pressed=true]")?.focus();
      }));
    }
    const planPicker = element("div", null, "plan-picker");
    planPicker.append(element("small", "Plan preview"), strategies);
    heading.append(title, planPicker);
    const planNote = [
      data.batteries?.length
        ? scenario?.status === "Available" ? "LAHEMS2 plan available" : scenario?.status || "Waiting for a LAHEMS2 forecast"
        : "Add batteries in LAHEMS2 Configure to include them in the joint plan.",
      !intervals.length ? scenario?.reason : null,
      intervals.length ? plan.phase_forecast_method : null,
      devices.some(device => device.index === "ecoflow") ? "EcoFlow uses its own plan until added in LAHEMS2." : null,
      data.ev_schedule_status ? `EV plan: ${data.ev_schedule_status}` : null,
      this.historyError ? "Charge history unavailable" : null,
    ];
    const scheduleNote = devices.map(device => {
      const source = schedules[device.index];
      if (!source?.entity_id) return `${device.name}: No external power schedule configured`;
      const reported = Date.parse(source.last_reported);
      const timestamp = Number.isFinite(reported) ? `; reported at ${clock.format(reported)}` : "";
      return `${device.name}: ${source.status} (${source.entity_id}${timestamp})`;
    });
    const empty = element("p", "Waiting for charge readings or prices.", "muted");
    this.chartHeader.replaceChildren(heading);
    this.chartPlot.replaceChildren(...(plotted.length ? [legend, chart] : [empty]),
      ...(power ? [power.chart, power.legend] : []));
    this.timeline.hidden = this.readingValues.hidden = !plotted.length && !power;
    this.planNote.textContent = (external ? scheduleNote : planNote).filter(Boolean).join(" · ");
    this.updateInspection();
  }

  renderPower(rows, selected, {end, now, width, left, right, x, format}) {
    const visible = rows.filter(row => row.end > now && row.start < end);
    if (!visible.length) return null;
    const summaries = visible.map(row => powerSummary(selected.map(index => row.powers[index])));
    const scale = Math.max(250, ...summaries.map(summary => Math.abs(summary.net ?? 0)));
    const center = 59;
    const top = 23;
    const bottom = 95;
    const chart = shape("svg", {class: "chart power-chart", viewBox: `0 0 ${width} 122`, role: "img",
      "aria-label": "Expected battery power in kilowatts. Positive means charging, negative means discharging. The band shows system mode."});
    chart.append(shape("text", {x: left, y: 13}, "Battery power · kW"),
      shape("rect", {class: "forecast", x: x(now), y: top, width: right - x(now), height: bottom - top}),
      shape("line", {class: "guide", x1: left, x2: right, y1: center, y2: center}),
      shape("line", {class: "now", x1: x(now), x2: x(now), y1: top, y2: bottom}));
    for (const [y, label] of [[top, `+${format.format(scale / 1000)}`], [center, "0"],
      [bottom, `−${format.format(scale / 1000)}`]]) {
      chart.append(shape("text", {x: left - 5, y: y + 4, "text-anchor": "end"}, label));
    }
    chart.append(shape("text", {x: left - 5, y: 113, "text-anchor": "end"}, "Mode"));
    visible.forEach((row, index) => {
      const {net, known, total} = summaries[index];
      const start = x(Math.max(row.start, now));
      const barWidth = x(Math.min(row.end, end)) - start;
      if (net != null) {
        const height = Math.abs(net) * (center - top) / scale;
        const color = net < 0 ? "#ca692b" : "#218c82";
        const bar = shape("rect", {x: start, width: barWidth, y: net > 0 ? center - height : center,
          height: Math.max(1, height), fill: color, stroke: color, "stroke-width": known < total ? 1 : 0,
          class: known < total ? "partial" : ""});
        bar.append(shape("title", {}, `${format.format(net)} W · ${known}/${total} batteries`));
        chart.append(bar);
      }
      const marker = shape("rect", {x: start, width: barWidth, y: 103, height: 12, class: `mode-band ${modeClass(row.mode)}`});
      marker.append(shape("title", {}, row.mode));
      chart.append(marker);
    });
    const cursor = shape("line", {y1: top, y2: 115, class: "cursor", "pointer-events": "none"});
    chart.append(cursor);
    const legend = element("div", null, "legend");
    legend.setAttribute("aria-label", "Expected system modes");
    for (const mode of new Set(visible.map(row => row.mode))) legend.append(element("span", mode, modeClass(mode)));
    return {chart, cursor, legend};
  }

  updateInspection() {
    if (!this.inspection) return;
    const {start, end, now, plotted, x, cursor, clock, format, forecasts, fleet, selected, external, powerCursor} = this.inspection;
    const time = start + Number(this.timeInput.value) * (end - start) / Number(this.timeInput.max);
    cursor.setAttribute("x1", x(time));
    cursor.setAttribute("x2", x(time));
    cursor.setAttribute("visibility", time === now ? "hidden" : "visible");
    powerCursor?.setAttribute("x1", x(time));
    powerCursor?.setAttribute("x2", x(time));
    const timeLabel = time === now ? "Now" : clock.format(time);
    this.timeOutput.textContent = timeLabel;
    this.timeInput.setAttribute("aria-valuetext", timeLabel);
    const values = plotted.flatMap(row => {
      const segment = row.segments.findLast(part => {
        if (part.length === 1) return Math.abs(part[0][0] - time) <= QUARTER / 2;
        return part[0][0] <= time && time <= part.at(-1)[0];
      });
      if (!segment) return [];
      const next = segment.findIndex(([stamp]) => stamp > time);
      const [stamp, value] = segment[next > 0 ? next - 1 : segment.length - 1];
      const estimate = !row.step && next > 0
        ? value + (segment[next][1] - value) * (time - stamp) / (segment[next][0] - stamp)
        : value;
      const reading = element("span", `${row.name} ${format.format(estimate)}${row.price ? " ct/kWh" : "%"}`,
        row.dashed ? "dashed" : "");
      reading.style.setProperty("--ink", row.color);
      return [reading];
    });
    const forecast = time >= now ? forecasts.find(row => row.start <= time && time < row.end) : null;
    const detail = [];
    if (forecast) {
      const watts = value => `${format.format(value)} W`;
      const scope = powerSummary(selected.map(index => forecast.powers[index]));
      const coverage = scope.known < scope.total ? ` · ${scope.known}/${scope.total} scheduled` : "";
      detail.push(element("div", `${clock.format(forecast.start)}–${clock.format(forecast.end)} · ${external ? "Device schedules" : "Simulated"} · ${forecast.mode}`));
      if (scope.net != null) detail.push(element("div",
        `${coverage ? "Known subtotal" : "Net battery power"} ${watts(scope.net)} · Charge ${watts(scope.charge)} · Discharge ${watts(scope.discharge)}${coverage}`));
      for (const index of selected) {
        const value = forecast.powers[index];
        detail.push(element("div", `${fleet[index].name} · ${value == null ? "Schedule unavailable" : watts(value)}`));
      }
      if (forecast.grid != null) {
        const direction = forecast.grid < 0 ? "export" : forecast.grid > 0 ? "import" : "balanced";
        const kwh = Math.abs(forecast.grid) * (forecast.end - forecast.start) / 3_600_000_000;
        detail.push(element("div", `${external ? "Estimated" : "Simulated"} grid ${direction} · ${watts(Math.abs(forecast.grid))} · ${format.format(kwh)} kWh`));
      }
    } else if (time >= now) {
      detail.push(element("div", "No battery-power forecast for this quarter", "muted"));
    }
    this.readingValues.replaceChildren(...values, ...detail);
    if (!values.length && !detail.length) this.readingValues.append(element("div", "No reading at this time", "muted"));
  }
}

customElements.define("lahems2-batteries-panel", Lahems2BatteryPanel);
