import re

import requests

from magpie.work import Failed

LYRICS_SITE = "https://lrclib.net/api/search"
TIMEOUT_SECONDS = 20
# Beyond this, the timing belongs to another version of the song.
LARGEST_DIFFERENCE_SECONDS = 3
VIDEO_NOTES = re.compile(
    r"\s*[(\[][^)\]]*\b(official|video|audio|lyrics?|visuali[sz]er|hd|hq|4k)\b[^)\]]*[)\]]", re.I
)
TIME = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def find_lyrics(artist: str, title: str, seconds: float) -> str:
    if not artist:
        # A title alone often matches someone else's song.
        raise Failed("Add the artist first to find lyrics.")
    song = {"artist_name": artist, "track_name": VIDEO_NOTES.sub("", title)}
    try:
        response = requests.get(LYRICS_SITE, params=song, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        timed = [match for match in response.json() if match.get("syncedLyrics")]
    except requests.RequestException as error:
        raise Failed("Can't reach the lyrics site. Try again later.") from error
    if not timed:
        raise Failed("No timed lyrics found.")

    def difference(match: dict) -> float:
        return abs((match.get("duration") or 0) - seconds)

    closest = min(timed, key=difference)
    if difference(closest) > LARGEST_DIFFERENCE_SECONDS:
        raise Failed("Only lyrics for a longer or shorter version were found.")
    return closest["syncedLyrics"]


def retime(lyrics: str, start: float, end: float, speed: float) -> str:
    """Fits lyrics to a song that was cut and played at another speed."""
    kept = []
    for line in lyrics.splitlines():
        times = [int(minutes) * 60 + float(seconds) for minutes, seconds in TIME.findall(line)]
        moved = [timestamp((time - start) / speed) for time in times if start <= time < end]
        if moved:
            kept.append("".join(moved) + TIME.sub("", line))
        elif not times:
            kept.append(line)
    return "\n".join(kept) + "\n"


def timestamp(seconds: float) -> str:
    minutes, rest = divmod(round(seconds, 2), 60)
    return f"[{int(minutes):02}:{rest:05.2f}]"
