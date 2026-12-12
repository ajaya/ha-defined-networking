/*
 * Defined Networking (unofficial) - network-map card and dashboard strategy.
 *
 * Vanilla custom elements, no build step and no external modules. Host and
 * network names are user-controlled, so every string reaches the DOM through
 * text nodes or attributes, never through markup parsing.
 */

const CARD_TYPE = "defined-networking-card";
const STRATEGY_ELEMENT = "ll-strategy-dashboard-defined-networking";
const DOCUMENTATION_URL = "https://github.com/ajaya/ha-defined-networking";
const TOPOLOGY_COMMAND = "defined_networking/topology";
const PLATFORM = "defined_networking";
const REFRESH_MS = 60 * 1000;
const SVG_NS = "http://www.w3.org/2000/svg";
// Map label geometry: gap between a ring node and its label, and the width of one
// character as a fraction of the font size (generous for proportional fonts).
const LABEL_OFFSET = 12;
const CHAR_WIDTH = 0.62;
// Clear space required between two ring labels, as a fraction of the font size.
// The width estimate is approximate, so labels closer than this count as touching.
const LABEL_GAP = 1;

// Network heading badges: entity translation_key -> visible name.
const BADGE_NAMES = {
  hosts_connected: "Connected",
  hosts_total: "Hosts",
  updates_available: "Updates",
};

const STATUS_LABELS = {
  connected: "Connected",
  stale: "Not connected recently",
  never: "Never enrolled",
  blocked: "Blocked",
};

/** Return a host's status: blocked, connected, never (enrolled) or stale. */
function hostStatus(host) {
  if (host.is_blocked) return "blocked";
  if (host.connected) return "connected";
  if (!host.last_seen) return "never";
  return "stale";
}

// Host table columns; each key is also a value of the card's `sort` option.
const COLUMNS = [
  { key: "host", label: "Host" },
  { key: "action", label: "Action required" },
  { key: "last_seen", label: "Last connected" },
  { key: "version", label: "Version" },
  { key: "ip", label: "IP address" },
  { key: "platform", label: "Platform / OS" },
];
const COLLATOR = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

/** Return "45 min", "3 h" or "2 d" for a length of time in milliseconds. */
function duration(ms) {
  const minutes = Math.max(0, Math.round(ms / 60000));
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 48 * 60) return `${Math.round(minutes / 60)} h`;
  return `${Math.round(minutes / 1440)} d`;
}

/**
 * Return what a host needs: blocked, never enrolled or offline (with for how
 * long), and a client update. weight ranks them when sorting by Action required.
 */
function actionsOf(host, now) {
  const actions = [];
  const status = hostStatus(host);
  if (status === "blocked") actions.push({ text: "Blocked", weight: 4, age: 0 });
  if (!host.last_seen) actions.push({ text: "Never enrolled", weight: 3, age: 0 });
  if (status === "stale") {
    // Absolute: a check-in stamped ahead of this browser's clock still has an age.
    const age = Math.abs(now - Date.parse(host.last_seen));
    actions.push({ text: `Offline ${duration(age)}`, weight: 2, age });
  }
  if (host.update_available) actions.push({ text: "Client update", weight: 1, age: 0 });
  return actions;
}

/** Return a host's first IPv4 overlay address, or null. */
function ipv4Of(host) {
  return (host.ip_addresses || []).find((ip) => !ip.includes(":")) || null;
}

/** Return "platform · OS" for a host, or "" when neither is known. */
function platformOf(host) {
  return [host.platform, host.os].filter(Boolean).join(" · ");
}

/** Compare two lists of numbers part by part (1.9 < 1.10; 1.2 < 1.2.1). */
function compareNumbers(a, b) {
  for (let i = 0; i < Math.max(a.length, b.length); i += 1) {
    const diff = (a[i] ?? -1) - (b[i] ?? -1);
    if (diff) return diff;
  }
  return 0;
}

/** Per column: the value to sort by (null when missing) and how to compare two. */
const SORTERS = {
  host: { value: (host) => host.name, compare: COLLATOR.compare },
  // Most serious action first when descending, then longest offline.
  action: {
    value: (host) => {
      const actions = actionsOf(host, Date.now());
      if (!actions.length) return null;
      return [Math.max(...actions.map((a) => a.weight)), Math.max(...actions.map((a) => a.age))];
    },
    compare: compareNumbers,
  },
  last_seen: {
    value: (host) => (host.last_seen ? Date.parse(host.last_seen) : null),
    compare: (a, b) => a - b,
  },
  version: {
    value: (host) =>
      host.version ? host.version.split(/[^0-9]+/).filter(Boolean).map(Number) : null,
    compare: compareNumbers,
  },
  ip: {
    value: (host) => {
      const ip = ipv4Of(host);
      return ip ? ip.split(".").map(Number) : null;
    },
    compare: compareNumbers,
  },
  platform: { value: (host) => platformOf(host) || null, compare: COLLATOR.compare },
};

