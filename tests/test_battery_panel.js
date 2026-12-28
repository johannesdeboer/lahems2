const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

class TestElement {
  constructor() {
    this.children = [];
    this.style = {setProperty() {}};
  }
  attachShadow() { this.shadowRoot = new TestElement(); }
  setAttribute() {}
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  addEventListener() {}
}

const document = {
  createElement: () => new TestElement(),
  createElementNS: () => new TestElement(),
};
let BatteryPanel;
const customElements = {get: () => undefined, define: (_name, component) => { BatteryPanel = component; }};
const source = fs.readFileSync(path.join(__dirname, "../custom_components/lahems2/battery-panel.js"), "utf8");
const {pricePoints} = vm.runInNewContext(source + "\n({pricePoints});", {
  HTMLElement: TestElement, document, customElements,
});

const quarter = 15 * 60 * 1000;
const now = Date.parse("2026-12-10T12:00:00Z");
const iso = timestamp => new Date(timestamp).toISOString();

test("current and forecast prices use the same cents per kWh scale", () => {
  for (const [unit, current, forecast] of [["EUR/kWh", "0.24", -0.05], ["ct/kWh", "24", -5]]) {
    const source = {state: current, attributes: {
      unit_of_measurement: unit,
      intervals: [{start: iso(now + quarter), end: iso(now + 2 * quarter), price_per_kwh: forecast}],
    }};
    const points = pricePoints(source, [], "import_price", now, now + 2 * quarter, now);
    assert.deepEqual(Array.from(points, point => Array.from(point)), [
      [now, 24], [now + quarter, 24], [now + quarter, -5], [now + 2 * quarter, -5],
    ]);
  }
});

test("profile changes show configured batteries and prices or the Configure link", () => {
  const panel = new BatteryPanel();
  const entityId = "sensor.energy_balance";
  const label = "Home battery";
  const setProfile = batteries => {
    panel.hass = {
      language: "en",
      config: {time_zone: "UTC"},
      states: {
        [entityId]: {entity_id: entityId, attributes: {
          lahems2_view: "energy_balance", batteries, tariff_entity_ids: {import: "sensor.buy_tariff"},
        }},
        "sensor.buy_tariff": {state: "0.24", attributes: {unit_of_measurement: "EUR/kWh"}},
        "sensor.other_tariff": {state: "0.12", attributes: {unit_of_measurement: "EUR/kWh"}},
      },
    };
  };
  const labels = node => [node.textContent, ...node.children.flatMap(labels)];

  setProfile([]);
  assert.equal(panel.empty.hidden, false);
  assert.equal(panel.overviewPage.hidden, true);
  assert.equal(panel.empty.children[1].href, "/config/integrations/integration/lahems2");

  setProfile([{name: label, soc_percent: 55, soc_entity_id: "sensor.battery_charge"}]);
  assert.equal(panel.empty.hidden, true);
  assert.equal(Boolean(panel.overviewPage.hidden), false);
  assert.ok(labels(panel.metrics).includes(label));
  assert.ok(labels(panel.chartPlot).includes("Buy price"));
  assert.ok(!labels(panel.chartPlot).includes("Sell price"));

  setProfile([]);
  assert.equal(panel.empty.hidden, false);
  assert.equal(panel.overviewPage.hidden, true);
});
