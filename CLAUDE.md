# Rotation FM (`rotation-fm`)

An album filtering system for an MPD music setup: it records what is listened
to and generates album playlists from it. See `README.md` for the intent, and
`playlist-generator/README.md` for the definitions and the list of playlists.

The name is `rotation-fm` wherever a machine-readable name is needed (Nix
options and flake outputs, service names). The Python namespace stays
`oldaq.music`.

## How we work

- **Documentation is the specification.** The maintainer describes how they
  expect to interact with the system; the code is implemented to match. When
  docs and code disagree, the docs win; ask before changing documented behavior.
- If the docs are ambiguous or contradictory, ask instead of guessing.
- Keep changes small and reviewable, committed directly on main.
- Spike and stabilize: the spike is over, we're stabilizing. Bug fixes come
  with a test that fails without the fix; new behavior comes with tests. Each
  component has its own `tests/`, run with `pytest <component>` in the dev
  shell and on every `nix build` (`nix flake check` runs them all). Test
  against the real thing where its behavior matters (dj's tests run a real
  MPD), not an imitation of it.
- `features/` describes the whole system in Gherkin scenarios (pytest-bdd),
  run against all components together. New behavior a user would notice gets
  a scenario there.

## Architecture

The architecture is provided by folder structure. Each folder is self-documenting.

Decisions so far:

- Playback is recorded at the server (MPD), never in a client.
- The listening-history stores raw track events; album plays and skips are
  derived at query time from the definitions in `playlist-generator/README.md`.
- Components talk through MPD, the beets library and the listening history's
  HTTP API; how the history stores events is an implementation detail.
- Playlists are written as `.m3u` files with absolute paths.
- The library (the music directory and beets' database) is data; the
  librarian is the only component that changes it. The others only read it:
  dj through MPD, the playlist generator through beets' database. dj plays,
  it doesn't import.

This is a monorepo of subsystems. Each component folder is its own Python
project (`pyproject.toml`) holding its docs and code, in the `oldaq.music`
namespace: e.g. `playlist-generator/oldaq/music/playlist_generator/`. Don't add
`__init__.py` to `oldaq/` or `oldaq/music/` (implicit namespace packages).
Each component also has a `package.nix`, exposed by the flake.
`home-manager/` holds the module that deploys everything for a user; it only
reads MPD's and beets' configuration, it doesn't set them.

## Development

The dev shell is provided by Nix (`flake.nix` / `shell.nix`, loaded via direnv
`.envrc`): `nix develop` or `direnv allow`. It puts the component folders on
`PYTHONPATH` and provides the `listening-history`, `listening-tracker`,
`smart-playlists`, `librarian`, `dj` and `telegram-bot` commands, plus `beet`, `mpd` and `mpc`.
