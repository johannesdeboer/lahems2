const GROUPS = {
  total: "Total grid power",
  power: "Net power",
  import: "Consumed from the grid",
  export: "Produced to the grid",
  current: "Current",
};

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function ageLabel(seconds) {
  if (seconds == null) return "No report";
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${seconds % 60}s ago`;
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m ago`;
}

class MeterCheckPanel extends HTMLElement {
  constructor() {
    super();
    this.flowId = window.location.hash.slice(1);
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; color: var(--primary-text-color); }
        main { max-width: 700px; margin: 24px auto; padding: 20px; box-sizing: border-box;
          background: var(--card-background-color); border: 1px solid var(--divider-color);
          border-radius: var(--ha-card-border-radius, 12px); }
        h1 { font-size: 23px; margin: 0 0 6px; }
        p { margin: 0 0 14px; color: var(--secondary-text-color); }
        table { width: 100%; border-collapse: collapse; table-layout: fixed; }
        th, td { padding: 8px 6px; border-bottom: 1px solid var(--divider-color); }
        th { text-align: left; }
        th:first-child { width: 34px; }
        th:nth-child(3) { width: 82px; text-align: right; }
        th:last-child { width: 135px; }
        .group { color: var(--secondary-text-color); background: var(--secondary-background-color); }
        .sensor { overflow-wrap: anywhere; }
        small { display: block; color: var(--secondary-text-color); }
        .value { text-align: right; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
        .lines { white-space: pre-line; }
        .status { font-size: 12px; }
        .ready { color: var(--success-color, #2e7d32); }
        .wait { color: var(--warning-color, #9d6100); }
        form { margin-top: 16px; }
        label { display: flex; align-items: baseline; gap: 7px; }
        [hidden] { display: none !important; }
        footer { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 16px; }
        button { font: inherit; color: var(--primary-text-color); background: transparent;
          border: 1px solid var(--divider-color); border-radius: 20px; padding: 8px 14px; cursor: pointer; }
        button[type=submit] { margin-left: auto; color: var(--text-primary-color, white);
          background: var(--primary-color); border-color: transparent; font-weight: 600; }
        button:disabled { opacity: .48; cursor: default; }
        button:focus-visible { outline: 2px solid var(--primary-color, #00796b); outline-offset: 2px; }
        input[type="checkbox"] { width: 16px; height: 16px; }
        input[type="checkbox"]:focus-visible { outline: 2px solid var(--primary-color, #00796b); outline-offset: 2px; }
        .message { margin: 10px 0 0; }
        @media (max-width: 550px) {
          main { margin: 12px 8px; padding: 12px; }
          th, td { padding: 6px 4px; }
          th:first-child { width: 25px; }
          th:nth-child(3) { width: 64px; }
          th:last-child { width: 91px; }
          .sensor small { font-size: 10px; }
        }
      </style>
      <main>
        <h1>Check readings</h1>
        <p id="meter" class="lines">Connecting to Home Assistant…</p>
        <table aria-label="Live grid readings" hidden>
          <thead><tr><th>Phase</th><th>Sensor</th><th>Value</th><th>Last report</th></tr></thead>
        </table>
        <form hidden>
          <label hidden><input type="checkbox"> Continue without all fresh readings</label>
          <footer>
            <button type="button" data-action="edit">Back to sensors</button>
            <button type="button" data-action="modes">Change phase types</button>
            <button type="submit" disabled>Continue</button>
          </footer>
        </form>
        <p class="message" role="status"></p>
      </main>`;
    this.table = this.shadowRoot.querySelector("table");
    this.form = this.shadowRoot.querySelector("form");
    this.override = this.form.querySelector("input");
    this.submit = this.form.querySelector("[type=submit]");
    this.message = this.shadowRoot.querySelector(".message");
    this.override.addEventListener("change", () => this.updateButtons());
    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.advance("save");
    });
    for (const button of this.form.querySelectorAll("[data-action]")) {
      button.addEventListener("click", () => this.advance(button.dataset.action));
    }
  }

  set hass(hass) {
    this._hass = hass;
    this.start();
  }

  connectedCallback() {
    this.start();
  }

  disconnectedCallback() {
    clearInterval(this.timer);
    this.timer = null;
  }

  start() {
    if (!this.isConnected || !this._hass || this.timer || this.done) return;
    if (!this.flowId) {
      this.shadowRoot.getElementById("meter").textContent = "Open this check from LAHEMS2 Configure.";
      return;
    }
    this.timer = setInterval(() => this.refresh(), 1000);
    this.refresh();
  }

  request(options = {}) {
    return this._hass.callWS({ type: "lahems2/meter_review", flow_id: this.flowId, ...options });
  }

  async refresh() {
    if (this.refreshing || this.submitting || this.done) return;
    this.refreshing = true;
    try {
      const snapshot = await this.request();
      if (!this.submitting && !this.done) {
        this.renderReadings(snapshot);
        this.message.textContent = "";
      }
    } catch (error) {
      if (!this.submitting && !this.done) {
        this.snapshot = null;
        this.updateButtons();
        this.message.textContent = error.message || "Waiting for Home Assistant to reconnect.";
        if (error.code === "review_closed") {
          this.done = true;
          clearInterval(this.timer);
          this.form.hidden = true;
        }
      }
    } finally {
      this.refreshing = false;
    }
  }

  renderReadings(snapshot) {
    this.snapshot = snapshot;
    const count = snapshot.readings.filter((row) => row.received).length;
    const total = snapshot.readings.length;
    this.shadowRoot.getElementById("meter").textContent = total
      ? `Meter: ${snapshot.meter}\nSensors reporting: ${count} of ${total}`
      : "No backup sensors selected. Continue to disable backup failover.";

    for (const body of Array.from(this.table.tBodies)) body.remove();
    for (const [group, label] of Object.entries(GROUPS)) {
      const rows = snapshot.readings.filter((row) => row.group === group);
      if (!rows.length) continue;
      const body = this.table.createTBody();
      const heading = element("th", label, "group");
      heading.colSpan = 4;
      heading.scope = "rowgroup";
      body.insertRow().append(heading);
      for (const row of rows) {
        const tr = body.insertRow();
        const sensor = element("td", row.entity_name || row.entity_id, "sensor");
        if (row.entity_name) sensor.append(element("small", row.entity_id));
        const report = element("td");
        const status = row.received ? "Live" : row.usable ? "Waiting for update" : row.status;
        const age = element("small", ageLabel(row.age_seconds));
        if (row.last_reported) age.title = new Date(row.last_reported).toLocaleString();
        report.append(element("span", status, `status ${row.received ? "ready" : "wait"}`), age);
        const value = row.reading == null ? "—" : [row.reading, row.unit].filter(Boolean).join(" ");
        tr.append(element("td", row.phase), sensor, element("td", value, "value"), report);
      }
    }
    this.table.hidden = !total;
    this.form.hidden = false;
    if (snapshot.ready) this.override.checked = false;
    this.updateButtons();
  }

  updateButtons() {
    const allowOverride = Boolean(this.snapshot && !this.snapshot.ready);
    this.override.parentElement.hidden = !allowOverride;
    this.submit.disabled = this.submitting || !this.snapshot
      || !(this.snapshot.ready || (allowOverride && this.override.checked));
    for (const button of this.form.querySelectorAll("[data-action]")) {
      button.disabled = this.submitting;
    }
  }

  async advance(action) {
    if (this.submitting || (action === "save" && this.submit.disabled)) return;
    this.submitting = true;
    this.updateButtons();
    try {
      await this.request({ action, override: this.override.checked });
      this.done = true;
      clearInterval(this.timer);
      this.form.hidden = true;
      this.message.textContent = "Return to the original Home Assistant tab to finish. You can close this tab.";
      window.close();
    } catch (error) {
      this.message.textContent = error.message || "Could not continue. Try again.";
    } finally {
      this.submitting = false;
      this.updateButtons();
    }
  }
}

if (!customElements.get("lahems2-meter-check-panel")) customElements.define("lahems2-meter-check-panel", MeterCheckPanel);
