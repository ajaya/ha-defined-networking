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
  removeAttribute(name) { delete this.attrs[name]; }
  toggleAttribute(name, force) { if (force) this.attrs[name] = ""; else delete this.attrs[name]; }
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
let renderCalls = 0;
const realRender = card._render.bind(card);
card._render = () => { renderCalls += 1; realRender(); };
card._tick();
await flush();
card._tick();
assert.equal(renderCalls, 2);
card._render = realRender;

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
// No frozen tiles and no separate attention list: one host table carries it.
assert.ok(!cards.includes('"type":"tile"'), cards);
assert.ok(!cards.includes('"attention_only"'), cards);
// A network view is one full-width stack: map, then one table of all hosts.
const netView = dashboard.views[1];
assert.equal(netView.sections.length, 1);
assert.equal(netView.sections[0].column_span, netView.max_columns);
const stack = netView.sections[0].cards;
assert.deepEqual(
  stack.map((c) => (c.type === "heading" ? `h:${c.heading}` : c.attention_only ? "attention" : c.show_map === false ? "table" : "map")),
  ["h:Same", "map", "table"],
);
assert.ok(stack.every((c) => c.grid_options && c.grid_options.columns === "full"));
assert.equal(stack[2].network_id, "n1");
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
// Rate-limited data says so; the banner is one persistent live region.
current = { ...hostsOnly(host("s", "s")), stale: true, rate_limited: true, last_success: lastSuccess };
await skew._refresh();
const rateBanner = all(shadow).find((n) => n.attrs && n.attrs.class === "banner");
assert.equal(rateBanner, banner, "the banner element is reused");
assert.equal(
  rateBanner.text,
  "Rate-limited by the Defined Networking API — showing data from 5 minutes ago",
);
assert.ok(!("hidden" in rateBanner.attrs));
current = { ...hostsOnly(host("s", "s")), stale: false, last_success: lastSuccess };
await skew._refresh();
const quiet = all(shadow).find((n) => n.attrs && n.attrs.class === "banner");
assert.equal(quiet, banner);
assert.ok("hidden" in quiet.attrs, "banner hidden, not removed, when data is fresh");