/** Sort hosts by a column; missing values go last either way, ties by name. */
function sortHosts(hosts, key, desc) {
  const sorter = SORTERS[key];
  return hosts
    .map((host) => ({ host, value: sorter.value(host) }))
    .sort((a, b) => {
      if (a.value === null || b.value === null) {
        if (a.value !== b.value) return a.value === null ? 1 : -1;
      } else {
        const diff = sorter.compare(a.value, b.value);
        if (diff) return desc ? -diff : diff;
      }
      return COLLATOR.compare(a.host.name, b.host.name);
    })
    .map((entry) => entry.host);
}

/** Whether a host matches a search across name, IPs, version, platform / OS and actions. */
function matchesSearch(host, query, now) {
  if (!query) return true;
  const needle = query.toLowerCase();
  return [
    host.name,
    ...(host.ip_addresses || []),
    host.version,
    host.platform,
    host.os,
    ...actionsOf(host, now).map((action) => action.text),
  ].some((value) => value && String(value).toLowerCase().includes(needle));
}

/** Sort hosts by name, case-insensitively. */
function byName(a, b) {
  return a.name.localeCompare(b.name, undefined, { sensitivity: "base" });
}

/** Whether a host needs attention: not connected, or a client update is out. */
function needsAttention(host) {
  return !host.connected || host.update_available;
}

/**
 * Return "5 minutes ago" style text for an ISO time, or "Never".
 * A time ahead of now (clock skew) reads as now rather than "in N minutes".
 */
function relativeTime(iso, now, language) {
  if (!iso) return "Never";
  const seconds = Math.min(0, Math.round((Date.parse(iso) - now) / 1000));
  const format = new Intl.RelativeTimeFormat(language || undefined, {
    numeric: "auto",
  });
  const abs = Math.abs(seconds);
  if (abs < 60) return format.format(0, "second");
  if (abs < 3600) return format.format(Math.round(seconds / 60), "minute");
  if (abs < 86400) return format.format(Math.round(seconds / 3600), "hour");
  return format.format(Math.round(seconds / 86400), "day");
}

/**
 * Place a label beside each ring node: centred near 12 and 6 o'clock, otherwise
 * running outwards. Each placement carries its estimated bounding box.
 */
function ringLabelPlacements(names, centre, ring, fontSize) {
  const radius = ring + LABEL_OFFSET;
  return names.map((text, index) => {
    const angle = (2 * Math.PI * index) / names.length - Math.PI / 2;
    const cos = Math.cos(angle);
    const anchor = Math.abs(cos) < 0.3 ? "middle" : cos > 0 ? "start" : "end";
    const x = centre + radius * cos;
    const y = centre + radius * Math.sin(angle) + fontSize / 3;
    const width = text.length * fontSize * CHAR_WIDTH;
    const left = anchor === "start" ? x : anchor === "end" ? x - width : x - width / 2;
    return {
      text,
      anchor,
      x,
      y,
      box: { left, right: left + width, top: y - fontSize, bottom: y + fontSize * 0.25 },
    };
  });
}

/** Whether any two labels come closer than LABEL_GAP font sizes. */
function labelsOverlap(placements, fontSize) {
  const gap = LABEL_GAP * fontSize;
  for (let i = 0; i < placements.length; i += 1) {
    const a = placements[i].box;
    for (let j = i + 1; j < placements.length; j += 1) {
      const b = placements[j].box;
      if (
        a.left < b.right + gap &&
        b.left < a.right + gap &&
        a.top < b.bottom + gap &&
        b.top < a.bottom + gap
      ) {
        return true;
      }
    }
  }
  return false;
}

/** Shorten a label for the map; the full name stays in the tooltip and table. */
function shorten(text, max) {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

// The text each node was last given by setText, so unchanged text is not rewritten.
const TEXTS = new WeakMap();

/** Replace a node's content with one text node, only if the text changed. */
function setText(node, text) {
  if (TEXTS.get(node) === text) return;
  TEXTS.set(node, text);
  node.replaceChildren(document.createTextNode(text));
}

/** Make nodes a parent's children, leaving the parent alone if they already are. */
function syncChildren(parent, nodes) {
  const current = parent.children;
  if (current.length === nodes.length && nodes.every((node, i) => current[i] === node)) {
    return;
  }
  parent.replaceChildren(...nodes);
}

/** Create an HTML element with attributes and children (strings become text). */
function h(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (value !== undefined && value !== null && value !== false) {
      node.setAttribute(name, String(value));
    }
  }
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    node.append(typeof child === "string" ? document.createTextNode(child) : child);
  }
  return node;
}

/** Create an SVG element with attributes and children (strings become text). */
function s(tag, attrs = {}, children = []) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (value !== undefined && value !== null) node.setAttribute(name, String(value));
  }
  for (const child of children) {
    if (child === null || child === undefined) continue;
    node.append(typeof child === "string" ? document.createTextNode(child) : child);
  }
  return node;
}

