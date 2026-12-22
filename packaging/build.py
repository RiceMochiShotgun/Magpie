"""Builds the installer for the system it runs on: uv run packaging/build.py"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QSize
from PySide6.QtGui import QImageReader

ROOT = Path(__file__).parent.parent
PACKAGING, DIST = ROOT / "packaging", ROOT / "dist"
ICON = ROOT / "src/magpie/icons/app.svg"
IS_WINDOWS = sys.platform == "win32"
PYTHON = "3.13"
APP = DIST / "app"
DEBIAN_NEEDS = (
    "libegl1, libgl1, libxkbcommon0, libdbus-1-3, libfontconfig1, libpulse0, libva2, libva-drm2, "
    "libva-x11-2, libwayland-client0, libwayland-cursor0, libwayland-egl1, libx11-xcb1, "
    "libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, "
    "libxcb-render-util0, libxcb-shape0, libxcb-sync1, libxcb-xfixes0, libxcb-xkb1, "
    "libxkbcommon-x11-0, libglib2.0-0t64 | libglib2.0-0"
)

# Qt brings far more than Magpie uses.
QT_MODULES = {
    *("Core", "Gui", "Widgets", "Multimedia", "MultimediaWidgets", "Network", "Svg", "DBus"),
    *("OpenGL", "OpenGLWidgets", "Concurrent", "XcbQpa", "WaylandClient"),
    *("WaylandEglClientHwIntegration", "WlShellIntegration", "FFmpegStub"),
    # The video player is linked to these.
    *("Quick", "Qml", "QmlModels", "QmlMeta", "QmlWorkerScript"),
}
QT_PLUGINS = {
    *("platforms", "platformthemes", "platforminputcontexts", "styles", "iconengines"),
    *("imageformats", "multimedia", "tls", "xcbglintegrations", "wayland-shell-integration"),
    *("wayland-decoration-client", "wayland-graphics-integration-client"),
}
QT_EXTRAS = ("qml", "translations", "metatypes", "libexec", "resources")
PYSIDE_EXTRAS = ("typesystems", "include", "glue", "doc", "scripts", "lib", "QtAsyncio")
PYTHON_EXTRAS = ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "site-packages/pip")


def main() -> None:
    shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir()
    version = run("uv", "version", "--short").strip()
    install_app()
    remove_extras()
    # Some libraries hold templates that aren't real Python, so problems here don't matter.
    compile_all = ("-m", "compileall", "-qq", "-j0", "--invalidation-mode", "unchecked-hash")
    subprocess.run([python(), *compile_all, APP])
    if IS_WINDOWS:
        build_windows_installer(version)
    else:
        build_debian_package(version)


def run(*command: object) -> str:
    result = subprocess.run(list(map(str, command)), cwd=ROOT, stdout=subprocess.PIPE, text=True)
    if result.returncode:
        sys.exit(f"Failed: {command}")
    return result.stdout


def python() -> Path:
    return APP / ("python.exe" if IS_WINDOWS else "bin/python3")


def install_app() -> None:
    """Puts a whole Python with Magpie in it in one folder, so nothing else is needed."""
    downloads = DIST / "python"
    run("uv", "python", "install", PYTHON, "--install-dir", downloads, "--no-bin", "--no-registry")
    # Next to the folder with the full version, uv makes a link without it.
    [folder] = downloads.glob("cpython-3.*.*")
    folder.rename(APP)
    shutil.rmtree(downloads)
    requirements = DIST / "requirements.txt"
    run("uv", "export", "-q", "--no-dev", "--no-emit-project", "-o", requirements)
    install = ("uv", "pip", "install", "--python", python(), "--break-system-packages")
    run(*install, "-r", requirements)
    run(*install, "--no-deps", ROOT)
    requirements.unlink()


def remove_extras() -> None:
    [library] = APP.glob("Lib" if IS_WINDOWS else "lib/python3*")
    pyside = library / "site-packages/PySide6"
    qt = pyside if IS_WINDOWS else pyside / "Qt"
    for parent, names in ((library, PYTHON_EXTRAS), (pyside, PYSIDE_EXTRAS), (qt, QT_EXTRAS)):
        for name in names:
            shutil.rmtree(parent / name, ignore_errors=True)
    for folder in (qt / "plugins").iterdir():
        if folder.name not in QT_PLUGINS:
            shutil.rmtree(folder)
    for file in [*pyside.iterdir(), *(qt / "lib").glob("*")]:
        module = re.match(r"(?:lib)?Qt6?([A-Z0-9]\w*)", file.name)
        is_unused = module and module[1] not in QT_MODULES
        is_tool = file.suffix in (".exe", ".pyi", ".lib", "")
        # The same library is there under three names, and only libname.so.63 is used.
        is_copy = re.fullmatch(r"lib(av|sw)\w+\.so(\.\d+\.\d+\.\d+)?", file.name)
        if file.is_file() and (is_unused or is_tool or is_copy):
            file.unlink()


def build_debian_package(version: str) -> None:
    package = DIST / "package"
    (package / "opt").mkdir(parents=True)
    APP.rename(package / "opt/magpie")
    start = package / "usr/bin/magpie"
    start.parent.mkdir(parents=True)
    start.write_text('#!/bin/sh\nexec /opt/magpie/bin/python3 -I -m magpie.main "$@"\n')
    start.chmod(0o755)
    for file, folder in (
        (PACKAGING / "magpie.desktop", "applications"),
        (ICON, "icons/hicolor/scalable/apps"),
    ):
        target = package / "usr/share" / folder / f"magpie{file.suffix}"
        target.parent.mkdir(parents=True)
        shutil.copy(file, target)
    kilobytes = sum(file.lstat().st_size for file in package.rglob("*")) // 1024
    control = package / "DEBIAN/control"
    control.parent.mkdir()
    control.write_text(
        f"Package: magpie\nVersion: {version}\nArchitecture: amd64\n"
        "Maintainer: Magpie <magpie@localhost>\n"
        f"Installed-Size: {kilobytes}\nDepends: {DEBIAN_NEEDS}\nSection: video\n"
        "Description: Download, edit, tag and convert videos and music\n"
    )
    build = ("dpkg-deb", "--root-owner-group", "-Zzstd", "-z15", "--build")
    run(*build, package, DIST / "Magpie-Debian.deb")


def build_windows_installer(version: str) -> None:
    reader = QImageReader(str(ICON))
    reader.setScaledSize(QSize(256, 256))
    reader.read().save(str(DIST / "magpie.png"))
    Image.open(DIST / "magpie.png").save(APP / "magpie.ico")
    compiler = shutil.which("iscc") or r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    run(compiler, "/Qp", f"/DVersion={version}", PACKAGING / "magpie.iss")


if __name__ == "__main__":
    main()
