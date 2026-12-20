"""Connecting to MPD, configured like mpc: MPD_HOST ([password@]host) and MPD_PORT."""

import os

import mpd


def connect():
    host = os.environ.get("MPD_HOST", "localhost")
    password = None
    if "@" in host and not host.startswith("@"):  # "@/path" is an abstract socket
        password, host = host.split("@", 1)
    client = mpd.MPDClient()
    client.connect(host, int(os.environ.get("MPD_PORT", "6600")))
    if password:
        client.password(password)
    return client