/** Open a Home Assistant frontend path without reloading the page. */
function navigate(path) {
  window.history.pushState(null, "", path);
  window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
}

const STYLE = `
  :host { display: block; }
  ha-card { padding: 16px; }
  .network + .network { margin-top: 24px; border-top: 1px solid var(--divider-color); padding-top: 16px; }
  .title { font-size: 1.2em; font-weight: 500; color: var(--primary-text-color); margin: 0; }
  .subtitle { font-size: 0.85em; color: var(--secondary-text-color); margin: 2px 0 8px; }
  .message { color: var(--secondary-text-color); }
  .error { color: var(--error-color); }
  svg.map { display: block; width: 100%; max-width: 600px; margin: 0 auto; height: auto; }
  svg.map text { fill: var(--primary-text-color); font-family: var(--ha-font-family-body, inherit); }
  .link { stroke-width: 1.5; }
  .link.connected { stroke: var(--success-color); }
  .link.down { stroke: var(--divider-color); stroke-dasharray: 4 3; }
  .node { stroke-width: 2; }
  .node.connected { fill: var(--success-color); stroke: var(--success-color); }
  .node.stale { fill: var(--disabled-color); stroke: var(--disabled-color); }
  .node.never { fill: var(--card-background-color); stroke: var(--secondary-text-color); }
  .node.blocked { fill: var(--error-color); stroke: var(--error-color); }
  .node.relay { stroke: var(--primary-text-color); stroke-dasharray: 3 2; }
  .legend { display: flex; flex-wrap: wrap; gap: 4px 16px; justify-content: center; margin: 8px 0; font-size: 0.85em; color: var(--secondary-text-color); }
  .legend span { display: inline-flex; align-items: center; gap: 6px; }
  .dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; border: 2px solid transparent; box-sizing: border-box; flex: none; }
  .dot.connected { background: var(--success-color); border-color: var(--success-color); }
  .dot.stale { background: var(--disabled-color); border-color: var(--disabled-color); }
  .dot.never { background: var(--card-background-color); border-color: var(--secondary-text-color); }
  .dot.blocked { background: var(--error-color); border-color: var(--error-color); }
  table { width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 0.95em; }
  th { text-align: left; font-weight: 500; color: var(--secondary-text-color); padding: 6px 8px; border-bottom: 1px solid var(--divider-color); }
  td { padding: 6px 8px; border-bottom: 1px solid var(--divider-color); color: var(--primary-text-color); vertical-align: middle; }
  tr.device { cursor: pointer; }
  tr.device:hover, tr.device:focus-visible { background: var(--secondary-background-color); outline: none; }
  .name { display: inline-flex; align-items: center; gap: 8px; }
  .chip { display: inline-block; margin-left: 6px; padding: 0 6px; border-radius: 8px; font-size: 0.8em; line-height: 1.6; background: var(--secondary-background-color); color: var(--secondary-text-color); }
  .chip.update { background: var(--warning-color); color: var(--text-primary-color); }
  .muted { color: var(--secondary-text-color); }
  .ip6 { font-size: 0.8em; color: var(--secondary-text-color); word-break: break-all; }
  th button.sort { display: inline-flex; align-items: center; gap: 4px; padding: 0; border: 0; background: none; font: inherit; color: inherit; cursor: pointer; }
  th button.sort:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .arrow { font-size: 0.8em; min-width: 1em; }
  .search { display: flex; align-items: center; gap: 12px; margin-top: 8px; }
  .search input { flex: 1; min-width: 0; padding: 6px 10px; border: 1px solid var(--divider-color); border-radius: 6px; background: var(--card-background-color); color: var(--primary-text-color); font: inherit; }
  .chip.filter { border: 1px solid var(--divider-color); font: inherit; font-size: 0.85em; cursor: pointer; white-space: nowrap; }
  .chip.filter.on { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color); }
  td.action { color: var(--warning-color); }
  .count { font-size: 0.85em; color: var(--secondary-text-color); white-space: nowrap; }
  .banner { margin: 0 0 12px; padding: 8px 12px; border-radius: 8px; background: var(--warning-color); color: var(--text-primary-color); }
  .stale-data .node, .stale-data .dot, .stale-data .link { filter: grayscale(1); opacity: 0.5; }
`;

class DefinedNetworkingCard extends HTMLElement {
  static getStubConfig() {
    return { show_table: true };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._topology = null;
    this._error = null;
    this._timer = null;
    this._loading = false;
    this._connection = null;
    this._onReady = () => this._refresh();
    // Table state per network that must survive the minute re-render.
    this._defaultSort = { key: "action", desc: true };
    this._sorts = new Map();
    this._searches = new Map();
    this._actionOnly = new Map();
    // Each network's table body and hosts, for updating rows in place while typing.
    this._tables = new Map();
    // The card shell, banner and each network's section, search bar and table are
    // built once and updated in place, so live regions and the search box stay put.
    this._card = null;
    this._content = null;
    this._banner = null;
    this._sections = new Map();
  }

