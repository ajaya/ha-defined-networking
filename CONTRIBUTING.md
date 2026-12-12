# Contributing

## Setup

```bash
uv venv -p 3.14 .venv
uv pip install -p .venv -r requirements_test.txt
```

The card test also needs Node.js 22 or later.

## Gate

Run before every commit; CI runs the same checks.

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest -W error -q --cov=custom_components.defined_networking --cov-fail-under=90
node --check custom_components/defined_networking/frontend/defined-networking-card.js
node tests/js/card_harness.mjs custom_components/defined_networking/frontend/defined-networking-card.js
```

## Conventions

- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`,
  `chore:`, …).
- Behaviour changes come with a test that fails first.
- The integration stays read-only (GET requests only). The card stays vanilla JavaScript and builds DOM nodes;
  never parse markup from API data.
- Releases: bump `version` in `manifest.json`, then publish a GitHub release tagged `v<version>`.
