# Operations

Keeping Rotation FM running once it's [set up](setup.md): checking on it,
and what to do when something's off. The examples use `rotation-fm` as the
user that runs it; reaching another user's services takes `sudo`.

## Checking on it

```bash
systemctl status nats
```

```bash
sudo systemctl --user -M rotation-fm@ status mpd 'rotation-fm-*'
```

| Service                     | Should be                                      |
|-----------------------------|------------------------------------------------|
| `nats` (system)             | running                                        |
| `mpd`                       | running                                        |
| `rotation-fm-events`        | `active (exited)`: it made the stream, once    |
| `rotation-fm-mpd-tracker`       | running                                        |
| `rotation-fm-telegram-bot`  | running (when enabled)                         |

Their logs, since boot:

```bash
sudo journalctl _UID=$(id -u rotation-fm) _SYSTEMD_USER_UNIT=rotation-fm-mpd-tracker.service -b
```

(likewise `rotation-fm-telegram-bot.service`, `mpd.service`). Is music being
recorded? Watch the events while something plays:

```bash
nix shell nixpkgs#natscli -c nats --user rotation-fm --password "$(sudo cat /run/secrets/rotation-fm/nats-password)" sub 'rotation-fm.>'
```

## Restarting

```bash
sudo systemctl --user -M rotation-fm@ restart rotation-fm-telegram-bot
```

A rebuild restarts the services whose program changed (with home-manager's
`systemd.user.startServices`); a changed secret alone restarts nothing.

## When something's off

### The bot shows old commands or old buttons

The bot sets its commands when it starts, so it's still the old one running:

1. Did the last `nixos-rebuild switch` finish? A failed build leaves the old
   generation running. Look at the build's last lines.
2. Is the new bot running? Restart it (above), and look at its log.
3. Telegram caches the command list: close the chat and open it again, or
   restart the app.

### Nothing is counted as played

- Is the tracker running, and does its log say `connected to MPD`?
- Events published while NATS was away aren't lost: they wait in each app's
  folder and go out with the next event.

  ```bash
  sudo -iu rotation-fm find .local/share/rotation-fm -name unsent.jsonl -size +0
  ```

  A file there that keeps growing means the app can't reach NATS: its log
  says `could not record what happened`, and why (a wrong password, NATS
  down).
- An album counts as played only when heard from start to end, and as
  skipped only when another album was started while it played: see the
  [curator's definitions](../packages/curator/README.md#definitions).

### An album won't import

- `librarian pending` (or 📚 Library → ⏳ Waiting): beets couldn't place it,
  and asks. Answer there, or `librarian resolve`.
- Its folder can't be read: files copied with restrictive permissions (e.g.
  folders `0400`, without the `x` to enter them) stop beets. Make them
  readable for the `rotation-fm` user:

  ```bash
  chmod -R u+rwX,go+rX /srv/incoming/Some\ Album
  ```

- Removed after the import, as broken: the librarian checks that each album
  plays to the end. `librarian check <album>` says what it found.

### The library and the music folder don't match

After deleting or copying album folders by hand, or an album that appears
twice: `librarian tidy` (🧹 Tidy up in the bot). It asks about each folder
no album knows, and removes albums whose files are gone. See the
[librarian](../packages/librarian/README.md#tidying-up).

### No sound

- MPD plays straight to the sound card: is anything else holding it
  (PipeWire, a desktop session)? See the [home-manager
  module](../modules/home-manager/README.md#use-it).
- `dj status` says what MPD thinks it's doing; the bot's volume buttons need
  a mixer in MPD's output.

### The disk is full

A build that fails with "lack of free disk space" leaves the old system
running. Collect old generations and the garbage, then build again:

```bash
sudo nix-collect-garbage --delete-older-than 7d
```

To keep it from happening again, see [Disk space](setup.md#day-to-day), or
build on another machine.

## What to back up

| What                                  | Where (by default)                        | Why                          |
|---------------------------------------|-------------------------------------------|------------------------------|
| the music                             | the music directory                       | it's the music               |
| beets' database                       | `~rotation-fm/.config/beets/library.db`   | the matches, without redoing them |
| the events                            | `/var/lib/nats/jetstream`                 | everything listened to: the playlists come from it |
| the guests                            | `~rotation-fm/.local/share/rotation-fm/telegram-bot/guests.json` | who's let in |
| your sops file                        | your NixOS configuration                  | the secrets                  |

The playlists need no backup: the curator makes them again from the events.
Back up NATS's folder while NATS is stopped, or with
`nats stream backup ROTATION_FM <folder>`. The events and the guests are
private: keep the backup where only you can read it.
