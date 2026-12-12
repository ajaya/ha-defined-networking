// Runs the card module against a minimal DOM stub and checks its behaviour.
// Usage: node tests/js/card_harness.mjs <path to defined-networking-card.js>
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

class Text_ {
  constructor(text) { this.text = text; }
}
class Element_ {
  constructor(tag) {
    this.tag = tag;
    this.attrs = {};
    this.children = [];
    this.listeners = {};
    this.classList = { add: (c) => { this.attrs.class = `${this.attrs.class || ""} ${c}`.trim(); } };
  }
  setAttribute(name, value) { this.attrs[name] = value; }
  getAttribute(name) { return name in this.attrs ? this.attrs[name] : null; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; this.renders = (this.renders || 0) + 1; }
  addEventListener(type, fn) { this.listeners[type] = fn; }
  removeEventListener() {}
  focus() { root(this).activeElement = this; }
  get text() { return this.children.map((c) => c.text).join(""); }
  *walk() { yield this; for (const c of this.children) if (c instanceof Element_) yield* c.walk(); }
}
let shadow;
const root = () => shadow;

globalThis.document = {
  createElement: (tag) => new Element_(tag),
  createElementNS: (_ns, tag) => new Element_(tag),
  createTextNode: (text) => new Text_(text),
};
const registry = {};
globalThis.customElements = { get: (n) => registry[n], define: (n, c) => { registry[n] = c; } };
globalThis.HTMLElement = class {
  attachShadow() { shadow = new Element_("#shadow-root"); shadow.activeElement = null; this.shadowRoot = shadow; return shadow; }
  get isConnected() { return true; }
};
globalThis.window = globalThis;
window.setInterval = () => 1;
window.clearInterval = () => {};

(0, eval)(readFileSync(process.argv[2], "utf8"));

const host = (id, name, extra = {}) => ({
  id, name, network_id: "n1", ip: null, is_lighthouse: false, is_relay: false, is_blocked: false,
  connected: true, last_seen: new Date().toISOString(), version: "1.1.0", platform: "linux",
  os: "Ubuntu", update_available: false, device_id: `d-${id}`, ...extra,
});
const LONG = "abcdefghijklmnopqrstuvwxyz";
const topology = {
  generated_at: "x",
  networks: [
    { id: "n1", name: "Same", cidrs: [], device_id: "dn1" },
    { id: "n2", name: "Same", cidrs: [], device_id: "dn2" },
  ],
  hosts: [
    host("lh1", "lh-one", { is_lighthouse: true }),
    host("lh2", "lh-two", { is_lighthouse: true }),
    host("a", `a-${LONG}`),
    host("b", `b-${LONG}`),
    host("c", "<img src=x onerror=alert(1)>", { connected: false }),
    host("d", `d-${LONG}`),
    host("z", "other-net", { network_id: "n2" }),
  ],
};
let calls = 0;
let hang = false;
const hass = {
  locale: { language: "en" },
  connection: { addEventListener() {}, removeEventListener() {} },
  callWS: async () => { calls += 1; if (hang) return new Promise(() => {}); return topology; },
  entities: {
    "sensor.c": { entity_id: "sensor.c", platform: "defined_networking", device_id: "dn1", translation_key: "hosts_connected" },
    "binary_sensor.c_conn": { entity_id: "binary_sensor.c_conn", platform: "defined_networking", device_id: "d-c", translation_key: "connected" },
  },
};
const flush = () => new Promise((resolve) => setTimeout(resolve, 5));
const all = (node) => [...node.walk()];

const Card = registry["defined-networking-card"];
const card = new Card();
assert.throws(() => card.setConfig({ network_id: 3 }), /network_id/);
card.setConfig({ network_id: "n1" });
card.connectedCallback();
card.hass = hass;
await flush();

// network_id wins over names: only n1 is shown although both are named "Same".
const sections = all(shadow).filter((n) => n.tag === "section");
assert.equal(sections.length, 1);
assert.ok(!shadow.children[1].text.includes("other-net"));

// Labels at 3 and 9 o'clock fit: ring 105 + offset 12 + 16 chars x 6 units = 213.
const svg = all(shadow).find((n) => n.tag === "svg");
const [x, , width] = svg.attrs.viewBox.split(" ").map(Number);
assert.ok(x <= 160 - 213, `viewBox starts at ${x}`);
assert.ok(x + width >= 160 + 213, `viewBox ends at ${x + width}`);

// Names reach the DOM only as text.
const texts = all(svg).filter((n) => n.tag === "text").map((n) => n.text);
assert.ok(texts.some((t) => t.startsWith("<img src=x")));
assert.ok(!all(shadow).some((n) => n.tag === "img"));

// Two lighthouses: named in the legend, not as overlapping map labels.
assert.ok(!texts.some((t) => t.startsWith("lh-")), texts.join("|"));
assert.ok(shadow.children[1].text.includes("Lighthouses: lh-one, lh-two"));

// Focus stays on the same host row across a re-render.
const rowB = all(shadow).find((n) => n.tag === "tr" && n.attrs["data-host-id"] === "b");
rowB.focus();
card._render();
const focused = shadow.activeElement;
assert.notEqual(focused, rowB);
assert.equal(focused.attrs["data-host-id"], "b");

// The interval re-renders the relative times even while a fetch hangs.
hang = true;
const renders = shadow.renders;
card._tick();
await flush();
card._tick();
assert.equal(shadow.renders, renders + 2);

// Strategy: no editor, passes network_id to the cards, exact registration.
const Strategy = registry["ll-strategy-dashboard-defined-networking"];
assert.equal(Strategy.noEditor, true);
hang = false;
const dashboard = await Strategy.generate({}, hass);
const cards = JSON.stringify(dashboard);
assert.ok(cards.includes('"network_id":"n1"') && cards.includes('"network_id":"n2"'));
assert.deepEqual(
  dashboard.views.map((view) => view.path),
  ["overview", "same", "same-2"],
);
assert.ok(cards.includes('"entity":"binary_sensor.c_conn"'));
assert.deepEqual(window.customStrategies, [
  {
    type: "defined-networking",
    strategyType: "dashboard",
    name: "Defined Networking",
    description: "Hosts, last connected and client versions for every Defined network",
    documentationURL: "https://github.com/ajaya/ha-defined-networking",
  },
]);
assert.equal(window.customCards.length, 1);
console.log("card harness: ok");
