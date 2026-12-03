const DEVICES = [
  {name: "EcoFlow", scope: "ecoflow", color: "#008c80",
    power: "sensor.ecoflow_stream_system_s3_inverter_total_active_power", soc: "sensor.ecoflow_stream_system_s2_system_soc"},
  {name: "Sessy top", scope: "sessy", color: "#b46a17",
    power: "sensor.sessy_top_battery_power", soc: "sensor.sessy_top_battery_state_of_charge"},
  {name: "Sessy bottom", scope: "sessy", color: "#8755bc",
    power: "sensor.sessy_bottom_battery_power", soc: "sensor.sessy_bottom_battery_state_of_charge"},
];
const SCOPES = [["combined", "Combined"], ["ecoflow", "EcoFlow"], ["sessy", "Sessy"]];
const HOUR = 3600000;
const SVG = "http://www.w3.org/2000/svg";

function node(tag, value, className) {
  const result = document.createElement(tag);
  if (value !== undefined) result.textContent = value;
  if (className) result.className = className;
  return result;
}

function svg(tag, attributes = {}, text) {
  const result = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attributes)) result.setAttribute(key, value);
  if (text !== undefined) result.textContent = text;
  return result;
}

function number(value) {
  if (value == null || value === "") return null;
  return Number.isFinite(Number(value)) ? Number(value) : null;
}

function scale(entity) {
  return entity?.attributes.unit_of_measurement === "kW" ? 1000 : 1;
}

function points(points, step) {
  return points.map(([x, y], i) => i && step ? `H${x}V${y}` : `${i ? "L" : "M"}${x},${y}`).join("");
}

function validForecast(rows, now) {
  return (Array.isArray(rows) ? rows : []).filter(row =>
    row && Number.isFinite(row.time) && row.time >= now - 15 * 60000 && row.time <= now + 9 * HOUR
  ).sort((a, b) => a.time - b.time);
}

function forecast(states, scope, now) {
  const preview = states["sensor.battery_dispatch_preview"];
  const published = Date.parse(preview?.state);
  if (Number.isFinite(published) && Math.abs(now - published) <= 15 * 60000) {
    const rows = validForecast(preview.attributes[scope]?.filter?.(row => row != null)?.map(row =>
      ({time: Number(row.time) * 1000, watts: number(row.watts), solar: number(row.solar_watts)})), now);
    if (rows.length >= 2 && rows.some(row => row.time > now)) return {rows, label: "Battery coordinator preview"};
  }
  const balance = Object.values(states).find(entity => entity.attributes.lahems2_view === "energy_balance");
  const intervals = balance?.attributes.shadow_plan?.intervals;
  const rows = validForecast(intervals?.filter?.(row => row != null)?.map(row => {
    const powers = Array.isArray(row.battery_power_w) ? row.battery_power_w : [];
    return {
      time: Date.parse(row.start),
      watts: scope === "combined" && powers.length > 0 && powers.every(Number.isFinite)
        ? -powers.reduce((sum, power) => sum + power, 0) : null,
      solar: number(row.pv_power_w),
    };
  }), now);
  return rows.some(row => row.time > now && (row.solar != null || row.watts != null))
    ? {rows, label: scope === "combined" ? "LAHEMS2 forecast · configured batteries" : "LAHEMS2 solar forecast"}
    : {rows: [], label: "Forecast unavailable"};
}

