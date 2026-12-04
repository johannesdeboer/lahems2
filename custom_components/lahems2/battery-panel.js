const PALETTE = ["#159b86", "#c46d28", "#8b64c7", "#4385c5", "#c34679"];
const HOUR = 3600000;
const QUARTER = HOUR / 4;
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

class Lahems2BatteryPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"});
    this.scope = "all";
    this.strategy = "trading";
    this.history = new Map();
    const styles = element("style", `
      :host{display:block;height:100%;overflow:auto;color:var(--primary-text-color);background:var(--primary-background-color)}
      *{box-sizing:border-box}header{min-height:56px;display:flex;align-items:center;gap:12px;padding:0 16px;
      background:var(--app-header-background-color);color:var(--app-header-text-color)}
      header strong{font-size:20px} header a{margin-inline-start:auto;color:inherit}
      main{max-width:1320px;padding:clamp(12px,3vw,30px);margin:auto}h1,h2,p{margin:0}h1{font-size:26px}
      a{color:var(--link-text-color)} .muted{color:var(--secondary-text-color);line-height:1.55}
      .hero,.group{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
      .hero{justify-content:space-between;margin-bottom:12px}
      button{font:inherit;color:inherit;background:var(--card-background-color);border:1px solid var(--divider-color);
      border-radius:8px;padding:7px 12px;cursor:pointer}
      button[aria-pressed=true]{border-color:var(--primary-color);box-shadow:inset 0 0 0 1px var(--primary-color)}
      .metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,185px),1fr));gap:10px}
      section,.metric{min-width:0;background:var(--card-background-color);border:1px solid var(--divider-color);
      border-radius:12px;padding:16px;margin-bottom:10px}
      .metric{border-inline-start:4px solid var(--ink,var(--divider-color))}.metric b{font-size:23px;display:block;margin:4px 0}
      .chart{display:block;width:100%;height:auto;min-width:560px}.scroll{overflow-x:auto}
      .chart text{fill:currentColor;font:13px system-ui}.guide{stroke:currentColor;opacity:.14}.now{opacity:.42}
      .legend{display:flex;gap:8px 18px;flex-wrap:wrap;margin:8px 0}.legend span::before{content:"";display:inline-block;
      width:14px;border-top:3px solid var(--ink);margin-inline-end:6px;vertical-align:middle}
      .legend .dashed::before{border-top-style:dashed}.controls .group{margin:10px 0}
    `);
    this.menu = element("ha-menu-button");
    const header = element("header");
    const overview = element("a", "LAHEMS2 overview");
    overview.href = "/lahems2-overview";
    header.append(this.menu, element("strong", "Home batteries"), overview);
    const main = element("main");
    this.tabs = element("div", null, "group");
    this.tabs.setAttribute("aria-label", "Batteries");
    const hero = element("div", null, "hero");
    hero.append(element("h1", "Battery overview"), this.tabs);
    this.metrics = element("div", null, "metrics");
    this.phaseMeters = element("section");
    this.controls = element("section", null, "controls");
    this.chart = element("section");
    main.append(hero, this.metrics, this.phaseMeters, this.controls, this.chart);
    this.shadowRoot.append(styles, header, main);
  }

  set narrow(value) { this.menu.narrow = value; }

  set hass(hass) {
    this._hass = hass;
    this.menu.hass = hass;
    const balance = hass.states[this.balanceId] ??
      Object.values(hass.states).find(entity => entity.attributes.lahems2_view === "energy_balance");
    this.balanceId = balance?.entity_id;
    const watched = [balance, ...[ECO_MODE, ECO_AUTOMATION, ECO_FORECAST, ECO_SOC, ECO_POWER, ECO_STATUS, PRICES,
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
    const devices = (data.batteries ?? []).map((battery, index) => {
      const id = battery.soc_entity_id;
      const device = hass.devices?.[hass.entities?.[id]?.device_id];
      const eco = [id, battery.power_entity_id, battery.controller].some(value => /ecoflow/i.test(value ?? ""));
      return {...battery, index, eco, name: battery.name ?? device?.name_by_user ?? device?.name ??
        (eco ? "EcoFlow" : battery.controller || `Battery ${index + 1}`), color: PALETTE[index % PALETTE.length]};
    });
    if (states[ECO_MODE] && states[ECO_SOC] && !devices.some(device => device.eco)) {
      devices.push({
        index: "ecoflow", eco: true, name: "EcoFlow", color: PALETTE[devices.length % PALETTE.length],
        soc_entity_id: ECO_SOC, soc_percent: soc(states[ECO_SOC].state),
        own_power: numeric(states[ECO_POWER]?.state), own_status: states[ECO_STATUS]?.state,
      });
    }
    if (this.scope !== "all" && !devices.some(device => device.index === this.scope)) this.scope = "all";
    const visible = devices.filter(device => this.scope === "all" || device.index === this.scope);
    this.tabs.replaceChildren(...[["all", "All batteries"], ...devices.map(device => [device.index, device.name])]
      .map(([id, label]) => this.button(label, id === this.scope, () => {this.scope = id; this.render();})));
    const locale = hass.locale?.language ?? hass.language;
    const format = new Intl.NumberFormat(locale, {maximumFractionDigits: 1});
    const clock = new Intl.DateTimeFormat(locale, {hour: "2-digit", minute: "2-digit", timeZone: hass.config.time_zone});
    this.metrics.replaceChildren(...visible.map(device => {
      const card = element("div", null, "metric");
      card.style.setProperty("--ink", device.color);
      const power = device.power_w;
      const flow = device.own_power != null ? [device.own_status, `${format.format(device.own_power)} W`].filter(Boolean).join(" · ") :
        power == null ? "Power unavailable" :
        `${power > 30 ? "Charging" : power < -30 ? "Discharging" : "Idle"} · ${format.format(Math.abs(power))} W`;
      card.append(element("span", device.name), element("b", device.soc_percent == null ? "SoC unavailable" :
        `${format.format(device.soc_percent)}%`), element("p", flow, "muted"));
      return card;
    }));
    this.renderControls(states, this.scope === "all" || visible.some(device => device.eco), format);
    const phases = data.phase_measurements ?? {};
    const meter = data.grid_meter_status;
    this.phaseMeters.hidden = !Object.keys(phases).length && !meter;
    if (!this.phaseMeters.hidden) {
      const live = element("div", null, "group");
      for (const phase of ["l1", "l2", "l3"]) {
        const values = phases[phase];
        const readings = [
          values?.current_a != null ? `${format.format(values.current_a)} A` : null,
          values?.net_power_w != null
            ? `${format.format(Math.abs(values.net_power_w))} W ${values.net_power_w < 0 ? "export" : "import"}`
            : null,
        ].filter(Boolean);
        live.append(element("p", `${phase.toUpperCase()} · ${readings.join(" · ") || "Unavailable"}`));
      }
      this.phaseMeters.replaceChildren(element("h2", "Live grid phases"), live);
      if (meter) {
        const source = {primary: "Primary P1", backup: "Backup P1"}[meter.source] ?? "Meter unavailable";
        const total = data.grid_w == null ? "" :
          `${format.format(Math.abs(data.grid_w))} W ${data.grid_w < 0 ? "export" : "import"}`;
        const meterClock = new Intl.DateTimeFormat(locale, {
          hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: hass.config.time_zone,
        });
        const reported = meter.last_reported ? `Reported at ${meterClock.format(new Date(meter.last_reported))}` : "";
        const meterName = hass.states[meter.entity_id]?.attributes?.friendly_name ?? meter.entity_id;
        const notes = [
          source, meterName, total, meter.source && !Object.keys(phases).length ? "Total power only" : "",
          meter.primary_recovering ? "Waiting for stable primary reports" : "", reported,
        ];
        this.phaseMeters.append(element("p", notes.filter(Boolean).join(" · "), "muted"));
      }
    }
    this.renderChart(visible, data, states, Date.now(), clock, format);
  }

  renderControls(states, show, format) {
    const state = states[ECO_MODE];
    this.controls.hidden = !show || !state?.attributes.options?.length;
    if (this.controls.hidden) return;
    const row = element("div", null, "group");
    const status = element("p", states[ECO_AUTOMATION]?.state === "on" ? "" : "EcoFlow mode automation is off.", "muted");
    status.setAttribute("role", "status");
    for (const option of state.attributes.options) {
      const button = this.button(option, option === state.state, async () => {
        try {
          await this._hass.callService("input_select", "select_option", {entity_id: ECO_MODE, option});
        } catch { status.textContent = "Could not change the EcoFlow mode."; }
      });
      button.disabled = states[ECO_AUTOMATION]?.state !== "on";
      row.append(button);
    }
    const details = element("div", null, "group");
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
      details.append(field);
    }
    const prices = [[PRICES, "Buy"], [SELL_PRICES, "Sell"]].flatMap(([id, name]) => {
      const value = currentPrice(states[id]);
      return value == null ? [] : [`${name} ${format.format(value)} ct/kWh`];
    });
    if (prices.length) details.append(element("p", prices.join(" · "), "muted"));
    this.controls.replaceChildren(element("h2", "EcoFlow operating mode"), row, status, details);
  }

  renderChart(devices, data, states, now, clock, format) {
    const plan = data.shadow_plan ?? {};
    const scenario = this.strategy === "trading" ? plan : plan.alternatives?.[this.strategy];
    const intervals = scenario?.intervals ?? [];
    const start = now - 5 * HOUR;
    const end = now + 19 * HOUR;
    const series = [];
    for (const device of devices) {
      const history = (this.history.get(device.soc_entity_id) ?? []).slice();
      if (device.soc_percent != null) history.push([now, device.soc_percent]);
      else history.push([now, null]);
      series.push({name: `${device.name} measured`, color: device.color, values: history, fill: true, step: true});
      series.push({name: `${device.name} expected · LAHEMS2`, color: device.color, dashed: true,
        values: intervals.map(slot => [Date.parse(slot.end), soc(slot.battery_end_soc_percent?.[device.index])])});
      if (device.eco) series.push({name: "EcoFlow controller forecast", color: "#3980c7", dashed: true, values: ecoForecast(states, now)});
    }
    const price = new Map();
    const tariff = states[PRICES]?.attributes;
    const fixedEnd = Date.parse(tariff?.end_of_fixed_prices_dt);
    for (const record of tariff?.records ?? []) {
      const time = Date.parse(record.time);
      const value = numeric(record.price);
      if (value != null && time % QUARTER === 0 && time + QUARTER <= fixedEnd) price.set(time, value);
    }
    for (const slot of intervals) {
      const value = numeric(slot.import_price);
      if (value != null) price.set(Date.parse(slot.start), value * 100);
    }
    const priceValues = [];
    for (const [time, value] of [...price].sort(([a], [b]) => a - b)) {
      if (time >= end || time + QUARTER <= start) continue;
      if (priceValues.length && priceValues.at(-1)[0] < time) priceValues.push([time, null]);
      priceValues.push([Math.max(time, start), value], [Math.min(time + QUARTER, end), value]);
    }
    series.push({name: "Buy price", color: "#e49a17", values: priceValues, step: true, price: true});
    const priceNumbers = priceValues.map(([, value]) => value).filter(value => value != null);
    const low = Math.min(0, ...priceNumbers);
    const high = Math.max(low + 1, 5, ...priceNumbers);
    const x = t => 58 + 880 * (t - start) / (end - start);
    const y = percent => 285 - percent * 2.45;
    const chart = shape("svg", {class: "chart", viewBox: "0 0 1010 332", role: "img", "aria-label": "Battery charge percentage and buy price in cents per kilowatt-hour"});
    chart.append(shape("text", {x: 22, y: 23}, "SoC (%)"));
    if (priceNumbers.length) chart.append(shape("text", {x: 998, y: 23, "text-anchor": "end"}, "ct/kWh"));
    for (const tick of [0, 25, 50, 75, 100]) {
      chart.append(shape("line", {x1: 58, x2: 938, y1: y(tick), y2: y(tick), class: "guide"}),
        shape("text", {x: 48, y: y(tick) + 4, "text-anchor": "end"}, `${tick}%`));
      if (priceNumbers.length) chart.append(shape("text", {x: 948, y: y(tick) + 4}, format.format(low + (high - low) * tick / 100)));
    }
    for (const delta of [-5, 0, 5, 10, 15, 19]) {
      const time = now + delta * HOUR;
      chart.append(shape("line", {x1: x(time), x2: x(time), y1: 40, y2: 285, class: delta ? "guide" : "guide now"}),
        shape("text", {x: x(time), y: 310, "text-anchor": "middle"}, delta ? clock.format(time) : "Now"));
    }
    const legend = element("div", null, "legend");
    for (const row of series) {
      const segments = [[]];
      for (const [time, value] of row.values) {
        if (time < start || time > end || !Number.isFinite(time)) continue;
        if (value == null) { if (segments.at(-1).length) segments.push([]); continue; }
        segments.at(-1).push([x(time), y(row.price ? (value - low) * 100 / (high - low) : value)]);
      }
      if (!segments.some(segment => segment.length)) continue;
      const item = element("span", row.name, row.dashed ? "dashed" : "");
      item.style.setProperty("--ink", row.color);
      legend.append(item);
      for (const segment of segments.filter(part => part.length)) {
        const path = line(segment, row.step);
        if (row.fill && segment.length > 1) chart.append(shape("path",
          {d: `${path}V285H${segment[0][0]}Z`, fill: row.color, opacity: .13}));
        chart.append(segment.length === 1 ? shape("circle", {cx: segment[0][0], cy: segment[0][1], r: 3, fill: row.color}) :
          shape("path", {d: path, fill: "none", stroke: row.color, "stroke-width": 2.2, "stroke-dasharray": row.dashed ? "6 4" : "none"}));
      }
    }
    const heading = element("div", null, "hero");
    const strategies = element("div", null, "group");
    strategies.setAttribute("aria-label", "LAHEMS2 planning preview");
    for (const [id, label] of [["trading", "Trading"], ["zero_grid", "Zero grid"], ["baseline", "Baseline"]]) {
      strategies.append(this.button(label, id === this.strategy, () => {this.strategy = id; this.render();}));
    }
    heading.append(element("h2", "Battery SoC and electricity price · 24 hours"), strategies);
    const scroll = element("div", null, "scroll");
    scroll.append(chart);
    const note = [
      data.batteries?.length ? scenario?.status || "Waiting for a LAHEMS2 forecast" : "Configure batteries in LAHEMS2 to include them in the joint plan.",
      !intervals.length ? scenario?.reason : null,
      intervals.length ? plan.phase_forecast_method : null,
      devices.some(device => device.index === "ecoflow") ? "EcoFlow uses its own plan until added in LAHEMS2." : null,
      data.ev_schedule_status ? `EV plan: ${data.ev_schedule_status}` : null,
      this.historyError ? "SoC history unavailable" : null,
    ].filter(Boolean).join(" · ");
    this.chart.replaceChildren(heading, legend, scroll, element("p", note, "muted"));
  }
}

customElements.define("lahems2-batteries-panel", Lahems2BatteryPanel);
