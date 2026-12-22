from pathlib import Path

from magpie import app


def test_every_screen_opens(window: app.Window) -> None:
    for number, page in enumerate(window.screens):
        window.show_page(number)
        assert page.isVisible()


def test_folder_reads_default_until_one_is_picked(window: app.Window, tmp_path: Path) -> None:
    assert window.download.folder_button.text() == "Default Folder"
    window.settings.setValue("folder", str(tmp_path))
    window.download.refresh_controls()
    assert window.download.folder_button.text() == tmp_path.name
