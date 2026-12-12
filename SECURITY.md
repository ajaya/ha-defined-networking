# Security

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub's
[private vulnerability reporting](https://github.com/ajaya/ha-defined-networking/security/advisories/new),
not in a public issue. You will get a reply as soon as possible.

## Scope

The integration is read-only: it only sends `GET` requests to `https://api.defined.net` and never changes anything
in Defined Networking. Use an API key with only the `hosts:list` and `networks:list` scopes. The key is stored in
Home Assistant's config entry and is redacted from diagnostics. The network-map data (including host IP
addresses) is served only to Home Assistant administrators.

Only the latest release is supported.