  setConfig(config) {
    if (!config || typeof config !== "object" || Array.isArray(config)) {
      throw new Error("Invalid configuration");
    }
    if (config.network !== undefined && typeof config.network !== "string") {
      throw new Error("network must be the name of a network");
    }
    if (config.network_id !== undefined && typeof config.network_id !== "string") {
      throw new Error("network_id must be the id of a network");
    }
    for (const key of ["show_table", "show_map", "attention_only", "sort_desc", "show_search"]) {
      if (config[key] !== undefined && typeof config[key] !== "boolean") {
        throw new Error(`${key} must be true or false`);
      }
    }
    const sortKeys = COLUMNS.map((column) => column.key);
    if (config.sort !== undefined && !sortKeys.includes(config.sort)) {
      throw new Error(`sort must be one of: ${sortKeys.join(", ")}`);
    }
    const previous = this._config;
    this._config = {
      show_table: true,
      show_map: true,
      attention_only: false,
      show_search: true,
      ...config,
    };
    // Hosts needing action come first; the attention list starts with the hosts
    // that have been away longest.
    const key = config.sort || (this._config.attention_only ? "last_seen" : "action");
    this._defaultSort = { key, desc: config.sort_desc ?? key === "action" };
    // Home Assistant calls setConfig again on many edits; keep sorts chosen by
    // clicking unless the configured sort itself changed.
    if (!previous || previous.sort !== config.sort || previous.sort_desc !== config.sort_desc) {
      this._sorts.clear();
    }
    this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this._watchConnection();
    if (first) this._refresh();
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    this._watchConnection();
    if (!this._timer) {
      this._timer = window.setInterval(() => this._tick(), REFRESH_MS);
    }
    if (this._hass) this._refresh();
  }

  disconnectedCallback() {
    if (this._timer) {
      window.clearInterval(this._timer);
      this._timer = null;
    }
    if (this._connection) {
      this._connection.removeEventListener("ready", this._onReady);
      this._connection = null;
    }
  }

  getCardSize() {
    const networks = this._networks();
    if (!networks.length) return 2;
    let size = 1;
    for (const network of networks) {
      if (this._showMap()) size += 6;
      if (this._showTable()) size += 1 + this._hostsOf(network).length / 2;
    }
    return Math.ceil(size);
  }

  /** Re-fetch the topology when Home Assistant's connection comes back. */
  _watchConnection() {
    const connection = this._hass && this._hass.connection;
    if (!this.isConnected || connection === this._connection) return;
    if (this._connection) this._connection.removeEventListener("ready", this._onReady);
    this._connection = connection || null;
    if (this._connection) this._connection.addEventListener("ready", this._onReady);
  }

  /** Move the relative times on now, whether or not the fetch that follows works. */
  _tick() {
    this._render();
    this._refresh();
  }

  async _refresh() {
    if (!this._hass || this._loading) return;
    this._loading = true;
    try {
      this._topology = await this._hass.callWS({ type: TOPOLOGY_COMMAND });
      this._error = null;
    } catch (err) {
      this._error = (err && err.message) || "Could not load the topology";
    } finally {
      this._loading = false;
    }
    this._render();
  }

  _networks() {
    if (!this._topology || !this._config) return [];
    const networks = [...this._topology.networks].sort(byName);
    if (this._config.network_id) {
      return networks.filter((network) => network.id === this._config.network_id);
    }
    if (!this._config.network) return networks;
    return networks.filter((network) => network.name === this._config.network);
  }

  /** The network's hosts; with attention_only, just those needing attention. */
  _hostsOf(network) {
    return this._topology.hosts.filter(
      (host) =>
        host.network_id === network.id && (!this._config.attention_only || needsAttention(host)),
    );
  }

  /** attention_only is a list of hosts, so it shows the table and no map. */
  _showMap() {
    return this._config.show_map && !this._config.attention_only;
  }

  _showTable() {
    return this._config.show_table || this._config.attention_only;
  }