class Lahems2BatteryPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"});
    this.scope = "combined";
    this.history = new Map();
    this.historyAt = 0;
    const styles = node("style", `
      :host{display:block;height:100%;overflow:auto;color:var(--primary-text-color);background:var(--primary-background-color)}
      *{box-sizing:border-box} header{min-height:56px;display:flex;align-items:center;gap:12px;padding:0 16px;
        background:var(--app-header-background-color);color:var(--app-header-text-color)}
      header strong{font-size:20px} header a{margin-inline-start:auto;color:inherit}
      main{max-width:1320px;padding:clamp(12px,3vw,30px);margin:auto} h1,h2,p{margin:0} h1{font-size:28px}
      .info{color:var(--secondary-text-color);line-height:1.55}.hero{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;margin-bottom:16px}
      .group{display:flex;gap:6px;flex-wrap:wrap}button{font:inherit;color:inherit;background:var(--card-background-color);
        border:1px solid var(--divider-color);border-radius:8px;padding:7px 12px;cursor:pointer}
      button[aria-pressed=true]{border-color:var(--primary-color);box-shadow:inset 0 0 0 1px var(--primary-color)}
      .metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:10px;margin-bottom:10px}
      section,.metric{min-width:0;background:var(--card-background-color);border:1px solid var(--divider-color);border-radius:12px;padding:16px}
      .metric{border-inline-start:4px solid var(--ink,var(--divider-color))}.metric b{font-size:20px;display:block;margin:4px 0}
      .chart{display:block;width:100%;height:auto}.scroller{overflow-x:auto}.chart{min-width:640px}
      .chart text{fill:currentColor;font:13px system-ui}.guide{stroke:currentColor;opacity:.16}.zero{opacity:.35}
      .legend{display:flex;column-gap:18px;row-gap:5px;flex-wrap:wrap;margin:8px 0}.legend span::before{content:"";display:inline-block;width:14px;border-top:3px solid var(--ink);margin-inline-end:6px;vertical-align:middle}
      .legend .dashed::before{border-top-style:dashed}.status{margin-top:7px}
    `);
    this.menu = node("ha-menu-button");
    const header = node("header");
    const overview = node("a", "LAHEMS2 overview");
    overview.href = "/lahems2-overview";
    header.append(this.menu, node("strong", "Home batteries"), overview);
    const main = node("main");
    const hero = node("div", undefined, "hero");
    const introduction = node("div");
    introduction.append(node("h1", "Battery power and outlook"), node("p", "Measured output and planned energy flows", "info"));
    this.buttons = node("div", undefined, "group");
    this.buttons.setAttribute("role", "group");
    this.buttons.setAttribute("aria-label", "Battery selection");
    for (const [id, label] of SCOPES) {
      const button = node("button", label);
      button.type = "button";
      button.dataset.scope = id;
      button.addEventListener("click", () => {this.scope = id; this.render();});
      this.buttons.append(button);
    }
    hero.append(introduction, this.buttons);
    this.metrics = node("div", undefined, "metrics");
    this.chart = node("section");
    this.controls = node("a", "Open EcoFlow controls");
    this.controls.href = "/tv-dashboard/ecoflow-stream";
    const footer = node("p", undefined, "info status");
    footer.append(this.controls);
    main.append(hero, this.metrics, this.chart, footer);
    this.shadowRoot.append(styles, header, main);
  }

  set narrow(value) { this.menu.narrow = value; }

  connectedCallback() {
    if (this._hass && !this.historyAt) this.readHistory();
  }

  set hass(hass) {
    this._hass = hass;
    this.menu.hass = hass;
    const state = hass.states;
    this.controls.hidden = !state["input_select.ecoflow_stream_mode"];
    const readings = DEVICES.flatMap(item => [state[item.power], state[item.soc]]);
    const balance = this.balanceId && state[this.balanceId] ||
      Object.values(state).find(item => item.attributes.lahems2_view === "energy_balance");
    this.balanceId = balance?.entity_id;
    const watched = [...readings, balance, state["sensor.battery_dispatch_preview"],
      state["input_select.battery_coordinator_mode"], state["input_text.battery_coordinator_status"]];
    const locale = `${hass.locale?.language ?? hass.language}/${hass.config.time_zone}`;
    if (locale !== this.locale || watched.some((entry, index) => entry !== this.watched?.[index])) {
      this.locale = locale;
      this.watched = watched;
      this.render();
    }
    if (Date.now() - this.historyAt >= 180000) this.readHistory();
  }

  async readHistory() {
    if (!this.isConnected || this.historyLoading) return;
    const hass = this._hass;
    const entities = DEVICES.map(device => device.power).filter(id => hass.states[id]);
    if (!entities.length) return;
    this.historyLoading = true;
    this.historyAt = Date.now();
    const start = new Date(this.historyAt - 6 * HOUR).toISOString();
    try {
      const history = await hass.callApi("GET",
        `history/period/${start}?filter_entity_id=${encodeURIComponent(entities.join(","))}&minimal_response&no_attributes`);
      this.history = new Map(history.flatMap(group => {
        const id = group[0]?.entity_id;
        if (!id) return [];
        const bins = new Map();
        for (const row of group) {
          const time = Date.parse(row.last_changed ?? row.last_updated);
          const bucket = Math.floor(time / 120000) * 120000;
          if (!Number.isFinite(bucket)) continue;
          const value = number(row.state);
          bins.set(bucket, value == null ? null : value * scale(hass.states[id]));
        }
        return [[id, Array.from(bins).sort((a, b) => a[0] - b[0])]];
      }));
      this.historyError = false;
    } catch {
      this.historyError = true;
    } finally {
      this.historyLoading = false;
      if (this.isConnected) this.render();
    }
  }

  render() {
    if (!this._hass) return;
    const hass = this._hass;
    const states = hass.states;
    const locale = hass.locale?.language ?? hass.language;
    const format = new Intl.NumberFormat(locale, {maximumFractionDigits: 1});
    const clock = new Intl.DateTimeFormat(locale, {hour: "2-digit", minute: "2-digit", timeZone: hass.config.time_zone});
    const now = Date.now();
    const visible = DEVICES.filter(item => this.scope === "combined" || item.scope === this.scope);
    const outlook = forecast(states, this.scope, now);
    for (const button of this.buttons.children) button.setAttribute("aria-pressed", String(button.dataset.scope === this.scope));
    const cards = visible.map(device => {
      const current = number(states[device.power]?.state);
      const watts = current == null ? null : current * scale(states[device.power]);
      const soc = number(states[device.soc]?.state);
      const card = node("div", undefined, "metric");
      card.style.setProperty("--ink", device.color);
      card.append(node("span", device.name), node("b", soc == null ? "SoC unavailable" : `${format.format(soc)}%`),
        node("p", watts == null ? "Power unavailable" : `${watts >= 30 ? "Discharging" : watts <= -30 ? "Charging" : "Idle"} · ${format.format(Math.abs(watts))} W`, "info"));
      return card;
    });
    const mode = states["input_select.battery_coordinator_mode"];
    if (mode && !["unknown", "unavailable"].includes(mode.state)) {
      const card = node("div", undefined, "metric");
      const status = states["input_text.battery_coordinator_status"]?.state;
      card.append(node("span", "Battery coordinator"), node("b", mode.state));
      if (status && !["unknown", "unavailable"].includes(status)) card.append(node("p", status, "info"));
      this.metrics.replaceChildren(...cards, card);
    } else this.metrics.replaceChildren(...cards);
    this.renderChart(visible, outlook, now, clock, format);
  }

  renderChart(devices, outlook, now, clock, format) {
    const measured = devices.map(device => {
      const history = this.history.get(device.power) || [];
      const entity = this._hass.states[device.power];
      const latest = number(entity?.state);
      return {label: device.name, color: device.color,
        values: latest == null ? history : [...history, [now, latest * scale(entity)]]};
    }).filter(row => row.values.length);
    const series = [...measured];
    if (outlook.rows.some(row => row.watts != null)) series.push(
      {label: "Planned battery power", color: "#3979ca", step: true, values: outlook.rows.map(row => [row.time, row.watts])});
    if (outlook.rows.some(row => row.solar != null)) series.push(
      {label: "Expected solar", color: "#b38c17", step: true, values: outlook.rows.map(row => [row.time, row.solar])});
    const start = now - 6 * HOUR;
    const finish = now + 9 * HOUR;
    const values = series.flatMap(row => row.values.filter(([time, value]) => time >= start && time <= finish && value != null)
      .map(([, value]) => Math.abs(value)));
    const maximum = Math.ceil(Math.max(1000, ...values) / 1000) * 1000;
    const x = t => 72 + 882 * (t - start) / (finish - start);
    const y = w => 167 - 128 * w / maximum;
    const chart = svg("svg", {class: "chart", viewBox: "0 0 985 334", role: "img", "aria-label": "Battery output, planned dispatch and expected solar in kilowatts"});
    const range = [-maximum, -maximum / 2, 0, maximum / 2, maximum];
    for (const power of range) {
      chart.append(svg("line", {x1: 72, x2: 954, y1: y(power), y2: y(power), class: power ? "guide" : "guide zero"}),
        svg("text", {x: 62, y: y(power) + 4, "text-anchor": "end"}, `${format.format(power / 1000)} kW`));
    }
    for (const delta of [-6, -3, 0, 3, 6, 9]) {
      const time = now + delta * HOUR;
      chart.append(svg("line", {x1: x(time), x2: x(time), y1: 26, y2: 295, class: delta ? "guide" : "guide zero"}),
        svg("text", {x: x(time), y: 318, "text-anchor": "middle"}, clock.format(time)));
    }
    chart.append(svg("text", {x: x(now), y: 20, "text-anchor": "middle"}, "Now"));
    const legend = node("div", undefined, "legend");
    for (const {label, color, values: readings, step} of series) {
      const name = node("span", label, step ? "dashed" : undefined);
      name.style.setProperty("--ink", color);
      legend.append(name);
      const segments = [[]];
      for (const [time, value] of readings) {
        if (time < start || time > finish) continue;
        if (value == null) { if (segments.at(-1).length) segments.push([]); continue; }
        segments.at(-1).push([x(time), y(value)]);
      }
      for (const segment of segments) {
        if (!segment.length) continue;
        if (segment.length === 1) chart.append(svg("circle", {cx: segment[0][0], cy: segment[0][1], r: 3, fill: color}));
        else chart.append(svg("path", {d: points(segment, step), fill: "none", stroke: color,
          "stroke-width": 2.4, "stroke-dasharray": step ? "7 5" : "none"}));
      }
    }
    const scroll = node("div", undefined, "scroller");
    scroll.append(chart);
    const note = [outlook.label, "Positive battery power is discharge", this.historyError ? "History unavailable" : ""].filter(Boolean).join(" · ");
    this.chart.replaceChildren(node("h2", "Last six hours and next nine hours"), legend, scroll, node("p", note, "info status"));
  }
}

customElements.define("lahems2-batteries-panel", Lahems2BatteryPanel);
