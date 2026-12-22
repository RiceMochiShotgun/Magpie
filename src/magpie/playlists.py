import json
from dataclasses import asdict, dataclass
from pathlib import Path

from magpie.downloader import Choices, Format, Media, Quality
from magpie.files import write_safely


@dataclass(frozen=True)
class Playlist:
    url: str
    title: str
    choices: Choices


class PlaylistMemory:
    """Remembers followed playlists and which items were downloaded before."""

    def __init__(self, file: Path) -> None:
        self.file = file
        self.followed: list[Playlist] = []
        self.downloaded: set[str] = set()
        if file.exists():
            self.read()

    def read(self) -> None:
        try:
            content = json.loads(self.file.read_text(encoding="utf-8"))
            self.followed = [
                Playlist(
                    saved["url"],
                    saved["title"],
                    Choices(
                        Format(saved["choices"]["format"]),
                        Quality(saved["choices"]["quality"]),
                        saved["choices"]["subtitles"],
                    ),
                )
                for saved in content["followed"]
            ]
            self.downloaded = set(content["downloaded"])
        except (OSError, ValueError, KeyError, TypeError):
            # Kept, so that nothing is lost for good when it can't be read.
            self.file.replace(self.file.with_suffix(".damaged"))

    def write(self) -> None:
        content = {
            "followed": [asdict(playlist) for playlist in self.followed],
            "downloaded": sorted(self.downloaded),
        }
        write_safely(self.file, json.dumps(content, indent=1))

    def is_followed(self, url: str) -> bool:
        return any(playlist.url == url for playlist in self.followed)

    def follow(self, playlist: Playlist) -> None:
        self.followed.append(playlist)
        self.write()

    def stop_following(self, playlist: Playlist) -> None:
        self.followed.remove(playlist)
        self.write()

    def remember(self, key: str) -> None:
        self.downloaded.add(key)
        self.write()

    def forget_downloads(self) -> None:
        self.downloaded.clear()
        self.write()

    def new_items(self, found: list[Media]) -> list[Media]:
        return [media for media in found if media.key not in self.downloaded]
