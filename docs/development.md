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

- the commands: `listening-tracker`, `curator`, `librarian`, `dj`,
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
listening-tracker          # keep running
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
pytest packages/dj        # one component, against fakes
ROTATION_FM_TESTS=real pytest packages/dj   # ... against a real MPD and NATS
pytest packages/telegram-bot -k guest
pytest features           # the whole system, as scenarios (a few minutes)
pytest features -m monthly  # the scenarios left out by default
```

### Fakes and the real thing

The same tests run two ways:

| Run                         | Talks to                                  | Where                          |
|-----------------------------|-------------------------------------------|--------------------------------|
| `pytest packages/<x>`       | fakes: the event stream in a file, a fake MPD | your computer, GitHub      |
| `ROTATION_FM_TESTS=real`    | the real thing: NATS, MPD                 | `nix build`: every deployment, the nightlies |

The fakes make the tests fast and need no servers. The real runs check that
the fakes still behave like the real thing: when a test passes with the fake
and fails for real (a new MPD, a new NATS), the fake is out of date. Update it
to match, so both pass again.

| Package           | Fake                                                       |
|-------------------|------------------------------------------------------------|
| events            | none: it's the code that talks to NATS, so a real NATS always |
| listening-tracker | none needed: MPD's answers are plain data in its tests     |
| curator, telegram-bot, librarian | the event stream in a file (`ROTATION_FM_EVENTS_FILE`) |
| dj                | a fake MPD, and the event stream in a file                 |

beets, `flac` and `ffmpeg` aren't servers: the librarian's tests use them as
they are, both ways.

What the tests share is in `rotation_fm.events.testing`: the event stream
(the `broker` fixture: a file, or a real NATS), and tiny albums that really
play (`album`, `track`, `png` for covers). The albums are made with `flac` as
each test needs them, in a few milliseconds; describe new test music there,
once.

The [scenarios](../features/README.md) always run against the real thing:
MPD with silent output, NATS, beets, every component, and the bot against a
stand-in Telegram, a fresh system for each scenario.

### Before committing

Build everything the way a deployment does, real tests included:

```bash
nix flake check
```

Each component is a Nix package (`nix build .#dj`, ...) whose build runs its
tests against the real thing; `nix flake check` builds them all and runs the
scenarios.

### On GitHub

GitHub runs each package's tests with fakes on every push and pull request
([`tests.yml`](../.github/workflows/tests.yml)): plain Python, each package
installed with `pip`, one job per package. It installs only what's no server:
`flac` and `ffmpeg`, and `nats-server` for the events package's own tests.
Neither Nix nor the scenarios run there: building and the real thing are the
nightlies' job, on real hardware.

The Python packages it installs are pinned to nixpkgs' versions in
[`.github/constraints.txt`](../.github/constraints.txt), and so are Python
and `nats-server` in the workflow.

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
  dj/  events/  librarian/  listening-tracker/  telegram-bot/   # likewise
modules/
  home-manager/        # deploys it all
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

## Updating dependencies

`flake.lock` pins nixpkgs; keep it close to the one the machine runs, so the
checks catch what a new nixpkgs breaks before a deployment does:

```bash
nix flake update
nix flake check
```

Then bring GitHub's versions along: the ones in
[`.github/constraints.txt`](../.github/constraints.txt), Python and
`nats-server` in [`tests.yml`](../.github/workflows/tests.yml). Each package's
version in nixpkgs:

```bash
nix eval --raw nixpkgs#python3Packages.beets.version
```
