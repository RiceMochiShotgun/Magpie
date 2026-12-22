from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter

from magpie.pdf import Page, draw_page, list_pages, save_page, save_page_as_picture, save_pdf
from magpie.work import Failed


def make_pdf(file: Path, *widths: int, password: str = "") -> Path:
    writer = PdfWriter()
    for width in widths:
        writer.add_blank_page(width, 300)
    if password:
        writer.encrypt(password)
    writer.write(file)
    return file


def widths(file: Path) -> list[int]:
    return [round(page.mediabox.width) for page in PdfReader(file).pages]


@pytest.fixture
def picture(tmp_path: Path) -> Path:
    file = tmp_path / "photo.heic"
    Image.new("RGB", (400, 200), "red").save(file)
    return file


def test_files_and_pictures_merge_in_order(tmp_path: Path, picture: Path) -> None:
    first, second = make_pdf(tmp_path / "a.pdf", 100, 110), make_pdf(tmp_path / "b.pdf", 200)
    pages = [*list_pages(second), *list_pages(picture), *reversed(list_pages(first))]
    save_pdf(pages, tmp_path / "all.pdf")
    assert widths(tmp_path / "all.pdf") == [200, pytest.approx(842, abs=2), 110, 100]


def test_turning_adds_to_the_page_and_the_original_can_be_replaced(tmp_path: Path) -> None:
    file = make_pdf(tmp_path / "a.pdf", 100, 110)
    save_pdf([Page(file, 1, quarter_turns=1)], file)
    save_pdf([Page(file, 0, quarter_turns=1)], file)
    assert widths(file) == [110]
    assert PdfReader(file).pages[0].rotation == 180
    assert list(tmp_path.iterdir()) == [file]


def test_pages_save_separately_and_as_pictures(tmp_path: Path) -> None:
    for number, page in enumerate(list_pages(make_pdf(tmp_path / "a.pdf", 100, 600)), start=1):
        save_page(page, number, tmp_path / "out")
        save_page_as_picture(page, number, tmp_path / "out")
    assert widths(tmp_path / "out" / "a - page 2.pdf") == [600]
    width, height = Image.open(tmp_path / "out" / "a - page 1.png").size
    assert height == pytest.approx(3 * width, abs=5)


def test_drawing_follows_the_turn(tmp_path: Path, picture: Path) -> None:
    file = make_pdf(tmp_path / "a.pdf", 600)
    assert draw_page(Page(file), 200).size == (200, 100)
    assert draw_page(Page(file, 0, 1), 200).size == (100, 200)
    assert draw_page(Page(picture, 0, 3), 100).size == (50, 100)


def test_locked_and_damaged_files_explain_themselves(tmp_path: Path) -> None:
    with pytest.raises(Failed, match="password"):
        list_pages(make_pdf(tmp_path / "locked.pdf", 100, password="secret"))
    damaged = tmp_path / "damaged.pdf"
    damaged.write_text("nothing")
    with pytest.raises(Failed, match="can't be read"):
        list_pages(damaged)