// --- Table: Action required and IP columns, sorting, search and quick filter ---
const minutes = (m) => new Date(Date.now() + m * 60 * 1000).toISOString();
const tableHosts = [
  host("v10", "Zeta", { version: "1.10.0", ip_addresses: ["100.64.0.10", "fd00::a"], last_seen: minutes(-30), connected: false, update_available: true }),
  host("v9", "alpha", { version: "1.9.2", ip_addresses: ["100.64.0.9"], last_seen: minutes(-5) }),
  host("v2", "beta 2", { version: null, ip_addresses: ["fd00::2"], last_seen: null, connected: false }),
  host("v11", "beta 10", { version: "1.2.0", ip_addresses: ["10.0.0.200"], last_seen: minutes(-60), platform: "darwin" }),
  host("blk", "gamma", { version: "1.9.2", ip_addresses: ["100.64.0.2"], is_blocked: true, connected: false }),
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
const thFor = (key) => ths().find((th) => th.children[0].attrs["data-sort"] === key);
const sortButton = (key) => all(shadow).find((n) => n.tag === "button" && n.attrs["data-sort"] === key);
const searchBox = () => all(shadow).find((n) => n.tag === "input");
const actionChip = () => all(shadow).find((n) => n.tag === "button" && n.attrs.class && n.attrs.class.includes("filter"));
const countText = () => all(shadow).find((n) => n.attrs && n.attrs.class === "count").text;
const cellOf = (id, key) => {
  const index = ths().findIndex((th) => th.children[0].attrs["data-sort"] === key);
  return all(shadow).find((n) => n.tag === "tr" && n.attrs["data-host-id"] === id).children[index];
};

// Columns, with Action required after Host and the IP address column.
assert.deepEqual(
  ths().map((th) => th.children.find((c) => c.tag === "button").children[0].text),
  ["Host", "Action required", "Last connected", "Version", "IP address", "Platform / OS"],
);
assert.equal(cellOf("v10", "ip").children[0].text, "100.64.0.10");
assert.equal(cellOf("v10", "ip").children[1].attrs.class, "ip6");
assert.equal(cellOf("v10", "ip").children[1].text, "fd00::a");

// Action required: what needs doing, several joined, empty when nothing.
assert.equal(cellOf("v10", "action").text, "Offline 30 min · Client update");
assert.equal(cellOf("v2", "action").text, "Never enrolled");
assert.equal(cellOf("blk", "action").text, "Blocked");
assert.equal(cellOf("v9", "action").text, "");

// Default: hosts needing action first (blocked, never enrolled, offline), then by name.
assert.deepEqual(rowIds(), ["blk", "v2", "v10", "v9", "v11"]);
assert.equal(thFor("action").attrs["aria-sort"], "descending");
assert.equal(thFor("host").attrs["aria-sort"], "none");
assert.equal(sortButton("host").attrs.type, "button");

// Host: natural order ("beta 2" before "beta 10"); a new column starts ascending.
sortButton("host").fire("click");
assert.deepEqual(rowIds(), ["v9", "v2", "v11", "blk", "v10"]);
assert.equal(thFor("host").attrs["aria-sort"], "ascending");

// Version: numeric per part (1.2 < 1.9.2 < 1.10), missing last in both directions.
sortButton("version").fire("click");
assert.deepEqual(rowIds(), ["v11", "v9", "blk", "v10", "v2"]);
sortButton("version").fire("click");
assert.deepEqual(rowIds(), ["v10", "v9", "blk", "v11", "v2"]);
assert.equal(thFor("version").attrs["aria-sort"], "descending");
assert.ok(sortButton("version").text.includes("▼"));

// IP: numeric IPv4 octets; IPv6-only after.
sortButton("ip").fire("click");
assert.deepEqual(rowIds(), ["v11", "blk", "v9", "v10", "v2"]);

// Last connected ascending: oldest first, never enrolled last.
sortButton("last_seen").fire("click");
assert.deepEqual(rowIds(), ["v11", "v10", "v9", "blk", "v2"]);

// Search filters live across name, IPs, version, platform / OS and actions, with a count.
assert.equal(searchBox().attrs.placeholder, "Search hosts");
assert.equal(countText(), "5 of 5 hosts");
for (const [query, ids] of [["100.64.0.1", ["v10"]], ["DARWIN", ["v11"]], ["fd00::2", ["v2"]], ["never", ["v2"]]]) {
  searchBox().value = query;
  searchBox().fire("input");
  assert.deepEqual(rowIds(), ids, query);
}
searchBox().value = "beta";
searchBox().fire("input");
assert.deepEqual(rowIds(), ["v11", "v2"]);
assert.equal(countText(), "2 of 5 hosts");

// Quick filter: only hosts that need action; combines with the search.
assert.equal(actionChip().text, "Action required only");
assert.equal(actionChip().attrs["aria-pressed"], "false");
actionChip().fire("click");
assert.equal(actionChip().attrs["aria-pressed"], "true");
assert.deepEqual(rowIds(), ["v2"]);
assert.equal(countText(), "1 of 5 hosts");

// Sort, search and filter survive the minute refresh; the box keeps focus and caret.
const before = searchBox();
before.focus();
before.setSelectionRange(2, 2);
await table._refresh();
const after = searchBox();
assert.equal(after, before, "the search box is kept, not rebuilt");
assert.equal(shadow.activeElement, after);
assert.equal(after.value, "beta");
assert.equal(after.selectionStart, 2);
assert.deepEqual(rowIds(), ["v2"]);
assert.equal(actionChip().attrs["aria-pressed"], "true");
assert.equal(thFor("last_seen").attrs["aria-sort"], "ascending");
actionChip().fire("click");
assert.deepEqual(rowIds(), ["v11", "v2"]);

// A focused sort button keeps focus too.
sortButton("host").focus();
table._render();
assert.equal(shadow.activeElement, sortButton("host"));

// Escape clears the search.
searchBox().fire("keydown", { key: "Escape" });
assert.equal(searchBox().value, "");
assert.equal(rowIds().length, 5);

// Config: initial sort, and no search box or chip when show_search is false.
const configured = new Card();
configured.setConfig({ network_id: "n1", show_map: false, sort: "version", sort_desc: true, show_search: false });
configured.connectedCallback();
configured.hass = hass;
await flush();
assert.deepEqual(rowIds(), ["v10", "v9", "blk", "v11", "v2"]);
assert.equal(searchBox(), undefined);
assert.equal(actionChip(), undefined);

// --- Review fixes: in-place search, per-network sort, config, ages, focus ---
current = hostsOnly(...tableHosts);
const live = new Card();
live.setConfig({ network_id: "n1", show_map: false });
live.connectedCallback();
live.hass = hass;
await flush();
const box = searchBox();
const count = all(shadow).find((n) => n.attrs && n.attrs.class === "count");
let liveRenders = 0;
const liveRender = live._render.bind(live);
live._render = () => { liveRenders += 1; liveRender(); };

// Typing updates only the rows and the count: same input, same count, no re-render.
box.value = "beta";
box.fire("input");
assert.equal(liveRenders, 0);
assert.equal(searchBox(), box);
assert.deepEqual(rowIds().sort(), ["v11", "v2"]);
assert.equal(all(shadow).find((n) => n.attrs && n.attrs.class === "count"), count);
assert.equal(count.text, "2 of 5 hosts");

// Input during IME composition waits for compositionend.
box.value = "gam";
box.fire("input", { isComposing: true });
assert.deepEqual(rowIds().sort(), ["v11", "v2"]);
box.fire("compositionend");
assert.deepEqual(rowIds(), ["blk"]);
assert.equal(count.text, "1 of 5 hosts");

// The minute refresh keeps the card shell, banner, sections and count attached,
// and does not rewrite text that did not change.
const haCard = all(shadow).find((n) => n.tag === "ha-card");
const liveBanner = all(shadow).find((n) => n.attrs && n.attrs.class === "banner");
const section = all(shadow).find((n) => n.tag === "section");
const shellWrites = [shadow.renders, haCard.renders, section.renders, count.renders, liveBanner.renders];
await live._refresh();
assert.equal(all(shadow).find((n) => n.tag === "ha-card"), haCard);
assert.equal(all(shadow).find((n) => n.attrs && n.attrs.class === "banner"), liveBanner);
assert.equal(all(shadow).find((n) => n.tag === "section"), section);
assert.equal(all(shadow).find((n) => n.attrs && n.attrs.class === "count"), count);
assert.deepEqual(
  [shadow.renders, haCard.renders, section.renders, count.renders, liveBanner.renders],
  shellWrites,
);
assert.equal(searchBox().value, "gam");

// A refresh during IME composition leaves the half-composed text alone.
searchBox().fire("compositionstart");
searchBox().value = "gamか";
searchBox().fire("input", { isComposing: true });
await live._refresh();
assert.equal(searchBox().value, "gamか");
searchBox().value = "gam";
searchBox().fire("compositionend");
assert.equal(searchBox().value, "gam");
assert.deepEqual(rowIds(), ["blk"]);

// Focus fallback: a focused row that is filtered out hands focus to the search box.
searchBox().value = "";
searchBox().fire("input");
all(shadow).find((n) => n.tag === "tr" && n.attrs["data-host-id"] === "v10").focus();
actionChip().fire("click"); // the click itself does not move focus in the stub
assert.equal(shadow.activeElement.attrs["data-host-id"], "v10");
current = hostsOnly(...tableHosts.map((h) => (h.id === "v10" ? { ...h, connected: true, update_available: false, last_seen: minutes(0) } : h)));
await live._refresh();
assert.ok(!rowIds().includes("v10"));
assert.equal(shadow.activeElement, searchBox());

// setConfig with the same sort keeps the chosen sort; a changed sort resets it.
actionChip().fire("click");
sortButton("version").fire("click");
live.setConfig({ network_id: "n1", show_map: false });
assert.equal(thFor("version").attrs["aria-sort"], "ascending");
live.setConfig({ network_id: "n1", show_map: false, sort: "ip" });
assert.equal(thFor("ip").attrs["aria-sort"], "ascending");
assert.equal(thFor("version").attrs["aria-sort"], "none");

// Sort state is per network.
current = {
  ...topology,
  hosts: [host("p", "p-one"), host("q", "q-one", { network_id: "n2" })],
};
const both = new Card();
both.setConfig({ show_map: false });
both.connectedCallback();
both.hass = hass;
await flush();
const sectionsOf = () => all(shadow).filter((n) => n.tag === "section");
const thIn = (section, key) =>
  [...section.walk()].find((n) => n.tag === "th" && n.children[0].attrs["data-sort"] === key);
const btnIn = (section, key) =>
  [...section.walk()].find((n) => n.tag === "button" && n.attrs["data-sort"] === key);
btnIn(sectionsOf()[0], "host").fire("click");
assert.equal(thIn(sectionsOf()[0], "host").attrs["aria-sort"], "ascending");
assert.equal(thIn(sectionsOf()[1], "host").attrs["aria-sort"], "none");
assert.equal(thIn(sectionsOf()[1], "action").attrs["aria-sort"], "descending");

// Offline ages: absolute difference, rounded at the unit boundaries.
const hours = (h) => minutes(h * 60);
current = hostsOnly(
  host("m", "m", { connected: false, last_seen: minutes(-59.6) }),
  host("h48", "h48", { connected: false, last_seen: hours(-47.6) }),
  host("d2", "d2", { connected: false, last_seen: hours(-49) }),
  host("fut", "fut", { connected: false, last_seen: minutes(30) }),
  host("bn", "bn", { connected: false, last_seen: null, is_blocked: true }),
);
const ages = new Card();
ages.setConfig({ network_id: "n1", show_map: false });
ages.connectedCallback();
ages.hass = hass;
await flush();
assert.equal(cellOf("m", "action").text, "Offline 1 h");
assert.equal(cellOf("h48", "action").text, "Offline 48 h");
assert.equal(cellOf("d2", "action").text, "Offline 2 d");
assert.equal(cellOf("fut", "action").text, "Offline 30 min");
assert.equal(cellOf("bn", "action").text, "Blocked · Never enrolled");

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
