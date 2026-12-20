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

Code lives in one Python package, `src/smart_playlists/`, with a module per
component; the component folders hold the docs and deployment files.

## Development

The dev shell is provided by Nix (`flake.nix` / `shell.nix`, loaded via direnv
`.envrc`): `nix develop` or `direnv allow`. Then `pytest`. The shell also
provides the packaged `smart-playlists` command (built from `package.nix`;
re-enter the shell to pick up code changes) and `mpd`, `mpc`, `ffmpeg`.
`nix build` builds the package and runs the test suite.

Without Nix (Python >= 3.12): install `docopt-ng python-mpd2 pytest`, then
`python -m pytest`. Tests in `tests/test_with_mpd.py` start a real MPD and need
`mpd` and `ffmpeg`; they are skipped otherwise.

Keep the listener's tracking (`Tracker`) and the album history free of I/O so
they stay unit-testable with plain data.