  _render() {
    if (!this._config) return;
    // Keep keyboard focus (and the caret in a search box) on the same row or sort
    // button across re-renders; the search box itself is never replaced.
    const focused = this.shadowRoot.activeElement;
    const focusKey = focused && focused.getAttribute && focused.getAttribute("data-focus");
    const caret =
      focused && typeof focused.selectionStart === "number"
        ? [focused.selectionStart, focused.selectionEnd]
        : null;
    this._focusables = new Map();
    this._tables = new Map();
    if (!this._card) {
      this._card = h("ha-card");
      this._content = h("div", { class: "content" });
      this._card.append(this._updateBanner(false), this._content);
      this.shadowRoot.replaceChildren(h("style", {}, [STYLE]), this._card);
    }
    const stale = Boolean(this._topology && this._topology.stale && !this._error);
    if (stale) this._card.setAttribute("class", "stale-data");
    else this._card.removeAttribute("class");
    this._updateBanner(stale);

    const nodes = [];
    if (this._error) {
      nodes.push(h("p", { class: "error" }, [`Defined Networking: ${this._error}`]));
    } else if (!this._topology) {
      nodes.push(h("p", { class: "message" }, ["Loading…"]));
    } else {
      const networks = this._networks();
      if (!networks.length) {
        const text = this._config.network_id
          ? "This Defined Networking network is not available."
          : this._config.network
          ? `No Defined Networking network named “${this._config.network}”.`
          : "No Defined Networking networks.";
        nodes.push(h("p", { class: "message" }, [text]));
      }
      const shown = new Set(networks.map((network) => network.id));
      for (const id of [...this._sections.keys()]) {
        if (!shown.has(id)) this._sections.delete(id);
      }
      for (const network of networks) nodes.push(this._renderNetwork(network));
    }
    syncChildren(this._content, nodes);

    let target = focusKey && this._focusables.get(focusKey);
    if (!target && focusKey && focusKey.startsWith("row:")) {
      // The focused row was filtered out or is gone: fall back to its search box.
      target = this._focusables.get(`search:${focusKey.split(":")[1]}`);
    }
    if (target && target !== focused) {
      target.focus();
      if (caret && typeof target.setSelectionRange === "function") {
        target.setSelectionRange(caret[0], caret[1]);
      }
    }
  }

  /** Update the one stale-data banner in place; hidden while the data is fresh. */
  _updateBanner(stale) {
    if (!this._banner) this._banner = h("p", { class: "banner", role: "status" });
    if (!stale) {
      this._banner.setAttribute("hidden", "");
      setText(this._banner, "");
      return this._banner;
    }
    const lastSuccess = this._topology.last_success;
    const since = lastSuccess
      ? relativeTime(lastSuccess, Date.now(), this._language())
      : "an earlier refresh";
    const cause = this._topology.rate_limited
      ? "Rate-limited by the Defined Networking API"
      : "Defined Networking API unreachable";
    this._banner.removeAttribute("hidden");
    setText(this._banner, `${cause} — showing data from ${since}`);
    return this._banner;
  }

  _sortOf(networkId) {
    return this._sorts.get(networkId) || this._defaultSort;
  }

  /** Return a network's section, built once and updated in place. */
  _renderNetwork(network) {
    let parts = this._sections.get(network.id);
    if (!parts) {
      parts = {
        section: h("section", { class: "network" }),
        title: h("h2", { class: "title" }),
        subtitle: h("p", { class: "subtitle" }),
        map: h("div", { class: "map-slot" }),
        empty: h("p", { class: "message" }, ["Nothing needs attention."]),
      };
      this._sections.set(network.id, parts);
    }
    const hosts = this._hostsOf(network);
    const attentionOnly = this._config.attention_only;
    setText(parts.title, network.name);
    setText(
      parts.subtitle,
      attentionOnly
        ? "Hosts not connected or with a client update"
        : "Status from the Defined Networking API",
    );
    const children = [parts.title, parts.subtitle];
    if (this._showMap()) {
      parts.map.replaceChildren(this._renderMap(network, hosts), this._renderLegend(hosts));
      children.push(parts.map);
    }
    if (attentionOnly && !hosts.length) {
      children.push(parts.empty);
    } else if (this._showTable()) {
      children.push(...this._renderTable(network, hosts, parts));
    }
    syncChildren(parts.section, children);
    return parts.section;
  }

  _renderLegend(hosts) {
    const legend = h(
      "div",
      { class: "legend" },
      Object.entries(STATUS_LABELS).map(([status, label]) =>
        h("span", {}, [h("i", { class: `dot ${status}` }), label]),
      ),
    );
    // Several lighthouses share the centre, so their names go here, not on the map.
    const lighthouses = hosts.filter((host) => host.is_lighthouse).sort(byName);
    if (lighthouses.length < 2) return legend;
    return h("div", {}, [
      legend,
      h("div", { class: "legend lighthouses" }, [
        `Lighthouses: ${lighthouses.map((host) => host.name).join(", ")}`,
      ]),
    ]);
  }

