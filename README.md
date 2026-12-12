**Unofficial:** this project is not affiliated with, endorsed by or supported by Defined Networking, Inc.

# Defined Networking for Home Assistant

A read-only Home Assistant integration that monitors the hosts in a
[Defined Networking](https://www.defined.net) (managed Nebula) organization: when each host last
connected, its client version, whether an update is available, and whether it is connected.

> Work in progress (0.1.0). Setup, entities and the network-map card arrive in later releases.

## Installation (HACS)

1. In HACS, open the menu, choose **Custom repositories**, and add
   `https://github.com/ajaya/ha-defined-networking` with category **Integration**.
2. Install **Defined Networking** and restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration → Defined Networking**.

## API key

Create an API key in the Defined Networking admin panel with only these scopes:

- `hosts:list`
- `networks:list`

The integration only ever sends `GET` requests to `https://api.defined.net`.

## Development

```bash
uv venv -p 3.14 .venv
uv pip install -p .venv -r requirements_test.txt
.venv/bin/ruff check .
.venv/bin/pytest
```

`scripts/make_brand.py` regenerates the generic brand images in
`custom_components/defined_networking/brand/`.

## Licence

MIT — see [LICENSE](LICENSE).
