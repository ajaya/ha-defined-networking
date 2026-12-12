**Unofficial:** this project is not affiliated with, endorsed by or supported by Defined Networking, Inc.

# Defined Networking for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories/)
[![Validate](https://github.com/ajaya/ha-defined-networking/actions/workflows/validate.yml/badge.svg?branch=master)](https://github.com/ajaya/ha-defined-networking/actions/workflows/validate.yml)
[![Tests](https://github.com/ajaya/ha-defined-networking/actions/workflows/tests.yml/badge.svg?branch=master)](https://github.com/ajaya/ha-defined-networking/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/ajaya/ha-defined-networking)](https://github.com/ajaya/ha-defined-networking/releases/latest)
[![License: MIT](https://img.shields.io/github/license/ajaya/ha-defined-networking)](LICENSE)

A read-only Home Assistant integration for [Defined Networking](https://www.defined.net) (managed Nebula). It
shows every host in your organization: whether it is connected, when it last connected, its client version and
whether an update is available. It also adds a network-map card and a ready-made dashboard.

Requires Home Assistant 2026.3 or later.

## Installation

### HACS (custom repository)

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ajaya&repository=ha-defined-networking&category=integration)

1. In HACS, open the menu (⋮), choose **Custom repositories**, and add
   `https://github.com/ajaya/ha-defined-networking` with type **Integration** (or use the button above).
2. Search for **Defined Networking**, install it and restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration → Defined Networking** and enter your API key.

### Manual

1. Copy `custom_components/defined_networking` from this repository into the `custom_components` folder of your
   Home Assistant configuration directory. Each release also has a `defined_networking.zip` of that folder; unzip
   it into `custom_components/defined_networking`.
2. Restart Home Assistant.
3. Add the integration as in step 3 above.

To upgrade manually, replace the folder and restart.

## API key

In [admin.defined.net](https://admin.defined.net) go to **Settings → API keys**, create a key, and give it only
these read-only scopes:

- `hosts:list`
- `networks:list`

Add one config entry per Defined organization. If a key is revoked, Home Assistant asks you to re-authenticate;
**Reconfigure** on the entry replaces the key (it must belong to the same organization).

## Options

**Settings → Devices & services → Defined Networking → Configure**:

| Option | Default | Meaning |
|---|---|---|
| Stale after (minutes) | 5 (2–60) | A host is connected if it checked in within this many minutes. |
| Networks | all | Only show hosts in these networks. Empty means every network. |

Deselecting a network removes its devices and their entities from Home Assistant, along with any custom names or
areas you gave them; selecting it again adds them back fresh. If none of the selected networks exists any more,
nothing is shown and a warning is logged until you choose networks again.

## Devices and entities

Each network becomes a service device, and each host a device linked to its network. Host devices show the
client platform and OS as the model and the client version as the firmware; **Visit** opens the host in the
Defined admin panel. Host names may repeat across networks; devices are keyed by host ID, so that is fine.

Host entities:

| Entity | Type | Notes |
|---|---|---|
| Connected | binary sensor (connectivity) | See below. |
| Last connected | sensor (timestamp) | `metadata.lastSeenAt`; unknown until the host first checks in. |
| Client version | sensor | The dnclient version. |
| Update available | binary sensor (update) | Defined reports a newer client. |
| Blocked | binary sensor (problem), diagnostic | The host is blocked in Defined. |
| IP address | sensor, diagnostic, disabled by default | The host's Nebula IP. |

Network entities:

| Entity | Type |
|---|---|
| Hosts | sensor (count) |
| Hosts connected | sensor (count) |
| Updates available | sensor (count) |

Data refreshes about every minute (two API requests per refresh). If the API rate-limits the integration, it
keeps showing the last data, the card flags it as stale, and polling slows down (doubling, or as long as the API
asks, up to 15 minutes, never before the API's Retry-After). After three good refreshes in a row it speeds up
again. While it is backing off, a manual refresh keeps the current data instead of asking the API early. A host's
"connected" state is judged at the time its data was fetched, so kept data does not turn hosts offline.

### What "connected" means

A host is **connected** when it checked in with Defined Networking within *Stale after* minutes and is not
blocked. It comes from the host's `metadata.lastSeenAt` in the Defined API. Home Assistant does not ping or probe
hosts; all status comes from the API, so "connected" means "the client is talking to Defined", not "reachable from
Home Assistant".

## Network-map card

The card is served by the integration at `/defined_networking/defined-networking-card.js`. In storage-mode
dashboards (the default) it is added to the dashboard resources automatically. If your dashboards are in YAML
mode, add it yourself:

```yaml
lovelace:
  resources:
    - url: /defined_networking/defined-networking-card.js
      type: module
```

Every network, map and table:

```yaml
type: custom:defined-networking-card
```

One network by name, map only:

```yaml
type: custom:defined-networking-card
network: Home
show_table: false
```

| Option | Default | Meaning |
|---|---|---|
| `network` | all | Network name to show. |
| `network_id` | — | Network ID to show (wins over `network`). |
| `show_map` | `true` | Draw the map (lighthouses in the middle, hosts around them). |
| `show_table` | `true` | List the hosts (see the columns below). |
| `attention_only` | `false` | List only hosts that are not connected or have a client update (no map). |
| `show_search` | `true` | Show the search box and the "Action required only" filter above the table. |
| `sort` | `action` (`last_seen` with `attention_only`) | Initial sort column: `host`, `action`, `last_seen`, `version`, `ip` or `platform`. |
| `sort_desc` | `true` for `action`, otherwise `false` | Start with a descending sort. |

The table has the columns Host, Action required, Last connected, Version, IP address and Platform / OS.

- **Action required** says what needs doing: "Blocked", "Never enrolled", "Offline" with how long (for example
  "Offline 3 h"), and "Client update". When there are several, they are joined; the cell is empty when nothing is
  needed. By default the table lists the hosts that need action first, the most serious first, then the rest by
  name.
- **IP address** shows the host's first IPv4 overlay address, with any IPv6 addresses below it in smaller text.

Click a column header to sort by it, and click again to reverse the order. Versions sort numerically (1.9 before
1.10), IP addresses by their numbers, and hosts with no value sort last.

The search box filters rows as you type, matching host name, IP addresses, version, platform, OS and the actions,
and shows "N of M hosts". Press Escape to clear it. The **Action required only** chip next to it shows only the
hosts that need action. The sort, the search and the filter stay in place when the card refreshes each minute.

The card reads its data through an admin-only websocket command, which includes every host's overlay IP addresses,
so the card shows the map and table to Home Assistant administrators only. If the Defined API cannot be reached, the card keeps the last data, greys the statuses and
shows "Defined Networking API unreachable — showing data from …" with the age of that data ("Rate-limited by the
Defined Networking API — …" when the API is rate-limiting the integration). When host names
around the ring would overlap (in practice from about 19 hosts), the map leaves out its labels; hover a node or use
the table for names.

## Dashboard

The integration also provides a dashboard: an overview of every network plus one view per network. A network view
shows the map with one full-width table of all hosts under it.

- Home Assistant 2026.5 or later: **Settings → Dashboards → Add dashboard → Community dashboards → Defined
  Networking**.
- Older versions: create a dashboard, open the raw configuration editor and use:

  ```yaml
  strategy:
    type: custom:defined-networking
  ```

## Data and privacy

- The integration only sends `GET` requests to `https://api.defined.net`. It never changes anything in Defined.
- The API key is stored in the config entry in Home Assistant's `.storage`, like other integrations' keys.
- Diagnostics redact the key, host and network names, IP addresses, network CIDRs and the organization (its ID
  is replaced by a short hash).

## Troubleshooting

- **"Invalid authentication" when adding:** check the key and its scopes, and that it has not expired.
- **Hosts show disconnected but work:** raise *Stale after*; the client checks in regularly (about every
  minute in our observation).
- **"Custom element doesn't exist: defined-networking-card":** reload the browser (clear the cache on mobile
  apps). In YAML mode, add the resource above.
- **Logs:** add to `configuration.yaml`:

  ```yaml
  logger:
    logs:
      custom_components.defined_networking: debug
  ```

## Removal

1. **Settings → Devices & services → Defined Networking → ⋮ → Delete** for each entry.
2. Remove the integration in HACS (or delete `custom_components/defined_networking`) and restart.
3. In storage-mode dashboards, remove the `/defined_networking/defined-networking-card.js` resource under
   **Settings → Dashboards → ⋮ → Resources** if you no longer want it.
4. Delete the API key in admin.defined.net.

## Development

```bash
uv venv -p 3.14 .venv
uv pip install -p .venv -r requirements_test.txt
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest -W error -q --cov=custom_components.defined_networking --cov-fail-under=90
```

The card test needs Node.js. `scripts/make_brand.py` regenerates the generic brand images in
`custom_components/defined_networking/brand/`. See [CONTRIBUTING.md](CONTRIBUTING.md) for the full gate and
conventions, and [SECURITY.md](SECURITY.md) to report a vulnerability.

## Licence

MIT — see [LICENSE](LICENSE).
