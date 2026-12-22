import subprocess
import sys
from pathlib import Path

import pytest

from magpie import updater

SHOW_VERSION = """
import sys
from pathlib import Path
from magpie.updater import use_newest_yt_dlp
use_newest_yt_dlp(Path(sys.argv[1]))
import yt_dlp.version
print(yt_dlp.version.__version__)
"""


def add_update(folder: Path, version: str, code: str = "") -> None:
    package = folder / version / "yt_dlp"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(code)
    (package / "version.py").write_text(f"__version__ = '{version}'")


def version_in_use(folder: Path) -> str:
    command = [sys.executable, "-c", SHOW_VERSION, str(folder)]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()


def test_newest_update_is_used_and_older_ones_removed(tmp_path: Path) -> None:
    add_update(tmp_path, "9998.1.1")
    add_update(tmp_path, "9999.1.1")
    assert version_in_use(tmp_path) == "9999.1.1"
    assert [folder.name for folder in tmp_path.iterdir()] == ["9999.1.1"]


@pytest.mark.parametrize(("version", "code"), [("2000.1.1", ""), ("9999.1.1", "import missing")])
def test_bundled_version_replaces_old_or_broken_updates(
    tmp_path: Path, version: str, code: str
) -> None:
    add_update(tmp_path, version, code)
    assert version_in_use(tmp_path) not in ("", version)
    assert not list(tmp_path.iterdir())


def test_damaged_update_is_never_installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    release = {
        "releases": {"9999.1.1": []},
        "info": {"requires_python": ">=3.11", "requires_dist": ["yt-dlp-ejs==1.0"]},
        "urls": [
            {
                "packagetype": "bdist_wheel",
                "filename": "yt_dlp.whl",
                "url": "https://pypi.org/simple/yt-dlp/",
                "digests": {"sha256": "wrong"},
            }
        ],
    }

    class Response:
        content = b"damaged"

        def raise_for_status(self) -> None: ...

    monkeypatch.setattr(updater, "package_info", lambda *_: release)
    monkeypatch.setattr(updater.requests, "get", lambda *_, **__: Response())
    with pytest.raises(ValueError, match="damaged"):
        updater.download_update(tmp_path)
    assert updater.newest_update(tmp_path) is None
