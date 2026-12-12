<p align="center">
  <img src="custom_components/defined_networking/brand/icon@2x.png" alt="" width="96" height="96">
</p>

# Defined Networking for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories/)
[![Validate](https://github.com/ajaya/ha-defined-networking/actions/workflows/validate.yml/badge.svg?branch=master)](https://github.com/ajaya/ha-defined-networking/actions/workflows/validate.yml)
[![Tests](https://github.com/ajaya/ha-defined-networking/actions/workflows/tests.yml/badge.svg?branch=master)](https://github.com/ajaya/ha-defined-networking/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/ajaya/ha-defined-networking)](https://github.com/ajaya/ha-defined-networking/releases/latest)
[![License: MIT](https://img.shields.io/github/license/ajaya/ha-defined-networking)](LICENSE)

> **Unofficial.** This project is not affiliated with, endorsed by or supported by Defined Networking, Inc.

## What it does

See your [Defined Networking](https://www.defined.net) (managed Nebula) hosts in Home Assistant. For every host
you get whether it is connected, when it last connected, its client version, and whether it needs an update. A
network map card and a ready-made dashboard show it all at a glance, with the hosts that need action at the top.

It only reads from the Defined API. It never changes anything in Defined, and it never pings or probes your hosts.

![A network map of the Home network with the host table below it](docs/images/network-view.png)

<details>
<summary>More screenshots</summary>

**Overview of every network**

![Maps of three networks side by side](docs/images/overview.png)

**"Action required only" with a search**

![The host table filtered to two hosts that need action](docs/images/action-required.png)

**When the API is rate-limiting or unreachable**

![An orange banner saying the data is 12 minutes old](docs/images/stale-banner.png)

**Dark theme**

![The network view in the dark theme](docs/images/network-view-dark.png)

</details>

All screenshots use made-up data.

## How it works

```mermaid
flowchart LR
  subgraph HA["Home Assistant"]
    C["Coordinator<br/>polls every 60 s<br/>slows down when rate-limited"]
    E["Devices and entities<br/>one per network and host"]
    W["Topology websocket<br/>(admins only)"]
    K["Network map card<br/>and dashboard"]
    C --> E
    C --> W --> K
  end
  C -- "HTTPS GET only" --> API["api.defined.net<br/>organization, networks, hosts"]
```

| A host is… | When |
|---|---|
| **Connected** | It checked in with Defined within *Stale after* minutes (default 5) and is not blocked. |
| **Action required** | It is blocked, was never enrolled, is offline, or has a client update. |

"Connected" means "the client is talking to Defined". It does not mean Home Assistant can reach the host.

## Requirements

- Home Assistant 2026.3 or later.
- A Defined Networking account.
- A Defined API key with the scopes `hosts:list` and `networks:list`.

## Install

### Home Assistant 2026.11 or later: Marketplace

HACS is built into Home Assistant as **Marketplace** from 2026.11. Don't install HACS separately: Home Assistant
removes a separate copy at startup.

1. Go to **Settings → Marketplace** (or open `/marketplace` on your Home Assistant).
2. Click **Add from link** at the top right.
3. Paste `https://github.com/ajaya/ha-defined-networking` and click **Add**.
4. Open **Defined Networking** in the list, click **Install**, then **Install** again to confirm.
5. Click **Restart Home Assistant**.

Updates then appear in **Settings → Updates**.

### Home Assistant 2026.3 to 2026.10: HACS

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ajaya&repository=ha-defined-networking&category=integration)

1. Click the button above, or in HACS open the menu (⋮) and choose **Custom repositories**.
2. Add `https://github.com/ajaya/ha-defined-networking` with the type **Integration**.
3. Search for **Defined Networking** in HACS and download it.
4. Restart Home Assistant.

### By hand

1. Download `defined_networking.zip` from the [latest release](https://github.com/ajaya/ha-defined-networking/releases/latest).
2. Unzip it into `custom_components/defined_networking` in your Home Assistant configuration folder.
3. Restart Home Assistant.

To upgrade by hand, replace the folder and restart.

## Create an API key

1. Sign in to [admin.defined.net](https://admin.defined.net).
2. Open **Settings → API keys** and create a new key.
3. Give it only the `hosts:list` and `networks:list` scopes. Both are read-only.
4. Copy the key. You will paste it into Home Assistant next.

## Add the integration

1. In Home Assistant, go to **Settings → Devices & services**.
2. Click **Add integration** and choose **Defined Networking**.
3. Paste your API key and submit.
4. Optional: click **Configure** on the new entry to pick networks or change *Stale after*.

Add one entry per Defined organization.

## Add the dashboard

The integration includes a dashboard: an overview of every network, plus one page per network with its map and
host table.

**Home Assistant 2026.5 or later**

1. Go to **Settings → Dashboards** and click **Add dashboard**.
2. Choose **Community dashboards → Defined Networking**.

**Older versions**

1. Go to **Settings → Dashboards** and add a new, empty dashboard.
2. Open it, click the pencil, then ⋮ → **Raw configuration editor**.
3. Replace everything with:

   ```yaml
   strategy:
     type: custom:defined-networking
   ```

4. Save.

## Use the card

Add a **Manual** card to any dashboard with:

```yaml
type: custom:defined-networking-card
```

That shows every network with its map and table. To show one network's map only:

```yaml
type: custom:defined-networking-card
network: Home
show_table: false
```

| Option | Default | What it does |
|---|---|---|
| `network` | all | Show only the network with this name. |
| `network_id` | — | Show only the network with this ID. Wins over `network`. |
| `show_map` | `true` | Draw the map. Lighthouses sit in the middle, hosts around them. |
| `show_table` | `true` | Show the host table. |
| `attention_only` | `false` | List only hosts that need action, with no map. |
| `show_search` | `true` | Show the search box and the **Action required only** chip. |
| `sort` | `action` (`last_seen` with `attention_only`) | First sort column: `host`, `action`, `last_seen`, `version`, `ip` or `platform`. |
| `sort_desc` | `true` for `action`, else `false` | Sort the first column in descending order. |

The table has these columns: Host, Action required, Last connected, Version, IP address, and Platform / OS.

- **Action required** shows "Blocked", "Never enrolled", "Offline" with how long (for example "Offline 3 h") or
  "Client update". It is empty when nothing is needed.
- **IP address** shows the first IPv4 address, with any IPv6 addresses below it.
- Click a column header to sort. Click again to reverse.
- Type in the search box to filter by name, IP, version, platform, OS or action. Press Escape to clear it.
- **Action required only** hides the hosts that are fine.
- The sort, search and filter stay put when the card refreshes each minute.
- With about 19 or more hosts, the map hides its labels so they do not overlap. Hover a dot or use the table.

The card is added to your dashboard resources automatically. If your dashboards use YAML mode, add it yourself:

```yaml
lovelace:
  resources:
    - url: /defined_networking/defined-networking-card.js
      type: module
```

## Entities

Each network is a device, and each host is a device linked to its network. The host device shows the platform
and OS as its model and the client version as its firmware. **Visit** opens the host in the Defined admin panel.

| Host entity | Type | Notes |
|---|---|---|
| Connected | binary sensor | See [How it works](#how-it-works). |
| Last connected | timestamp sensor | Unknown until the host first checks in. |
| Client version | sensor | The dnclient version. |
| Update available | binary sensor | Defined reports a newer client. |
| Blocked | binary sensor, diagnostic | The host is blocked in Defined. |
| IP address | sensor, diagnostic | Disabled by default. |

| Network entity | Type |
|---|---|
| Hosts | count sensor |
| Hosts connected | count sensor |
| Updates available | count sensor |

## Options

Go to **Settings → Devices & services → Defined Networking → Configure**.

| Option | Default | What it does |
|---|---|---|
| Stale after (minutes) | 5 (2–60) | A host counts as connected if it checked in within this time. |
| Networks | all | Only show hosts in these networks. Empty means all. |

If you deselect a network, its devices and entities are removed, along with any names or areas you gave them.
Selecting it again adds them back fresh.

## Rate limits and data freshness

- The integration asks the API for new data about once a minute (two requests each time).
- If the API rate-limits it, polling slows down, up to once every 15 minutes, and never sooner than the API asks.
  After three good refreshes in a row it speeds up again.
- While it waits, Home Assistant keeps the last data. Hosts do not turn offline just because data is old.
- The card shows an orange banner with the age of the data when it is rate-limited or cannot reach the API.

## Troubleshooting

**The card says "Unauthorized" or stays empty.**
The card's data includes every host's IP address, so only Home Assistant administrators can see it. Sign in as an
administrator.

**"Custom element doesn't exist: defined-networking-card".**
Reload the page. On the mobile app, clear the app's cache. In YAML mode, add the resource shown in
[Use the card](#use-the-card).

**A host shows offline but works.**
The host has not checked in with Defined within *Stale after*. Raise *Stale after* in the options, or check that
the client is running on that host.

**"Invalid authentication", or Home Assistant asks you to re-authenticate.**
The key is wrong, expired, revoked or missing a scope. Create a new key, then use **Reconfigure** on the entry
(or follow the re-authenticate prompt). The new key must belong to the same organization.

**A host says "Never enrolled".**
The host exists in Defined but has never checked in. Finish enrolling it with its enrollment code, or delete it in
Defined.

**I need debug logs.** Add this to `configuration.yaml` and restart:

```yaml
logger:
  logs:
    custom_components.defined_networking: debug
```

## Diagnostics and privacy

- The integration only sends `GET` requests to `https://api.defined.net`.
- Your API key is stored in Home Assistant's `.storage` folder, like other integrations' keys.
- **Download diagnostics** on the entry removes the API key, host and network names, IP addresses and network
  ranges. The organization ID is replaced by a short hash.

## Removal

1. Go to **Settings → Devices & services → Defined Networking**, open ⋮ and choose **Delete** for each entry.
2. Remove it in Marketplace (or HACS), or delete `custom_components/defined_networking`. Restart.
3. Optional: remove the `/defined_networking/defined-networking-card.js` resource under
   **Settings → Dashboards → ⋮ → Resources**.
4. Delete the API key in admin.defined.net.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, tests and how to regenerate the screenshots, and
[SECURITY.md](SECURITY.md) to report a vulnerability.

## Disclaimer and licence

This is an unofficial community project. It is not affiliated with, endorsed by or supported by Defined
Networking, Inc.

MIT — see [LICENSE](LICENSE).
