"""The player's picture without a cover: a record, its label saying what plays.

"Rotation FM" around the top of the label, where the music comes from around
the bottom; the album's title above the hole, the band below it. The record
is black, or colored for an album of a Top list. Drawn as SVG, turned into a
PNG with cairosvg (and the Inter font, found through fontconfig).
"""

import html
import io

import cairosvg
from PIL import Image

SIZE, C = 640, 320  # the picture's size, its center
LABEL = 132  # the label's radius
INNER = LABEL - 38  # inside the ring of text
CREAM, INK = "#f3ead8", "#151515"
TAGLINE = "what you really listen to"

# The record of an album in a Top list: (the vinyl, its grooves); the highest first.
TOPS = {"Top 10": ("#d4a017", "#f1c84b"),  # gold
        "Top 50": ("#b3202a", "#d9505a"),  # red
        "Top 250": ("#1f5fa8", "#4f8ad0")}  # blue
BLACK = ("#111111", "#2a2a2a")

TITLE_SIZES = (40, 36, 32, 28, 25, 22, 20, 18)
ARTIST_SIZES = (22, 20, 18, 16, 14)


def width(text, size, bold):
    """About how wide Inter sets the text."""
    return len(text) * size * (0.60 if bold else 0.52)


def chord(y):
    """How wide the label is inside the ring of text, at height y."""
    d = abs(C - y)
    return 0 if d >= INNER else 2 * (INNER * INNER - d * d) ** 0.5 - 12


def wrap(text, size, bold, room):
    """The words in lines no wider than room."""
    rows = []
    for word in text.split():
        if rows and width(f"{rows[-1]} {word}", size, bold) <= room:
            rows[-1] += f" {word}"
        else:
            rows.append(word)
    return rows or [""]


def candidates(text, sizes, bold, top, upward):
    """(size, lines) to try, best first: the title as large as it gets, the
    band on as few lines as it gets."""
    tries = [(size, wrap(text, size, bold, chord(top + size))) for size in sizes]
    return tries if upward else sorted(tries, key=lambda t: len(t[1]))  # sorted() keeps the sizes' order


def place(text, sizes, top, bottom, bold, most, upward):
    """(size, [(baseline, line)]): the text as large as fits between heights
    top and bottom, in at most `most` lines. Upward: the last line on bottom
    (the title, above the hole); else the first line under top (the band)."""
    def baselines(size, count):
        gap = size * 1.1
        if upward:
            return [bottom - gap * (count - 1 - i) for i in range(count)]
        return [top + size + gap * i for i in range(count)]

    def room(y, size):  # a line's width, where its widest part is
        return chord(y - size * 0.7 if upward else y)

    for size, rows in candidates(text, sizes, bold, top, upward):
        ys = baselines(size, len(rows))
        if (len(rows) <= most and ys[0] - size * 0.75 >= top and ys[-1] <= bottom
                and all(width(r, size, bold) <= room(y, size) for r, y in zip(rows, ys))):
            return size, list(zip(ys, rows))
    # Too long even at the smallest size: the lines that fit, the last cut short.
    size = sizes[-1]
    rows = wrap(text, size, bold, chord(top + size))
    if len(rows) > most:
        rows = rows[:most]
        while " " in rows[-1] and width(rows[-1] + " …", size, bold) > chord(top + size):
            rows[-1] = rows[-1].rsplit(" ", 1)[0]
        rows[-1] += " …"
    return size, list(zip(baselines(size, len(rows)), rows))


def lines(text, sizes, top, bottom, bold, most, upward):
    size, rows = place(text, sizes, top, bottom, bold, most, upward)
    family, weight = ("Inter Display", 800) if bold else ("Inter", 500)
    return "".join(f'<text x="{C}" y="{y:.1f}" font-family="{family}" font-weight="{weight}" font-size="{size}" '
                   f'fill="{INK}" text-anchor="middle">{html.escape(row)}</text>' for y, row in rows)


def svg(album=None, artist=None, where=TAGLINE, top=None):
    """The record as SVG. where: the playlist playing, else the tagline;
    top: the Top list the album is in ("Top 10", ...), else None."""
    vinyl, groove = TOPS.get(top, BLACK)
    grooves = "".join(f'<circle cx="{C}" cy="{C}" r="{r}" fill="none" stroke="{groove}" stroke-width="1.2" '
                      f'stroke-opacity="0.6"/>' for r in range(LABEL + 14, 262, 7))
    upper, lower = LABEL - 30, LABEL - 12  # text above its path on top, below it at the bottom
    middle = ""
    if album:
        middle += lines(album, TITLE_SIZES, C - INNER + 14, C - 20, True, 3, True)
    if artist:
        middle += lines(artist, ARTIST_SIZES, C + 18, C + INNER - 4, False, 2, False)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}" viewBox="0 0 {SIZE} {SIZE}">
<defs>
<path id="upper" d="M {C - upper} {C} A {upper} {upper} 0 0 1 {C + upper} {C}" fill="none"/>
<path id="lower" d="M {C - lower} {C} A {lower} {lower} 0 0 0 {C + lower} {C}" fill="none"/>
<radialGradient id="sheen" cx="0.35" cy="0.3" r="0.8">
<stop offset="0" stop-color="#ffffff" stop-opacity="{0.18 if top in TOPS else 0.04}"/>
<stop offset="1" stop-color="#ffffff" stop-opacity="0"/>
</radialGradient>
</defs>
<rect width="{SIZE}" height="{SIZE}" fill="#1c1c1c"/>
<circle cx="{C}" cy="{C}" r="270" fill="{vinyl}"/>{grooves}
<circle cx="{C}" cy="{C}" r="270" fill="url(#sheen)"/>
<circle cx="{C}" cy="{C}" r="{LABEL}" fill="{CREAM}"/>
<text font-family="Inter Display" font-weight="800" font-size="22" fill="{INK}" letter-spacing="6">
<textPath href="#upper" startOffset="50%" text-anchor="middle">ROTATION FM</textPath></text>
<text font-family="Inter Display" font-weight="600" font-size="15" fill="{INK}" letter-spacing="3">
<textPath href="#lower" startOffset="50%" text-anchor="middle">{html.escape(where.upper())}</textPath></text>
{middle}
<circle cx="{C}" cy="{C}" r="7" fill="{INK}"/>
</svg>'''


def png(album=None, artist=None, where=TAGLINE, top=None):
    """The record as a PNG, for Telegram."""
    return cairosvg.svg2png(bytestring=svg(album, artist, where, top).encode())


def jpg(album=None, artist=None, where=TAGLINE, top=None):
    """The record as a JPG: what Telegram takes for a profile picture."""
    picture = io.BytesIO()
    Image.open(io.BytesIO(png(album, artist, where, top))).convert("RGB").save(picture, "JPEG", quality=90)
    return picture.getvalue()
