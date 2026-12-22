import hashlib
import io
import shutil
import sys
from importlib import import_module
from importlib.metadata import version as installed_version
from pathlib import Path
from tempfile import mkdtemp
from typing import Any
from zipfile import ZipFile

import requests
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.version import Version

PACKAGE_INDEX = "https://pypi.org/pypi"
TIMEOUT_SECONDS = 20


def use_newest_yt_dlp(updates_folder: Path) -> None:
    """Must run before anything imports yt_dlp."""
    newest = newest_update(updates_folder)
    for outdated in updates_folder.glob("*"):
        if outdated != newest:
            shutil.rmtree(outdated, ignore_errors=True)
    if not newest:
        return

    sys.path.insert(0, str(newest))
    try:
        import_module("yt_dlp")
    except Exception:
        fall_back_to_bundled(newest)


def fall_back_to_bundled(broken_update: Path) -> None:
    sys.path.remove(str(broken_update))
    for module in [name for name in sys.modules if name.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]:
        del sys.modules[module]
    shutil.rmtree(broken_update, ignore_errors=True)


def newest_update(updates_folder: Path) -> Path | None:
    versions = [Version(folder.name) for folder in updates_folder.glob("[0-9]*")]
    if not versions or max(versions) <= Version(installed_version("yt-dlp")):
        return None
    return updates_folder / str(max(versions))


def download_update(updates_folder: Path) -> bool:
    # yt-dlp recommends its nightly releases because sites change faster than stable ones.
    latest = max(Version(release) for release in package_info("yt-dlp")["releases"])
    destination = updates_folder / str(latest)
    if latest <= Version(installed_version("yt-dlp")) or destination.exists():
        return False

    release = package_info("yt-dlp", str(latest))
    if not SpecifierSet(release["info"]["requires_python"]).contains(sys.version.split()[0]):
        return False

    updates_folder.mkdir(parents=True, exist_ok=True)
    unfinished = Path(mkdtemp(prefix="unfinished-", dir=updates_folder))
    unpack_wheel(release, unfinished)
    unpack_wheel(package_info("yt-dlp-ejs", required_ejs_version(release)), unfinished)
    unfinished.rename(destination)
    return True


def package_info(name: str, version: str = "") -> dict[str, Any]:
    address = "/".join(part for part in (PACKAGE_INDEX, name, version, "json") if part)
    response = requests.get(address, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


def required_ejs_version(release: dict[str, Any]) -> str:
    requirements = map(Requirement, release["info"]["requires_dist"])
    ejs = next(requirement for requirement in requirements if requirement.name == "yt-dlp-ejs")
    return next(iter(ejs.specifier)).version


def unpack_wheel(release: dict[str, Any], destination: Path) -> None:
    wheel = next(file for file in release["urls"] if file["packagetype"] == "bdist_wheel")
    response = requests.get(wheel["url"], timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != wheel["digests"]["sha256"]:
        raise ValueError(f"{wheel['filename']} arrived damaged")
    ZipFile(io.BytesIO(response.content)).extractall(destination)
