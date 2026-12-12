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
  setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end; }
  fire(type, event = {}) { this.listeners[type]({ preventDefault() {}, ...event }); }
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
  id, name, network_id: "n1", is_lighthouse: false, is_relay: false, is_blocked: false,
  connected: true, last_seen: new Date().toISOString(), version: "1.1.0", platform: "linux",
  os: "Ubuntu", update_available: false, device_id: `d-${id}`, ip_addresses: [], ...extra,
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
// Heading badges carry a visible name, not just an icon and a number.
const badge = dashboard.views[0].sections[0].cards[0].badges[0];
assert.deepEqual(badge, {
  type: "entity",
  entity: "sensor.c",
  name: "Connected",
  show_state: true,
  state_content: ["name", "state"],
});
assert.deepEqual(
  dashboard.views.map((view) => view.path),
  ["overview", "same", "same-2"],
);
// "Needs attention" is a live card, not tiles frozen when the dashboard was built.
assert.ok(!cards.includes('"type":"tile"'), cards);
const attentionCards = dashboard.views[1].sections
  .flatMap((section) => section.cards)
  .filter((c) => c.attention_only === true);
assert.equal(attentionCards.length, 1);
assert.equal(attentionCards[0].type, "custom:defined-networking-card");
assert.equal(attentionCards[0].network_id, "n1");
assert.equal(attentionCards[0].show_map, false);
// A network view is one full-width stack: map, then attention list, then all hosts.
const netView = dashboard.views[1];
assert.equal(netView.sections.length, 1);
assert.equal(netView.sections[0].column_span, netView.max_columns);
const stack = netView.sections[0].cards;
assert.deepEqual(
  stack.map((c) => (c.type === "heading" ? `h:${c.heading}` : c.attention_only ? "attention" : c.show_map === false ? "table" : "map")),
  ["h:Same", "map", "h:Needs attention", "attention", "h:All hosts", "table"],
);
assert.ok(stack.every((c) => c.grid_options && c.grid_options.columns === "full"));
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

const rowIds = () =>
  all(shadow).filter((n) => n.tag === "tr" && n.attrs["data-host-id"]).map((n) => n.attrs["data-host-id"]);
const hostsOnly = (...items) => ({ ...topology, hosts: items });

// attention_only: only hosts not connected or with an update, recomputed each refresh.
let current = hostsOnly(
  host("ok", "ok"),
  host("down", "down", { connected: false }),
  host("upd", "upd", { update_available: true }),
);
hass.callWS = async () => current;
const attention = new Card();
assert.throws(() => attention.setConfig({ attention_only: "yes" }), /attention_only/);
attention.setConfig({ network_id: "n1", attention_only: true });
attention.connectedCallback();
attention.hass = hass;
await flush();
assert.deepEqual(rowIds().sort(), ["down", "upd"]);
assert.ok(!all(shadow).some((n) => n.tag === "svg"), "attention_only shows no map");
current = hostsOnly(host("ok", "ok"), host("down", "down"));
await attention._refresh();
assert.deepEqual(rowIds(), []);
assert.ok(all(shadow).some((n) => n.text === "Nothing needs attention."));

// Ring labels are dropped when any two would overlap, judged from their real
// spacing: 20 hosts with 12-character names collide near 6 o'clock, so none show.
const ringLabels = () =>
  all(shadow).filter((n) => n.tag === "text").map((n) => n.text).filter((t) => t.startsWith("h"));
const lighthouse = host("lh", "lh", { is_lighthouse: true });
const named = (count, name) =>
  Array.from({ length: count }, (_, i) => host(`h${i}`, name(i)));
