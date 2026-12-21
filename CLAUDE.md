# smart-playlists

Album-based smart playlists for an MPD music setup. See `README.md` for the
intent, definitions and the list of playlists.

## How we work

- **Documentation is the specification.** The maintainer describes how they
  expect to interact with the system; the code is implemented to match. When
  docs and code disagree, the docs win; ask before changing documented behavior.
- If the docs are ambiguous or contradictory, ask instead of guessing.
- Keep changes small and reviewable, direct on main

## Architecture

The architecture is provided by folder structure. Each folder is self-documenting.

Decisions so far:

- Playback is recorded at the server (MPD), never in a client.
- The listening-history stores raw track events; album plays and skips are
  derived at query time from the README's definitions.

Code lives in one Python package, using a `oldaq.music` namespace, with a
module per component (for example `oldaq.music.playlist_generator`; the
component folders hold the docs and deployment files.

## Development

The dev shell is provided by Nix (`flake.nix` / `shell.nix`, loaded via direnv
`.envrc`): `nix develop` or `direnv allow`. 
