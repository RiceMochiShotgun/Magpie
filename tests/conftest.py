import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from magpie import app
from magpie.ffmpeg import ffmpeg

FFMPEG = ffmpeg()


@pytest.fixture
def window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> app.Window:
    QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(app, "QSettings", lambda *_: settings)
    monkeypatch.setattr(app, "download_update", lambda _: False)
    window = app.Window(tmp_path)
    window.show()
    yield window
    window.close()


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None: ...


class RangedHandler(QuietHandler):
    """Sends the rest of a file when it is asked for, as real sites do."""

    pause = 0.0

    def do_GET(self) -> None:
        file, asked = Path(self.translate_path(self.path)), self.headers.get("Range")
        if not file.is_file() or not asked:
            super().do_GET()
            return
        first, _, last = asked.removeprefix("bytes=").partition("-")
        content = file.read_bytes()
        part = content[int(first) : int(last) + 1 if last else None]
        self.send_response(206)
        self.send_header("Content-Length", str(len(part)))
        end = int(first) + len(part) - 1
        self.send_header("Content-Range", f"bytes {first}-{end}/{len(content)}")
        self.end_headers()
        with suppress(ConnectionError):
            for start in range(0, len(part), 65536):
                self.wfile.write(part[start : start + 65536])
                time.sleep(self.pause)


class SlowHandler(RangedHandler):
    pause = 2


@contextmanager
def serve(root: Path, handler: type) -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(handler, directory=root))
    Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="session")
def ranged_site(site_folder: Path) -> Iterator[str]:
    with serve(site_folder, RangedHandler) as address:
        yield address


@pytest.fixture(scope="session")
def slow_site(site_folder: Path) -> Iterator[str]:
    with serve(site_folder, SlowHandler) as address:
        yield address


@pytest.fixture(scope="session")
def site(site_folder: Path) -> Iterator[str]:
    with serve(site_folder, QuietHandler) as address:
        yield address


@pytest.fixture(scope="session")
def site_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("site")
    make_media = [FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=3"]
    make_media += ["-f", "lavfi", "-i", "sine=duration=3", "-pix_fmt", "yuv420p"]
    for name in ("clip.mp4", "clip.mkv", "stream.m3u8"):
        subprocess.run([*make_media, str(root / name)], check=True)
    # One megabyte of sound that can't be compressed.
    noise = [FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i", "anoisesrc=duration=11.4"]
    subprocess.run([*noise, "-c:a", "pcm_s16le", str(root / "large.mkv")], check=True)
    (root / "one.html").write_text('<title>One</title><video src="clip.mp4"></video>')
    (root / "two.html").write_text(
        '<title>Two</title><video src="clip.mp4"></video><video src="clip.mkv"></video>'
    )
    make_cover = [FFMPEG, "-loglevel", "error", "-i", str(root / "clip.mp4"), "-frames:v", "1"]
    for name in ("cover.jpg", "cover.webp"):
        subprocess.run([*make_cover, str(root / name)], check=True)
    (root / "broken.jpg").write_bytes(b"not a picture")
    (root / "covered.html").write_text(
        '<title>Covered</title><video src="clip.mp4" poster="cover.webp"></video>'
    )
    (root / "broken.html").write_text(
        '<title>Broken cover</title><video src="clip.mp4" poster="broken.jpg"></video>'
    )
    (root / "song.vtt").write_text(
        "WEBVTT\n\n00:00.500 --> 00:01.500\nFirst line\n\n00:01.500 --> 00:02.500\nSecond line\n"
    )
    for page, subtitle_file in (("song", "song.vtt"), ("lost", "missing.vtt")):
        (root / f"{page}.html").write_text(
            f'<title>Some Artist - {page}</title><video src="clip.mp4">'
            f'<track kind="subtitles" srclang="en" src="{subtitle_file}"></video>'
        )
    (root / "plain.html").write_text("<title>Nothing here</title>")
    return root