current = hostsOnly(lighthouse, ...named(20, (i) => `host-clearstack-${i}`));
const crowded = new Card();
crowded.setConfig({ network_id: "n1", show_table: false });
crowded.connectedCallback();
crowded.hass = hass;
await flush();
assert.deepEqual(ringLabels(), []);
assert.ok(all(shadow).some((n) => n.tag === "title" && n.text.startsWith("host-clearstack-0 ")));
// The same 20 hosts with short names fit, as do a few hosts with long names.
current = hostsOnly(lighthouse, ...named(20, (i) => `h${i}`));
await crowded._refresh();
assert.equal(ringLabels().length, 20);
current = hostsOnly(lighthouse, ...named(6, (i) => `host-clearstack-${i}`));
await crowded._refresh();
assert.equal(ringLabels().length, 6);

// A last_seen in the future (clock skew) reads like now, not "in N minutes".
const future = new Date(Date.now() + 10 * 60 * 1000).toISOString();
current = hostsOnly(host("f", "future", { last_seen: future }));
const skew = new Card();
skew.setConfig({ network_id: "n1", show_map: false });
skew.connectedCallback();
skew.hass = hass;
await flush();
const cellTexts = all(shadow).filter((n) => n.tag === "td").map((n) => n.text);
assert.ok(!cellTexts.some((t) => t.startsWith("in ")), cellTexts.join("|"));
assert.ok(cellTexts.includes("now"), cellTexts.join("|"));

// Stale topology: a banner with the age of the last good data, statuses greyed.
const lastSuccess = new Date(Date.now() - 5 * 60 * 1000).toISOString();
current = { ...hostsOnly(host("s", "s")), stale: true, last_success: lastSuccess };
await skew._refresh();
const banner = all(shadow).find((n) => n.attrs && n.attrs.class === "banner");
assert.ok(banner, "stale banner shown");
assert.equal(
  banner.text,
  "Defined Networking API unreachable — showing data from 5 minutes ago",
);
assert.ok(all(shadow).find((n) => n.tag === "ha-card").attrs.class.includes("stale-data"));
current = { ...hostsOnly(host("s", "s")), stale: false, last_success: lastSuccess };
await skew._refresh();
assert.ok(!all(shadow).some((n) => n.attrs && n.attrs.class === "banner"));

// --- Table: IP column, sorting and search ---
const minutes = (m) => new Date(Date.now() + m * 60 * 1000).toISOString();
const tableHosts = [
  host("v10", "Zeta", { version: "1.10.0", ip_addresses: ["100.64.0.10", "fd00::a"], last_seen: minutes(-30) }),
  host("v9", "alpha", { version: "1.9.2", ip_addresses: ["100.64.0.9"], last_seen: minutes(-5) }),
  host("v2", "beta 2", { version: null, ip_addresses: ["fd00::2"], last_seen: null, connected: false }),
  host("v11", "beta 10", { version: "1.2.0", ip_addresses: ["10.0.0.200"], last_seen: minutes(-60), platform: "darwin" }),
];
current = hostsOnly(...tableHosts);
const table = new Card();
assert.throws(() => table.setConfig({ sort: "colour" }), /sort/);
assert.throws(() => table.setConfig({ sort_desc: "yes" }), /sort_desc/);
assert.throws(() => table.setConfig({ show_search: 1 }), /show_search/);
table.setConfig({ network_id: "n1", show_map: false });
table.connectedCallback();
table.hass = hass;
await flush();
const ths = () => all(shadow).filter((n) => n.tag === "th");
const sortButton = (key) => all(shadow).find((n) => n.tag === "button" && n.attrs["data-sort"] === key);
const searchBox = () => all(shadow).find((n) => n.tag === "input");
const countText = () => all(shadow).find((n) => n.attrs && n.attrs.class === "count").text;

// Columns, with the IP address column; first IPv4 on top, IPv6 below in small text.
assert.deepEqual(
  ths().map((th) => th.children.find((c) => c.tag === "button").children[0].text),
  ["Host", "Last connected", "Version", "IP address", "Platform / OS"],
);
const ipCell = all(shadow).find((n) => n.tag === "tr" && n.attrs["data-host-id"] === "v10").children[3];
assert.equal(ipCell.children[0].text, "100.64.0.10");
assert.equal(ipCell.children[1].attrs.class, "ip6");
assert.equal(ipCell.children[1].text, "fd00::a");

