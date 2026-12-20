"""Smart Playlists.

Usage:
  smart-playlists update [<name>]
  smart-playlists listen
  smart-playlists (-h | --help)
  smart-playlists --version

Options:
  -h --help     Show this screen.
  --version     Show version.

If a name is not provided, all smart playlists are updated.

Environment:
  MPD_HOST            MPD host, optionally as password@host [default: localhost]
  MPD_PORT            MPD port [default: 6600]
  SMART_PLAYLISTS_DB  Events database
                      [default: ~/.local/share/smart-playlists/events.db]
"""

import logging
import sys

from docopt import docopt

from . import __version__, database, listener, playlists, rules, server


def main(argv=None):
    args = docopt(__doc__, argv=argv, version=__version__)
    if args["listen"]:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
        logging.getLogger("mpd").setLevel(logging.WARNING)
        listener.run()
        return 0

    names = None
    if args["<name>"]:
        try:
            names = [rules.find(args["<name>"])]
        except KeyError:
            print(f"Unknown playlist: {args['<name>']}", file=sys.stderr)
            print("Available playlists:", *rules.PLAYLISTS, sep="\n  ", file=sys.stderr)
            return 1

    client = server.connect()
    result = playlists.update(client, database.connect(), names)
    for name, files in result.items():
        print(f"{name}: {len(files)} tracks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