  _renderMap(network, hosts) {
    const size = 320;
    const centre = size / 2;
    const ring = 105;
    const lighthouses = hosts.filter((host) => host.is_lighthouse).sort(byName);
    const others = hosts.filter((host) => !host.is_lighthouse).sort(byName);
    const fontSize = others.length > 16 ? 8 : 10;
    const maxLabel = others.length > 16 ? 12 : 16;
    // Label the ring only if no two labels would overlap at their real spacing;
    // otherwise the node tooltips and the table carry the names.
    const placements = ringLabelPlacements(
      others.map((host) => shorten(host.name, maxLabel)),
      centre,
      ring,
      fontSize,
    );
    const ringLabels = !labelsOverlap(placements, fontSize);
    // Widen the view so the longest label at 3 or 9 o'clock fits on either side.
    const longest = ringLabels
      ? Math.max(0, ...others.map((host) => shorten(host.name, maxLabel).length))
      : 0;
    const extent = Math.max(
      centre,
      Math.ceil(ring + LABEL_OFFSET + longest * fontSize * CHAR_WIDTH + 4),
    );

    const svg = s("svg", {
      class: "map",
      viewBox: `${centre - extent} 0 ${2 * extent} ${size}`,
      role: "img",
      "aria-label": `Map of ${network.name}`,
    });
    const links = s("g");
    const nodes = s("g");
    svg.append(links, nodes);

    // Lighthouses sit in the centre, on a small circle when there are several.
    const hubs = lighthouses.map((host, index) => {
      if (lighthouses.length === 1) return { host, x: centre, y: centre };
      const angle = (2 * Math.PI * index) / lighthouses.length - Math.PI / 2;
      return { host, x: centre + 24 * Math.cos(angle), y: centre + 24 * Math.sin(angle) };
    });

    others.forEach((host, index) => {
      const angle = (2 * Math.PI * index) / others.length - Math.PI / 2;
      const x = centre + ring * Math.cos(angle);
      const y = centre + ring * Math.sin(angle);
      const status = hostStatus(host);
      if (hubs.length) {
        const hub = hubs.reduce((best, candidate) =>
          Math.hypot(candidate.x - x, candidate.y - y) < Math.hypot(best.x - x, best.y - y)
            ? candidate
            : best,
        );
        links.append(
          s("line", {
            class: `link ${status === "connected" ? "connected" : "down"}`,
            x1: hub.x,
            y1: hub.y,
            x2: x,
            y2: y,
          }),
        );
      }
      nodes.append(this._node(host, x, y, 7));
      if (ringLabels) {
        const label = placements[index];
        nodes.append(
          s(
            "text",
            { x: label.x, y: label.y, "text-anchor": label.anchor, "font-size": fontSize },
            [label.text],
          ),
        );
      }
    });

    for (const hub of hubs) {
      nodes.append(this._node(hub.host, hub.x, hub.y, 11));
      if (hubs.length > 1) continue; // named in the legend instead
      nodes.append(
        s(
          "text",
          {
            x: hub.x,
            y: hub.y + 24,
            "text-anchor": "middle",
            "font-size": fontSize,
          },
          [shorten(hub.host.name, maxLabel)],
        ),
      );
    }

    if (!hosts.length) {
      svg.append(
        s("text", { x: centre, y: centre, "text-anchor": "middle", "font-size": 12 }, [
          "No hosts",
        ]),
      );
    }
    return svg;
  }

  _node(host, x, y, radius) {
    const status = hostStatus(host);
    const classes = ["node", status];
    if (host.is_relay && !host.is_lighthouse) classes.push("relay");
    const role = host.is_lighthouse ? "Lighthouse" : host.is_relay ? "Relay" : "Host";
    const lastSeen = relativeTime(host.last_seen, Date.now(), this._language());
    return s("circle", { class: classes.join(" "), cx: x, cy: y, r: radius }, [
      s("title", {}, [
        `${host.name} (${role}) – ${STATUS_LABELS[status]}, last connected ${lastSeen}`,
      ]),
    ]);
  }

  /** Return the search bar (unless hidden) and the sortable, filtered host table. */
  _renderTable(network, hosts, parts) {
    if (!parts.table) {
      parts.thead = h("thead");
      parts.body = h("tbody");
      parts.table = h("table", {}, [parts.thead, parts.body]);
    }
    parts.thead.replaceChildren(this._renderHeader(network));
    this._tables.set(network.id, { hosts, body: parts.body, parts });
    const search = this._config.show_search ? this._renderSearch(network, parts) : null;
    this._fillTable(network.id);
    return search ? [search, parts.table] : [parts.table];
  }

  /** Fill a network's table body and count from its search, filter and sort. */
  _fillTable(networkId) {
    const { hosts, body } = this._tables.get(networkId);
    const now = Date.now();
    const language = this._language();
    const query = this._searches.get(networkId) || "";
    const actionOnly = Boolean(this._actionOnly.get(networkId));
    const sort = this._sortOf(networkId);
    const shown = sortHosts(
      hosts.filter(
        (host) =>
          matchesSearch(host, query, now) && (!actionOnly || actionsOf(host, now).length),
      ),
      sort.key,
      sort.desc,
    );
    const rows = shown.map((host) => this._renderRow(host, now, language));
    if (!shown.length) {
      const text = hosts.length ? "No matching hosts" : "No hosts";
      rows.push(h("tr", {}, [h("td", { colspan: COLUMNS.length, class: "muted" }, [text])]));
    }
    body.replaceChildren(...rows);
    const { bar } = this._tables.get(networkId).parts;
    if (bar) setText(bar.count, `${shown.length} of ${hosts.length} hosts`);
  }

