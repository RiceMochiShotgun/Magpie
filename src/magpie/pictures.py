from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import pillow_heif
from PIL import Image, ImageOps
from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QImageReader

from magpie.work import Failed

pillow_heif.register_heif_opener()

KEEP_SHAPE = Qt.AspectRatioMode.KeepAspectRatio
HIGH_QUALITY = 92
WITHOUT_TRANSPARENCY = (".jpg", ".jpeg", ".bmp")
COVER_SIZE = 1200
VECTOR_SIZE = 2048


@dataclass(frozen=True)
class PictureSize:
    # The longest side in pixels, where None keeps the original size.
    longest_side: int | None = None
    quality: int = HIGH_QUALITY


ORIGINAL_SIZE = PictureSize()


def open_picture(file: Path) -> Image.Image:
    try:
        picture = open_vector(file) if file.suffix.lower() == ".svg" else Image.open(file)
        # Phones store photos sideways with a note on how to turn them.
        return ImageOps.exif_transpose(picture)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise Failed("This picture can't be read.") from error


def open_vector(file: Path) -> Image.Image:
    reader = QImageReader(str(file))
    reader.setScaledSize(reader.size().scaled(QSize(VECTOR_SIZE, VECTOR_SIZE), KEEP_SHAPE))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    reader.read().save(buffer, "PNG")
    return Image.open(BytesIO(buffer.data().data()))


def save_picture(source: Path, result: Path, size: PictureSize = ORIGINAL_SIZE) -> None:
    picture = open_picture(source)
    if size.longest_side and max(picture.size) > size.longest_side:
        if picture.mode in ("P", "1"):
            picture = picture.convert("RGBA")
        picture.thumbnail((size.longest_side, size.longest_side), Image.Resampling.LANCZOS)
    kept = {name: picture.info.get(name) for name in ("exif", "icc_profile")}
    details = {name: value for name, value in kept.items() if value}
    if result.suffix == ".bmp":
        details = {}
    if result.suffix in WITHOUT_TRANSPARENCY:
        picture = on_white(picture)
    elif picture.mode not in ("RGB", "RGBA", "L", "LA", "P", "1"):
        picture = picture.convert("RGB")
        details.pop("icc_profile", None)
    try:
        picture.save(result, quality=size.quality, **details)
    except (OSError, ValueError) as error:
        raise Failed(f"This picture can't be saved as {result.suffix[1:].upper()}.") from error


def on_white(picture: Image.Image) -> Image.Image:
    if not picture.has_transparency_data:
        return picture.convert("RGB")
    picture = picture.convert("RGBA")
    filled = Image.new("RGB", picture.size, "white")
    filled.paste(picture, mask=picture.getchannel("A"))
    return filled


def as_cover(file: Path) -> bytes:
    picture = on_white(open_picture(file))
    picture.thumbnail((COVER_SIZE, COVER_SIZE))
    cover = BytesIO()
    picture.save(cover, "JPEG", quality=HIGH_QUALITY)
    return cover.getvalue()


def as_qt_image(picture: Image.Image) -> QImage:
    picture = picture.convert("RGBA")
    width, height = picture.size
    image = QImage(picture.tobytes(), width, height, 4 * width, QImage.Format.Format_RGBA8888)
    # Without a copy, Qt would keep reading memory that Python has already freed.
    return image.copy()
