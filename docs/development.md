# Development

## How changes are made

- **The documentation is the specification.** A change starts in the docs: how
  you'll use it, in the component's README (and in
  [architecture](architecture.md) when the parts change). The code follows.
  When the docs and the code disagree, the docs win.
- **Tests come with every change.** A bug fix comes with a test that fails
  without the fix; new behavior with tests, and with a scenario in
  [`features/`](../features/README.md) when a user would notice it. Tests run
  against the real thing where its behavior matters: dj's tests run a real
  MPD, the librarian's a real beets, the events' a real NATS.
- **Small commits, straight on `main`**, each with its docs, tests and code,
  and only once the whole build passes (see [Tests](#tests)).

## The dev shell

Nix provides everything: `nix develop`, or `direnv allow` once (`.envrc`).
The shell puts each component's folder on `PYTHONPATH` and provides:

- the commands: `mpd-tracker`, `airplay-tracker`, `curator`, `librarian`, `dj`,
  `telegram-bot`, `rotation-fm-events`;
- the tools they use and test with: `beet`, `mpd`, `mpc`, `flac`, `ffmpeg`,
  `nats-server`, `nats`.

## Running it locally

With MPD running and beets configured (see the
[librarian](../packages/librarian/README.md#setup)), start NATS with JetStream and
MQTT, from a configuration file such as `nats.conf`:

```
server_name: rotation-fm
jetstream { store_dir: "/home/me/.local/share/rotation-fm/nats" }  # absolute: NATS doesn't expand ~
mqtt { listen: "localhost:1883" }
```

```bash
nats-server -c nats.conf   # keep running
rotation-fm-events setup   # once: the stream that keeps the events
mpd-tracker          # keep running
dj play top-10             # regenerate a playlist and play it
dj skip                    # next album
dj queue "Some Album"      # play an album after the current one
librarian import           # import new music
librarian tidy             # after deleting or copying folders by hand
curator stats              # the albums by plays
```

For the bot, add `TELEGRAM_BOT_TOKEN` (a test bot of your own) and
`TELEGRAM_ALLOWED_USERS`, then `telegram-bot`.

### Configuration

Everything is configured through environment variables; the
[home-manager module](../modules/home-manager/README.md) sets them for the services.

| Environment variable  | Default                                    |
|-----------------------|--------------------------------------------|
| `MPD_HOST`            | `localhost` (`password@host` also works)   |
| `MPD_PORT`            | `6600`                                     |
| `PLAYLISTS_DIR`       | `~/.local/share/mpd/playlists`             |
| `ROTATION_FM_MQTT`    | `mqtt://localhost:1883`: where events are published |
| `ROTATION_FM_NATS`    | `nats://localhost:4222`: where they're read back (a user and password: see [events](../packages/events/README.md#configuration)) |
| `BEETSDIR`            | `~/.config/beets`                          |
| `LIBRARIAN_INCOMING`  | none: folders new music is copied into     |

Each component's README lists its own.

## Tests

Each component has its own `tests/`:

```bash
pytest packages/dj        # one component
pytest packages/telegram-bot -k guest
pytest features           # the whole system, as scenarios (a few minutes)
pytest features -m monthly  # the scenarios left out by default
```

The [scenarios](../features/README.md) start a fresh system for each one:
MPD with silent output, NATS, beets, every component, and the bot against a
stand-in Telegram.

What the tests share is in `rotation_fm.events.testing`: a real NATS (the
`broker` fixture), and tiny albums that really play (`album`, `track`,
`png` for covers). The albums are made with `flac` as each test needs them,
in a few milliseconds; describe new test music there, once.

Before committing, build everything the way a deployment does, tests
included:

```bash
nix flake check
```

Each component is a Nix package (`nix build .#dj`, ...) whose build runs its
tests; `nix flake check` builds them all, runs the scenarios, and evaluates
a NixOS system with the [NixOS module](../modules/nixos/README.md)
(`.#checks.x86_64-linux.nixos-module`: it checks what the module sets up,
without building or booting the system). `.#checks.x86_64-linux.share` runs
a real Samba with the share's configuration and connects to it like a Mac
would.

GitHub runs each package's tests too, on every push and pull request
([`tests.yml`](../.github/workflows/tests.yml)): the same `nix build`, for
all packages in one job, so each package's tests run once (a failure's log
lines start with the package's name), and the NixOS module's checks. The scenarios don't run there; they play music, and are meant
to run on real hardware.

## Layout

The folders are the architecture: each component is a folder with its README,
its code and its tests.

```
packages/              # one folder per component, each its own package
  curator/
    README.md          # what it does: the specification
    pyproject.toml     # the Python project: rotation-fm-curator
    package.nix        # the Nix package
    rotation_fm/curator/  # the code, in the rotation_fm namespace
    tests/
  airplay-tracker/  dj/  events/  librarian/  mpd-tracker/  telegram-bot/   # likewise
modules/
  nixos/               # the whole setup: the user, NATS, and the home-manager module
  home-manager/        # deploys it all for a user
features/              # the whole system, as scenarios
docs/                  # what no single component owns
```

Each package has its own `pyproject.toml` and `package.nix`, so changing one
rebuilds, retests and restarts only it and what depends on it.

- Python projects are named `rotation-fm-<component>` (the Nix package's
  `pname`); the code lives in the `rotation_fm` namespace. Don't add an
  `__init__.py` to `rotation_fm/`: it's a namespace package, shared by all
  of them.
- `rotation-fm` is the name wherever a machine reads one: Nix options, flake
  outputs, services.
- [`packages/events/`](../packages/events/README.md) is the code every component shares for
  publishing and reading events.
- [`modules/home-manager/`](../modules/home-manager/README.md) deploys it all; it reads MPD's
  and beets' configuration and doesn't set them.
- [`modules/nixos/`](../modules/nixos/README.md) is a thin layer over it: it makes the user,
  sets up NATS, and sets MPD's and beets' defaults for that user.

## Updating dependencies

`flake.lock` pins nixpkgs; keep it close to the one the machine runs, so the
checks catch what a new nixpkgs breaks before a deployment does:

```bash
nix flake update
nix flake check
```
