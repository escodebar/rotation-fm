# Rotation FM (`rotation-fm`)

An album filtering system for an MPD music setup: it records what is listened
to and generates album playlists from it. See `README.md` for the intent, and
`packages/curator/README.md` for the definitions and the list of playlists.

The name is `rotation-fm` wherever a machine-readable name is needed (Nix
options and flake outputs, service names); in Python it's `rotation_fm`.

## How we work

- **Documentation is the specification.** The maintainer describes how they
  expect to interact with the system; the code is implemented to match. When
  docs and code disagree, the docs win; ask before changing documented behavior.
- If the docs are ambiguous or contradictory, ask instead of guessing.
- Keep changes small and reviewable, committed directly on main.
- Spike and stabilize: the spike is over, we're stabilizing. Bug fixes come
  with a test that fails without the fix; new behavior comes with tests. Each
  component has its own `tests/`, run with `pytest packages/<component>` in the dev
  shell and on every `nix build` (`nix flake check` runs them all). Test
  against the real thing where its behavior matters (dj's tests run a real
  MPD), not an imitation of it.
- `features/` describes the whole system in Gherkin scenarios (pytest-bdd),
  run against all components together. New behavior a user would notice gets
  a scenario there.
- GitHub Actions (`.github/workflows/tests.yml`) builds and tests each
  package on every push; not the scenarios, which run on real hardware.

## Architecture

`docs/` holds the overall documentation: `setup.md`, `architecture.md`
(who accesses what; update its diagrams when the parts change),
`development.md`, `operations.md`, `events.md` (every event in one
place; update it with a component's events), `mpd.md` and `airplay.md`.

The architecture is provided by folder structure. Each folder is self-documenting.

Decisions so far:

- Playback is recorded at the server (MPD; shairport-sync for AirPlay),
  never in a client. Only Rotation FM's applications publish events:
  shairport-sync publishes what it hears to NATS outside the stream, and the
  AirPlay tracker records it. Each tracker follows one source.
- The trackers publish raw track events; album plays and skips
  are derived when the curator reads them, from the definitions in
  `packages/curator/README.md`.
- Components talk through MPD, the beets library and the event stream.
- Playlists are written as `.m3u` files with absolute paths.
- Applications publish events (MQTT) to NATS, which keeps them all in one
  JetStream stream, only ever added to; readers replay it (`packages/events/` holds
  the shared code). No application opens another's storage. NATS runs on the
  machine like MPD; the home-manager module only makes the stream. Recording
  is optional: an application works the same when NATS can't be reached.
  Events record who acted, through what, and whether it worked; several
  applications recording the same action is fine. Comparing them is
  the analysis's job, later, not the applications'.
- The library (the music directory and beets' database) is data; the
  librarian is the only component that changes it. The others only read it:
  dj through MPD, the curator through beets' database. dj plays,
  it doesn't import.

This is a monorepo of subsystems. Each component is a folder in `packages/`
and its own Python project (`pyproject.toml`, named `rotation-fm-<component>`)
holding its docs and code, in the `rotation_fm` namespace: e.g.
`packages/curator/rotation_fm/curator/`. Don't add `__init__.py` to
`rotation_fm/` (an implicit namespace package, shared by all of them).
Each component also has a `package.nix`, exposed by the flake.
`modules/home-manager/` holds the module that deploys everything for a user; it only
reads MPD's and beets' configuration, it doesn't set them, and NATS is set
up in the NixOS configuration, not by the module. `modules/nixos/` is a thin
layer over it for the whole setup: it makes the user, sets up NATS, and
gives that user's MPD and beets their defaults.

## Development

The dev shell is provided by Nix (`flake.nix` / `shell.nix`, loaded via direnv
`.envrc`): `nix develop` or `direnv allow`. It puts the folders in `packages/` on
`PYTHONPATH` and provides the `mpd-tracker`, `airplay-tracker`, `curator`, `librarian`,
`dj`, `telegram-bot` and `rotation-fm-events` commands, plus `beet`, `mpd`,
`mpc`, `nats-server` and `nats`.
