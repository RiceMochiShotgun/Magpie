from PySide6.QtWidgets import QStackedWidget, QWidget

from magpie.convert_page import ConvertPage
from magpie.pdf_page import PdfPage
from magpie.songs_page import SongsPage
from magpie.widgets import column, row, tab_buttons

TOOL_NAMES = ("Songs", "Convert", "PDF")


class ToolsPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.songs, self.convert, self.pdf = SongsPage(), ConvertPage(), PdfPage()
        self.tools = (self.songs, self.convert, self.pdf)
        self.stack = QStackedWidget()
        for tool in self.tools:
            self.stack.addWidget(tool)
        self.tabs = tab_buttons(self, TOOL_NAMES)
        self.tabs.idClicked.connect(self.stack.setCurrentIndex)
        # The tools have their own margin, so only the tabs need one here.
        bar = QWidget()
        column(row(*self.tabs.buttons(), None), parent=bar, margin=12)
        layout = column(bar, self.stack, parent=self, gap=0)
        layout.setStretchFactor(self.stack, 1)

    def show_tool(self, name: str) -> None:
        number = TOOL_NAMES.index(name)
        self.tabs.button(number).setChecked(True)
        self.stack.setCurrentIndex(number)

    def rescale(self) -> None:
        for tool in self.tools:
            tool.rescale()

    def shut_down(self) -> None:
        for tool in self.tools:
            tool.shut_down()
