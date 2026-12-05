import "./dashboard.js";
import "./battery-panel.js";

class Lahems2OverviewCard extends customElements.get("lahems2-overview-panel") {}
class Lahems2BatteryCard extends customElements.get("lahems2-batteries-panel") {}

customElements.define("lahems2-overview-card", Lahems2OverviewCard);
customElements.define("lahems2-battery-card", Lahems2BatteryCard);

window.customCards ??= [];
window.customCards.push(
  {type: "lahems2-overview-card", name: "LAHEMS2 Overview", description: "Energy, EV, Shadow Mode or Data Status"},
  {type: "lahems2-battery-card", name: "LAHEMS2 Batteries", description: "Outlook, coordination, grid or EcoFlow"},
);
