import subprocess
from pathlib import Path
from threading import Event

import imageio_ffmpeg
import pytest
from PIL import ExifTags, Image
from PySide6.QtGui import QColor, QImage

from magpie.converter import TARGETS, Kind, convert, kind_of
from magpie.ffmpeg import read_details
from magpie.pictures import PictureSize, open_picture
from magpie.work import Cancelled, Failed, Progress

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


@pytest.fixture(scope="session")
def originals(tmp_path_factory: pytest.TempPathFactory) -> dict[Kind, Path]:
    folder = tmp_path_factory.mktemp("originals")
    video, song = folder / "clip.webm", folder / "song.mp3"
    picture, subtitles = folder / "picture.png", folder / "words.srt"
    transparent = QImage(33, 21, QImage.Format.Format_ARGB32)
    transparent.fill(QColor(0, 0, 0, 0))
    transparent.save(str(picture))
    subtitles.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n")
    tone = ["-f", "lavfi", "-i", "sine=duration=2"]
    pattern = ["-f", "lavfi", "-i", "testsrc=duration=2:size=161x91"]
    fast = ["-deadline", "realtime", "-cpu-used", "8"]
    run = [FFMPEG, "-loglevel", "error"]
    subprocess.run([*run, *tone, *pattern, "-i", str(subtitles), *fast, str(video)], check=True)
    cover = ["-i", str(picture), "-map", "0:a", "-map", "1:v", "-c:v", "png"]
    cover += ["-disposition:v", "attached_pic"]
    subprocess.run([*run, *tone, *cover, str(song)], check=True)
    return {
        Kind.VIDEO: video,
        Kind.MUSIC: song,
        Kind.PICTURE: picture,
        Kind.SUBTITLES: subtitles,
    }


@pytest.fixture
def copies(originals: dict[Kind, Path], tmp_path: Path) -> dict[Kind, Path]:
    return {
        kind: Path(tmp_path / file.name)
        for kind, file in originals.items()
        if (tmp_path / file.name).write_bytes(file.read_bytes())
    }


@pytest.mark.parametrize(
    ("kind", "target"), [(kind, target) for kind, targets in TARGETS.items() for target in targets]
)
def test_every_offered_format_works(copies: dict[Kind, Path], kind: Kind, target: str) -> None:
    source = copies[kind]
    before = source.read_bytes()
    result = convert(source, target, lambda _: None, Event())

    assert result.parent == source.parent
    assert result.suffix == f".{target.lower()}"
    assert result.stat().st_size > 0
    assert source.read_bytes() == before
    assert not list(source.parent.glob(".unfinished-*"))
    if kind is Kind.PICTURE:
        assert open_picture(result).size == open_picture(source).size
    elif kind is not Kind.SUBTITLES:
        assert "Stream #0:0" in read_details(result)


@pytest.mark.parametrize("target", ["M4A", "FLAC"])
def test_song_keeps_its_cover(copies: dict[Kind, Path], target: str) -> None:
    result = convert(copies[Kind.MUSIC], target, lambda _: None, Event())
    assert "attached pic" in read_details(result)


def test_transparent_picture_turns_white_in_jpg(copies: dict[Kind, Path]) -> None:
    result = convert(copies[Kind.PICTURE], "JPG", lambda _: None, Event())
    assert QImage(str(result)).pixelColor(5, 5).lightness() > 250


def test_cancel_leaves_only_the_original(copies: dict[Kind, Path]) -> None:
    folder = copies[Kind.VIDEO].parent
    before = sorted(folder.iterdir())
    cancelled = Event()
    cancelled.set()
    with pytest.raises(Cancelled):
        convert(copies[Kind.VIDEO], "MP4", lambda _: None, cancelled)
    assert sorted(folder.iterdir()) == before


def test_damaged_file_fails_clearly(tmp_path: Path) -> None:
    for name, target in (("a.mp4", "MP3"), ("a.png", "JPG")):
        damaged = tmp_path / name
        damaged.write_text("not media")
        with pytest.raises(Failed, match="."):
            convert(damaged, target, lambda _: None, Event())
    assert len(list(tmp_path.iterdir())) == 2


def test_progress_is_reported(copies: dict[Kind, Path]) -> None:
    updates: list[Progress] = []
    convert(copies[Kind.VIDEO], "MP4", updates.append, Event())
    assert updates[-1].fraction > 0.5


def test_unknown_files_are_recognised() -> None:
    assert kind_of(Path("SONG.MP3")) is Kind.MUSIC
    assert kind_of(Path("notes.docx")) is None


@pytest.mark.parametrize("extension", ["heic", "avif", "jpg"])
def test_sideways_phone_photo_comes_out_upright(tmp_path: Path, extension: str) -> None:
    photo = tmp_path / f"photo.{extension}"
    details = Image.Exif()
    details[ExifTags.Base.Orientation] = 6
    details[ExifTags.Base.Model] = "Phone"
    Image.new("RGB", (64, 32), "blue").save(photo, exif=details.tobytes())
    result = open_picture(convert(photo, "JPG", lambda _: None, Event()))
    assert result.size == (32, 64)
    assert result.getexif()[ExifTags.Base.Model] == "Phone"


@pytest.mark.parametrize("target", TARGETS[Kind.PICTURE])
def test_photo_without_details_converts(tmp_path: Path, target: str) -> None:
    photo = tmp_path / "photo.heic"
    Image.new("RGB", (64, 32), "blue").save(photo)
    assert open_picture(convert(photo, target, lambda _: None, Event())).size == (64, 32)


def test_pictures_shrink_but_never_grow(tmp_path: Path) -> None:
    photo = tmp_path / "photo.jpg"
    Image.effect_noise((800, 400), 50).convert("RGB").save(photo, quality=95)

    def save(longest_side: int, quality: int = 92) -> Path:
        size = PictureSize(longest_side, quality)
        return convert(photo, "JPG", lambda _: None, Event(), size)

    small, large = save(200), save(5000)
    assert open_picture(small).size == (200, 100)
    assert open_picture(large).size == (800, 400)
    assert save(5000, 60).stat().st_size < large.stat().st_size * 0.7


def test_video_without_subtitles_explains_itself(tmp_path: Path) -> None:
    video = tmp_path / "video.mp4"
    pattern = ["-f", "lavfi", "-i", "testsrc=duration=1:size=64x36"]
    subprocess.run([FFMPEG, "-loglevel", "error", *pattern, str(video)], check=True)
    with pytest.raises(Failed, match="no subtitles"):
        convert(video, "LRC", lambda _: None, Event())
