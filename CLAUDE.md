# smart-playlists

Smart playlists built on top of a [beets](https://beets.io) music library.

## How we work

- **Documentation is the specification.** The maintainer describes how they
  expect to interact with the system (usage docs, examples); the code is
  implemented to match. When docs and code disagree, the docs win; ask before
  changing documented behavior.
- Turn documented examples into tests first, then implement.
- If the docs are ambiguous or contradictory, ask instead of guessing.
- Keep changes small and reviewable.

## Layout

- `src/oldaq/smart_playlists.py`: the module (imported as `from oldaq import smart_playlists`).
- `tests/factories.py`: factory-boy factories for beets `Item`s and `create_album()`.
- `tests/test_playlists.py`: fixtures for a temporary beets `Library` with recent and old albums.

## Development

The dev shell is provided by Nix (`flake.nix` / `shell.nix`, loaded via direnv
`.envrc`); it puts `src/` on `PYTHONPATH`.

```bash
nix develop   # or: direnv allow
pytest
```

Without Nix (Python >= 3.14):

```bash
uv venv -p 3.14 && uv pip install beets factory-boy pytest
PYTHONPATH=src .venv/bin/python -m pytest
```

Tests that only verify the factories are marked `factory_test`.
