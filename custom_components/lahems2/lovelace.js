// Reuse this module's ?v= query so the panels load as the same modules the sidebar uses.
const version = new URL(import.meta.url).search;
await import(`./dashboard.js${version}`);
await import(`./battery-panel.js${version}`);

class Lahems2OverviewCard extends customElements.get("lahems2-overview-panel") {}
class Lahems2BatteryCard extends customElements.get("lahems2-batteries-panel") {}

if (!customElements.get("lahems2-overview-card")) customElements.define("lahems2-overview-card", Lahems2OverviewCard);
if (!customElements.get("lahems2-battery-card")) customElements.define("lahems2-battery-card", Lahems2BatteryCard);

window.customCards ??= [];
if (!window.customCards.some((card) => card.type === "lahems2-overview-card")) window.customCards.push(
  {type: "lahems2-overview-card", name: "LAHEMS2 Overview", description: "Energy, EV, Shadow Mode or Data Status"},
  {type: "lahems2-battery-card", name: "LAHEMS2 Batteries", description: "Outlook, coordination, grid or EcoFlow"},
);
