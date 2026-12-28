const MODES = {pause: "Pause", zero_grid: "NoM", max_buy: "Max charge", max_sell: "Max discharge", trading: "Trading"};

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function table(headings, rows) {
  const wrapper = element("div");
  wrapper.className = "table";
  const node = element("table");
  const header = node.createTHead().insertRow();
  for (const label of headings) {
    const cell = element("th", label);
    cell.scope = "col";
    header.append(cell);
  }
  const body = node.createTBody();
  for (const row of rows) body.insertRow().append(...row.map(value => element("td", value ?? "—", "lines")));
  wrapper.append(node);
  return wrapper;
}

const STYLES = `
  :host { display:block; height:100%; overflow:auto; color:var(--primary-text-color); background:var(--primary-background-color); }
  header { display:flex; gap:12px; align-items:center; min-height:56px; padding:0 16px; background:var(--card-background-color); }
  main { max-width:1100px; margin:auto; padding:clamp(12px,3vw,28px); }
  h1 { margin-top:0; } h2 { font-size:1.15rem; }
  .actions { display:flex; align-items:center; flex-wrap:wrap; gap:10px; }
  button, select, textarea { font:inherit; color:inherit; background:var(--card-background-color); border:1px solid var(--divider-color); border-radius:8px; padding:8px; }
  button { cursor:pointer; } button:disabled { opacity:.5; cursor:default; }
  button:focus-visible, select:focus-visible { outline: 2px solid var(--primary-color, #00796b); outline-offset: 2px; }
  textarea:focus-visible { outline: 2px solid var(--primary-color, #00796b); outline-offset: 2px; }
  summary:focus-visible { outline: 2px solid var(--primary-color, #00796b); outline-offset: 2px; }
  section { border:1px solid var(--divider-color); background:var(--card-background-color); border-radius:12px; padding:12px 16px; margin-top:12px; }
  .lines { white-space: pre-line; }
  .table { overflow:auto; } table { width:100%; border-collapse:collapse; text-align:start; }
  th, td { padding:7px; text-align:start; border-bottom:1px solid var(--divider-color); overflow-wrap:anywhere; }
  summary { cursor:pointer; margin:12px 0; } textarea { width:100%; min-height:220px; box-sizing:border-box; }
`;

