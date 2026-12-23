# Contributing to TryAnything AI

Thanks for helping. This project is a virtual try-on platform built only on commercially usable open components.

## Before you start

- Read [`CLAUDE.md`](CLAUDE.md) (project rules) and [`docs/README.md`](docs/README.md) (architecture and decisions).
- For anything larger than a bug fix, open an issue first so we can agree on the approach. Architecture changes
  need an ADR in [`docs/adr/`](docs/adr/).

## Workflow

1. Fork the repository and create a branch from `master` (`feat/…`, `fix/…`, `docs/…`).
2. Make the change with tests. Business logic goes in `services.py`, not in views, serializers or signals.
3. Run the checks locally:
   ```bash
   make lint && make typecheck && make test
   make schema   # only if an API changed; commit docs/openapi.yaml
   ```
4. Open a pull request with a short description of what changed and how you checked it. CI must be green.

## Rules that are checked in review

- No hard-coded user-visible text, prices, limits or thresholds — they belong in the database / console.
- Never send camera frames, video or face/body landmarks from the browser to a server.
- Only models, weights and assets whose licence allows commercial use, modification and distribution; add new
  assets to the asset licence registry.
- No secrets in the repository. Credentials are entered in the console and stored encrypted.
- Scraping only for sources with an approved policy; no CAPTCHA solving, anti-bot bypass or user-agent spoofing.

## Reporting bugs

Use the bug report template and include steps to reproduce, the browser/device for try-on issues, and logs
without personal data.