  /** Return the network's search bar: box, filter chip and count, built once. */
  _renderSearch(network, parts) {
    const id = network.id;
    if (!parts.bar) {
      const input = h("input", { type: "search", placeholder: "Search hosts", "data-focus": `search:${id}` });
      // Typing only refreshes the rows and the count, so the box, its caret and any
      // IME composition are left alone.
      const search = () => {
        this._searches.set(id, input.value);
        this._fillTable(id);
      };
      input.addEventListener("input", (event) => {
        if (!event.isComposing) search();
      });
      // While an IME composes, the box holds text the user has not finished; a
      // refresh must not overwrite it with the stored query.
      input.addEventListener("compositionstart", () => {
        parts.bar.composing = true;
      });
      input.addEventListener("compositionend", () => {
        parts.bar.composing = false;
        search();
      });
      input.addEventListener("keydown", (event) => {
        if (event.key !== "Escape" || !input.value) return;
        event.preventDefault();
        input.value = "";
        search();
      });
      const chip = h("button", { type: "button", "data-focus": `actiononly:${id}` }, [
        "Action required only",
      ]);
      chip.addEventListener("click", () => {
        this._actionOnly.set(id, !this._actionOnly.get(id));
        this._updateChip(parts.bar);
        this._fillTable(id);
      });
      const count = h("span", { class: "count", role: "status" });
      parts.bar = {
        id,
        input,
        chip,
        count,
        composing: false,
        element: h("div", { class: "search" }, [input, chip, count]),
      };
    }
    const { input, chip } = parts.bar;
    input.setAttribute("aria-label", `Search hosts in ${network.name}`);
    const query = this._searches.get(id) || "";
    if (!parts.bar.composing && input.value !== query) input.value = query;
    this._updateChip(parts.bar);
    this._focusables.set(`search:${id}`, input);
    this._focusables.set(`actiononly:${id}`, chip);
    return parts.bar.element;
  }

  _updateChip(bar) {
    const on = Boolean(this._actionOnly.get(bar.id));
    bar.chip.setAttribute("class", `chip filter${on ? " on" : ""}`);
    bar.chip.setAttribute("aria-pressed", String(on));
  }

  _renderHeader(network) {
    return h(
      "tr",
      {},
      COLUMNS.map(({ key, label }) => {
        const current = this._sortOf(network.id);
        const active = current.key === key;
        const focusKey = `sort:${network.id}:${key}`;
        const button = h("button", { type: "button", class: "sort", "data-sort": key, "data-focus": focusKey }, [
          label,
          h("span", { class: "arrow", "aria-hidden": "true" }, [
            active ? (current.desc ? "▼" : "▲") : "",
          ]),
        ]);
        button.addEventListener("click", () => {
          // A new column starts in its natural order: action-needing hosts first.
          this._sorts.set(network.id, {
            key,
            desc: active ? !current.desc : key === "action",
          });
          this._render();
        });
        this._focusables.set(focusKey, button);
        const sort = active ? (current.desc ? "descending" : "ascending") : "none";
        return h("th", { "aria-sort": sort }, [button]);
      }),
    );
  }

  _renderRow(host, now, language) {
    const status = hostStatus(host);
    const name = h("span", { class: "name" }, [
      h("i", { class: `dot ${status}`, title: STATUS_LABELS[status] }),
      host.name,
    ]);
    const nameCell = h("td", {}, [name]);
    if (host.is_lighthouse) nameCell.append(h("span", { class: "chip" }, ["lighthouse"]));
    else if (host.is_relay) nameCell.append(h("span", { class: "chip" }, ["relay"]));
    if (host.is_blocked) nameCell.append(h("span", { class: "chip" }, ["blocked"]));

    const versionCell = h("td", {}, [host.version || "—"]);
    if (host.update_available) {
      versionCell.append(h("span", { class: "chip update" }, ["update"]));
    }
    // First IPv4 on top; any IPv6 addresses below it in smaller text.
    const ipv4 = ipv4Of(host);
    const ipv6 = (host.ip_addresses || []).filter((ip) => ip.includes(":"));
    const ipCell = h("td", { class: ipv4 || ipv6.length ? null : "muted" }, [
      ipv4 || (ipv6.length ? null : "—"),
      ...ipv6.map((ip) => h("div", { class: "ip6" }, [ip])),
    ]);
    const platform = platformOf(host);

    const actions = actionsOf(host, now).map((action) => action.text);
    const focusKey = `row:${host.network_id}:${host.id}`;
    const row = h("tr", { "data-host-id": host.id, "data-focus": focusKey }, [
      nameCell,
      h("td", { class: "action" }, [actions.join(" · ")]),
      h(
        "td",
        { title: host.last_seen ? new Date(host.last_seen).toLocaleString(language) : null },
        [relativeTime(host.last_seen, now, language)],
      ),
      versionCell,
      ipCell,
      h("td", { class: platform ? null : "muted" }, [platform || "—"]),
    ]);
    if (host.device_id) {
      const path = `/config/devices/device/${encodeURIComponent(host.device_id)}`;
      row.classList.add("device");
      row.setAttribute("tabindex", "0");
      row.setAttribute("role", "link");
      row.addEventListener("click", () => navigate(path));
      row.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          navigate(path);
        }
      });
    }
    this._focusables.set(focusKey, row);
    return row;
  }

  _language() {
    return (this._hass && this._hass.locale && this._hass.locale.language) || undefined;
  }
}