class Lahems2FleetTestPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"});
    this.menu = element("ha-menu-button");
    const header = element("header");
    header.append(this.menu, element("strong", "LAHEMS2"));
    const main = element("main");
    const label = element("label", "Test mode");
    label.htmlFor = "fleet-test-mode";
    this.mode = element("select");
    this.mode.id = label.htmlFor;
    for (const [value, name] of Object.entries(MODES)) {
      const option = element("option", name);
      option.value = value;
      this.mode.append(option);
    }
    this.run = element("button", "Run on current readings");
    this.run.type = "button";
    this.run.onclick = () => this.check();
    const actions = element("div");
    actions.className = "actions";
    actions.append(label, this.mode, this.run);
    this.status = element("p", null, "lines");
    this.status.setAttribute("role", "status");
    this.result = element("div");
    main.append(element("h1", "Fleet test"), element("p", "Read-only rehearsal using your live Home Assistant readings."),
      actions, this.status, this.result);
    this.shadowRoot.append(element("style", STYLES), header, main);
  }

  set hass(value) {
    this._hass = value;
    this.menu.hass = value;
    this.run.disabled = this.running || !value.user?.is_admin;
  }

  set narrow(value) { this.menu.narrow = value; }

  async check() {
    if (this.running || !this._hass?.user?.is_admin) return;
    this.running = this.run.disabled = this.mode.disabled = true;
    this.status.textContent = "Reading current values…";
    this.result.replaceChildren();
    try {
      const report = await this._hass.callWS({type: "lahems2/fleet_test", mode: this.mode.value});
      this.render(report);
      this.previous = report;
    } catch (error) {
      this.status.textContent = error.message || "Could not read fleet diagnostics.";
    } finally {
      this.running = this.mode.disabled = false;
      this.run.disabled = !this._hass.user?.is_admin;
    }
  }

  render(report) {
    const locale = this._hass.locale?.language ?? this._hass.language;
    const number = new Intl.NumberFormat(locale, {maximumFractionDigits: 2});
    const clock = new Intl.DateTimeFormat(locale, {
      timeZone: this._hass.config.time_zone, dateStyle: "short", timeStyle: "medium",
    });
    const time = stamp => stamp ? clock.format(new Date(stamp)) : "—";
    const value = (amount, unit) => amount == null ? "—" : `${number.format(amount)} ${unit}`;
    const {grid, ev, batteries, rehearsal, preview, live_handoff: live} = report;
    this.status.textContent = [
      `Mode: ${report.mode}`,
      `Captured: ${time(report.captured_at)}`,
      `Rehearsal: ${rehearsal.passed ? "Passed" : "On hold"}`,
    ].join("\n");
    const readiness = element("section");
    readiness.append(element("h2", "Quarter and controller"),
      element("p", rehearsal.reason || `Reviewed quarter: ${time(preview.start)} – ${time(preview.end)}`),
      element("p", live.reason || `Live handoff available through ${live.script}.`));
    const meter = element("section");
    meter.append(element("h2", "Grid and EV"),
      element("p", [
        `Net grid: ${value(grid.net_w, "W")}`,
        `Source: ${grid.total_entity_id || "No grid source"}`,
        `Last reported: ${time(grid.last_reported)}`,
      ].join("\n"), "lines"),
      table(["Phase", "Power", "Current", "Diagnostic"], Object.entries(grid.phases).map(([name, phase]) => [
        name.toUpperCase(), value(phase.net_power_w, "W"), value(phase.current_a, "A"),
        (grid.diagnostics[name] ?? []).map(row => [
          row.kind && `Kind: ${row.kind}`,
          row.status && `Status: ${row.status}`,
          row.entity_id && `Entity: ${row.entity_id}`,
        ].filter(Boolean).join("\n")).filter(Boolean).join("\n\n"),
      ])),
      element("p", [
        `EV measured: ${value(ev.measured_w, "W")}`,
        `EV planned: ${value(ev.planned_w, "W")}`,
        `Schedule: ${ev.schedule_status}`,
      ].join("\n"), "lines"));
    const devices = element("section");
    const previous = new Map((this.previous?.batteries ?? []).filter(battery => battery.power_entity_id)
      .map(battery => [battery.power_entity_id, battery.measured_w]));
    devices.append(element("h2", "Batteries"),
      table(["Battery", "Phase", "Measured", "Change", "SoC", "Proposed", "Mode"], batteries.map((battery, index) => {
        const before = previous.get(battery.power_entity_id);
        const change = before == null || battery.measured_w == null ? null : battery.measured_w - before;
        return [
          battery.name, battery.phase, value(battery.measured_w, "W"), value(change, "W"),
          value(battery.soc_percent, "%"), value(preview.batteries?.[index]?.target_w, "W"),
          battery.control.reported_option || battery.control.reason,
        ];
      })));
    const candidates = element("details");
    candidates.append(element("summary", "Possible device controls"), table(["Battery", "Entity", "Value", "Options or range"],
      batteries.flatMap(battery => battery.candidates.map(item => [
        battery.name, item.entity_id, item.state,
        item.options?.join(", ") || [item.min, item.max, item.step, item.unit_of_measurement].filter(part => part != null).join(" / "),
      ]))));
    devices.append(candidates);
    const details = element("details");
    const reportText = element("textarea");
    reportText.value = JSON.stringify(this.previous ? {previous: this.previous, current: report} : report, null, 2);
    reportText.readOnly = true;
    reportText.setAttribute("aria-label", "Fleet test report JSON");
    details.append(element("summary", "Copy test report"), reportText);
    this.result.replaceChildren(readiness, meter, devices, details);
  }
}

if (!customElements.get("lahems2-fleet-test-panel")) customElements.define("lahems2-fleet-test-panel", Lahems2FleetTestPanel);