// Default: Host ascending, natural order ("beta 2" before "beta 10").
assert.deepEqual(rowIds(), ["v9", "v2", "v11", "v10"]);
assert.equal(ths()[0].attrs["aria-sort"], "ascending");
assert.equal(ths()[1].attrs["aria-sort"], "none");
assert.equal(sortButton("host").attrs.type, "button");

// Version: numeric per part (1.2 < 1.9.2 < 1.10), missing last in both directions.
sortButton("version").fire("click");
assert.deepEqual(rowIds(), ["v11", "v9", "v10", "v2"]);
sortButton("version").fire("click");
assert.deepEqual(rowIds(), ["v10", "v9", "v11", "v2"]);
assert.equal(ths()[2].attrs["aria-sort"], "descending");
assert.ok(sortButton("version").text.includes("▼"));

// IP: numeric IPv4 octets; IPv6-only after.
sortButton("ip").fire("click");
assert.deepEqual(rowIds(), ["v11", "v9", "v10", "v2"]);

// Last connected ascending: oldest first, never enrolled last.
sortButton("last_seen").fire("click");
assert.deepEqual(rowIds(), ["v11", "v10", "v9", "v2"]);

// Search filters live across name, IPs, version and platform / OS, with a count.
assert.equal(searchBox().attrs.placeholder, "Search hosts");
assert.equal(countText(), "4 of 4 hosts");
for (const [query, ids] of [["100.64", ["v10", "v9"]], ["DARWIN", ["v11"]], ["fd00::2", ["v2"]], ["1.9", ["v9"]]]) {
  searchBox().value = query;
  searchBox().fire("input");
  assert.deepEqual(rowIds(), ids, query);
}
searchBox().value = "beta";
searchBox().fire("input");
assert.deepEqual(rowIds(), ["v11", "v2"]);
assert.equal(countText(), "2 of 4 hosts");

// Sort and search survive the minute refresh; the box keeps focus and caret.
const before = searchBox();
before.focus();
before.setSelectionRange(2, 2);
await table._refresh();
const after = searchBox();
assert.notEqual(after, before);
assert.equal(shadow.activeElement, after);
assert.equal(after.value, "beta");
assert.equal(after.selectionStart, 2);
assert.deepEqual(rowIds(), ["v11", "v2"]);
assert.equal(ths()[1].attrs["aria-sort"], "ascending");

// A focused sort button keeps focus too.
sortButton("host").focus();
table._render();
assert.equal(shadow.activeElement, sortButton("host"));

// Escape clears the search.
searchBox().fire("keydown", { key: "Escape" });
assert.equal(searchBox().value, "");
assert.equal(rowIds().length, 4);

// Config: initial sort, and no search box when show_search is false.
const configured = new Card();
configured.setConfig({ network_id: "n1", show_map: false, sort: "version", sort_desc: true, show_search: false });
configured.connectedCallback();
configured.hass = hass;
await flush();
assert.deepEqual(rowIds(), ["v10", "v9", "v11", "v2"]);
assert.equal(searchBox(), undefined);

// attention_only defaults to Last connected, oldest first, and has the IP column.
current = hostsOnly(
  host("new", "new", { connected: false, last_seen: minutes(-10) }),
  host("old", "old", { connected: false, last_seen: minutes(-90) }),
  host("never", "never", { connected: false, last_seen: null }),
  host("fine", "fine"),
);
const attentionTable = new Card();
attentionTable.setConfig({ network_id: "n1", attention_only: true });
attentionTable.connectedCallback();
attentionTable.hass = hass;
await flush();
assert.deepEqual(rowIds(), ["old", "new", "never"]);
assert.ok(ths().some((th) => th.text.includes("IP address")));

console.log("card harness: ok");
