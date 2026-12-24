# Contributing

## Issues

- Search existing issues before opening a new one.
- Use the provided templates for bug reports and feature requests.

## Pull Requests

- Fork the repo and create your branch from `master`.
- Keep PRs focused — one change per PR.
- Ensure your changes don't break existing functionality.
- Update documentation if needed.

## Tests and lint

Linux, `uv` and Node 26. CI runs these, and a demo run:

```bash
npm ci --prefix node --omit=dev --ignore-scripts
uv run --locked ruff check .
node --check node/render.js
uv run --locked pytest
```

Line endings, encoding and indentation follow `.editorconfig`.

## No real values

Never commit a real address, MAC, domain or machine name, in a file or a commit message.
Use the documentation ranges (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24, 2001:db8::/32),
MACs from 00:00:5E:00:53:xx and domains such as `example.com` or `*.test`.

`tests/test_leak_guard.py` checks the files; `tests/leak_guard.py` says what it cannot see,
so read your change too. Add an exception there only for a made-up value or the project's own public address, and name its files.
