from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from threading import Lock

import pypdfium2
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError

from magpie.files import move_to_folder, unfinished_folder
from magpie.pictures import on_white, open_picture
from magpie.work import Failed

A4_INCHES = (8.27, 11.69)
PICTURE_DPI = 200
# PDFium can only be used by one thread at a time.
pdfium_lock = Lock()


@dataclass(frozen=True)
class Page:
    source: Path
    number: int = 0
    quarter_turns: int = 0

    @property
    def is_picture(self) -> bool:
        return self.source.suffix.lower() != ".pdf"


def list_pages(file: Path) -> list[Page]:
    if file.suffix.lower() != ".pdf":
        open_picture(file)
        return [Page(file)]
    return [Page(file, number) for number in range(len(read_pdf(file).pages))]


def read_pdf(file: Path) -> PdfReader:
    try:
        # Reading it all at once means the original can be replaced afterwards.
        reader = PdfReader(BytesIO(file.read_bytes()))
        if reader.is_encrypted and not reader.decrypt(""):
            raise Failed(f"{file.name} is protected with a password.")
        len(reader.pages)
        return reader
    except (PyPdfError, OSError, ValueError) as error:
        raise Failed(f"{file.name} can't be read.") from error


def draw_page(page: Page, longest_side: int) -> Image.Image:
    if page.is_picture:
        picture = open_picture(page.source).convert("RGBA")
        picture.thumbnail((longest_side, longest_side))
    else:
        with pdfium_lock:
            document = pypdfium2.PdfDocument(page.source)
            try:
                sheet = document[page.number]
                picture = sheet.render(scale=longest_side / max(sheet.get_size())).to_pil()
            finally:
                document.close()
    return picture.rotate(-90 * page.quarter_turns, expand=True)


def save_pdf(pages: list[Page], result: Path) -> None:
    writer = PdfWriter()
    opened: dict[Path, PdfReader] = {}
    for page in pages:
        if page.is_picture:
            sheet = PdfReader(picture_as_pdf(page.source)).pages[0]
        else:
            if page.source not in opened:
                opened[page.source] = read_pdf(page.source)
            sheet = opened[page.source].pages[page.number]
        writer.add_page(sheet).rotate(90 * page.quarter_turns)
    with unfinished_folder(result.parent) as unfinished:
        finished = Path(unfinished) / result.name
        writer.write(finished)
        finished.replace(result)


def picture_as_pdf(file: Path) -> BytesIO:
    picture = on_white(open_picture(file))
    sheet = A4_INCHES if picture.height >= picture.width else A4_INCHES[::-1]
    dpi = max(picture.width / sheet[0], picture.height / sheet[1])
    result = BytesIO()
    picture.save(result, "PDF", resolution=dpi, quality=92)
    result.seek(0)
    return result


def save_page(page: Page, number: int, folder: Path) -> None:
    with unfinished_folder(folder) as unfinished:
        single = Path(unfinished) / f"{page.source.stem} - page {number}.pdf"
        save_pdf([page], single)
        move_to_folder(single, folder)


def save_page_as_picture(page: Page, number: int, folder: Path) -> None:
    with unfinished_folder(folder) as unfinished:
        picture = Path(unfinished) / f"{page.source.stem} - page {number}.png"
        draw_page(page, round(A4_INCHES[1] * PICTURE_DPI)).save(picture)
        move_to_folder(picture, folder)
