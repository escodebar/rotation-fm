# smart-playlists

Album-based smart playlists for an MPD music setup. See `README.md` for the
intent, definitions and the list of playlists.

## How we work

- **Documentation is the specification.** The maintainer describes how they
  expect to interact with the system; the code is implemented to match. When
  docs and code disagree, the docs win; ask before changing documented behavior.
- Turn documented examples and definitions into tests first, then implement.
- If the docs are ambiguous or contradictory, ask instead of guessing.
- Keep changes small and reviewable, on a branch.

## Architecture

| Folder       | Role                                                          |
|--------------|---------------------------------------------------------------|
| `server/`    | MPD: library, playback, stored playlists                      |
| `listener/`  | Service following MPD's player state, writing raw events      |
| `database/`  | SQLite file of raw playback events                            |
| `playlists/` | `smart-playlists update`: events + rules → MPD playlists       |
| `client/`    | Optional client config; any MPD client works                  |

Decisions so far:

- Playback is recorded at the server (MPD), never in a client.
- The database stores raw track events; album plays and skips are derived at
  query time from the README's definitions.
- SQLite, not a time-series database.

## Development

The dev shell is provided by Nix (`flake.nix` / `shell.nix`, loaded via direnv
`.envrc`): `nix develop` or `direnv allow`.