/** Turn a network name into a view path that is unique among the views. */
function viewPath(name, used) {
  const base =
    name
      .toLowerCase()
      .normalize("NFKD")
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "network";
  let path = base;
  for (let n = 2; used.has(path); n += 1) path = `${base}-${n}`;
  used.add(path);
  return path;
}

/**
 * Prebuilt dashboard: an Overview of every network and one view per network.
 * Only built-in cards are used besides the network-map card.
 */
class DefinedNetworkingDashboardStrategy extends HTMLElement {
  static noEditor = true;

  static async generate(config, hass) {
    let topology;
    try {
      topology = await hass.callWS({ type: TOPOLOGY_COMMAND });
    } catch (err) {
      return {
        title: "Defined Networking",
        views: [
          {
            title: "Overview",
            path: "overview",
            type: "sections",
            sections: [
              {
                type: "grid",
                cards: [
                  {
                    type: "heading",
                    heading_style: "subtitle",
                    heading: `The Defined Networking integration is not loaded (${
                      (err && err.message) || "unknown error"
                    }).`,
                  },
                ],
              },
            ],
          },
        ],
      };
    }

    // device_id -> { translation_key -> entity_id } for our entities.
    const entitiesByDevice = new Map();
    for (const entity of Object.values(hass.entities || {})) {
      if (entity.platform !== PLATFORM || !entity.device_id || !entity.translation_key) continue;
      if (!entitiesByDevice.has(entity.device_id)) entitiesByDevice.set(entity.device_id, {});
      entitiesByDevice.get(entity.device_id)[entity.translation_key] = entity.entity_id;
    }
    const entityOf = (deviceId, key) =>
      (deviceId && entitiesByDevice.get(deviceId) && entitiesByDevice.get(deviceId)[key]) ||
      null;

    const heading = (network) => ({
      type: "heading",
      heading: network.name,
      heading_style: "title",
      // A bare icon and number is ambiguous, so each badge shows its name too.
      badges: Object.entries(BADGE_NAMES)
        .map(([key, name]) => ({ entity: entityOf(network.device_id, key), name }))
        .filter((badge) => badge.entity)
        .map(({ entity, name }) => ({
          type: "entity",
          entity,
          name,
          show_state: true,
          state_content: ["name", "state"],
        })),
    });
    const mapCard = (network, extra) => ({
      type: `custom:${CARD_TYPE}`,
      network: network.name,
      network_id: network.id,
      ...extra,
    });

    const networks = [...topology.networks].sort(byName);
    const used = new Set(["overview"]);

    const overview = {
      title: "Overview",
      path: "overview",
      type: "sections",
      max_columns: 2,
      sections: networks.length
        ? networks.map((network) => ({
            type: "grid",
            cards: [heading(network), mapCard(network, { show_table: false })],
          }))
        : [
            {
              type: "grid",
              cards: [
                { type: "heading", heading_style: "subtitle", heading: "No Defined Networking networks." },
              ],
            },
          ],
    };

    // One section spanning the whole view, so the map and the host table stack at
    // the same width instead of sitting side by side.
    const full = (card) => ({ ...card, grid_options: { columns: "full" } });
    const networkViews = networks.map((network) => ({
      title: network.name,
      path: viewPath(network.name, used),
      type: "sections",
      max_columns: 2,
      sections: [
        {
          type: "grid",
          column_span: 2,
          cards: [
            heading(network),
            mapCard(network, { show_table: false }),
            // One table of all hosts; its Action required column and filter replace
            // a separate attention list.
            mapCard(network, { show_map: false }),
          ].map(full),
        },
      ],
    }));

    return { title: "Defined Networking", views: [overview, ...networkViews] };
  }
}

if (!customElements.get(CARD_TYPE)) {
  customElements.define("defined-networking-card", DefinedNetworkingCard);
}
if (!customElements.get(STRATEGY_ELEMENT)) {
  customElements.define(STRATEGY_ELEMENT, DefinedNetworkingDashboardStrategy);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === CARD_TYPE)) {
  window.customCards.push({
    type: CARD_TYPE,
    name: "Defined Networking map",
    description:
      "Map and table of the hosts in your Defined Networking networks: connected, last connected and client version.",
    documentationURL: DOCUMENTATION_URL,
  });
}

window.customStrategies = window.customStrategies || [];
if (!window.customStrategies.some((strategy) => strategy.type === "defined-networking")) {
  window.customStrategies.push({
    type: "defined-networking",
    strategyType: "dashboard",
    name: "Defined Networking",
    description: "Hosts, last connected and client versions for every Defined network",
    documentationURL: DOCUMENTATION_URL,
  });
}
