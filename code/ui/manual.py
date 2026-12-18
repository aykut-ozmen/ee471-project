"""The User's Manual window (F1): contents on the left, the text on the right, search, and Save as PDF.

The manual is code/manual/user_manual.md (Markdown), with its pictures in code/manual/images.
"""

import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QMarginsF, QUrl, Qt
from PySide6.QtGui import (QDesktopServices, QImage, QKeySequence, QPixmap, QPageLayout, QPageSize, QPdfWriter, QShortcut, QTextCursor,
                           QTextDocument)
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSplitter, QTextBrowser,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)


def manual_folder():
    """code/manual, also inside the executable (PyInstaller unpacks it to sys._MEIPASS)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "manual"


MANUAL = "user_manual.md"
IMAGE = QTextDocument.ResourceType.ImageResource.value


def images(document):
    """(position, length, image format) of every picture in the document."""
    found = []
    block = document.begin()
    while block.isValid():
        fragments = block.begin()
        while not fragments.atEnd():
            fragment = fragments.fragment()
            if fragment.isValid() and fragment.charFormat().isImageFormat():
                found.append((fragment.position(), fragment.length(), fragment.charFormat().toImageFormat()))
            fragments += 1
        block = block.next()
    return found


def fit_images(document, max_width, load):
    """Pictures no wider than max_width (document pixels), keeping their proportions.
    load(name) gives the picture, to know its own size."""
    for position, length, image_format in images(document):
        picture = load(image_format.name())
        if picture is None or picture.isNull():
            continue
        width = min(picture.width(), max_width)
        if abs(image_format.width() - width) < 1:
            continue
        image_format.setWidth(width)
        image_format.setHeight(picture.height() * width / picture.width())
        cursor = QTextCursor(document)
        cursor.setPosition(position)
        cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
        cursor.setCharFormat(image_format)


class ManualWindow(QWidget):
    """A separate window, so that it can stay open next to the program."""

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("PowerFlow IQ – User's Manual")
        folder = manual_folder()
        self.browser = QTextBrowser()
        self.browser.setOpenLinks(False)                   # links are handled in _open_link
        self.browser.anchorClicked.connect(self._open_link)
        self.browser.setSearchPaths([str(folder)])
        self.browser.document().setDocumentMargin(16)
        try:
            text = (folder / MANUAL).read_text(encoding="utf-8")
        except OSError:
            text = f"# The manual was not found\n\nIt should be at `{folder / MANUAL}`."
        self.browser.document().setBaseUrl(QUrl.fromLocalFile(str(folder) + "/"))
        self.browser.setMarkdown(text)

        self.contents = QTreeWidget()
        self.contents.setHeaderHidden(True)
        self.contents.itemClicked.connect(self._go_to_item)
        self.headings = []                                # (level, text, block position)
        self._fill_contents()

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the manual (Enter: next)")
        self.search.setClearButtonEnabled(True)
        self.search.returnPressed.connect(lambda: self.find(forward=True))
        self.previous_button = QPushButton("Previous")
        self.previous_button.clicked.connect(lambda: self.find(forward=False))
        self.next_button = QPushButton("Next")
        self.next_button.clicked.connect(lambda: self.find(forward=True))
        self.found = QLabel()
        self.found.setObjectName("muted")
        self.pdf_button = QPushButton("Save as PDF…")
        self.pdf_button.setToolTip("The whole manual as a PDF, to print or to keep on a phone")
        self.pdf_button.clicked.connect(self.save_pdf_dialog)
        top = QHBoxLayout()
        top.addWidget(self.search, stretch=1)
        top.addWidget(self.previous_button)
        top.addWidget(self.next_button)
        top.addWidget(self.found)
        top.addStretch()
        top.addWidget(self.pdf_button)
        QShortcut(QKeySequence.StandardKey.Find, self, activated=lambda: (self.search.setFocus(), self.search.selectAll()))
        QShortcut(QKeySequence("F3"), self, activated=lambda: self.find(forward=True))
        QShortcut(QKeySequence("Shift+F3"), self, activated=lambda: self.find(forward=False))
        QShortcut(QKeySequence("Esc"), self, activated=self.close)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(self.contents)
        split.addWidget(self.browser)
        split.setStretchFactor(1, 1)
        split.setSizes([280, 760])
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(split, stretch=1)
        self.resize(1100, 800)

    def _picture(self, name):
        """The picture as a QImage (the browser gives the file's bytes, or a pixmap)."""
        loaded = self.browser.loadResource(IMAGE, QUrl(name))
        if isinstance(loaded, QPixmap):
            loaded = loaded.toImage()
        elif isinstance(loaded, (QByteArray, bytes)):
            loaded = QImage.fromData(bytes(loaded))
        return loaded if isinstance(loaded, QImage) and not loaded.isNull() else None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # pictures shrink with a narrow window, so that there is no sideways scrolling
        fit_images(self.browser.document(), max(300, self.browser.viewport().width() - 40), self._picture)

    # ------------------------------------------------------------------ contents
    def _fill_contents(self):
        """A tree of the headings (levels 1 to 3), taken from the document itself."""
        self.contents.clear()
        self.headings = []
        parents = {0: self.contents.invisibleRootItem()}
        block = self.browser.document().begin()
        while block.isValid():
            level = block.blockFormat().headingLevel()
            if 1 <= level <= 3 and block.text().strip():
                item = QTreeWidgetItem([block.text().strip()])
                item.setData(0, Qt.ItemDataRole.UserRole, block.position())
                parent = parents.get(level - 1) or parents[max(k for k in parents if k < level)]
                parent.addChild(item)
                parents[level] = item
                for deeper in [k for k in parents if k > level]:
                    del parents[deeper]
                self.headings.append((level, block.text().strip(), block.position()))
            block = block.next()
        self.contents.expandToDepth(0)

    def _go_to_item(self, item):
        self.go_to_position(item.data(0, Qt.ItemDataRole.UserRole))

    def go_to_position(self, position):
        """Scroll so that the heading at this position is at the top."""
        block = self.browser.document().findBlock(position)
        top = self.browser.document().documentLayout().blockBoundingRect(block).top()
        self.browser.verticalScrollBar().setValue(int(top))

    def show_section(self, title):
        """Open the manual at the first heading that starts with `title` (e.g. "Load sweep")."""
        for level, text, position in self.headings:
            if text.lower().lstrip("0123456789. ").startswith(title.lower()):
                self.go_to_position(position)
                for item in self.contents.findItems(text, Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive):
                    self.contents.setCurrentItem(item)
                return True
        return False

    def _open_link(self, url):
        if url.scheme() in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)
        elif url.hasFragment() or url.toString().startswith("#"):
            self.show_section(url.fragment().replace("-", " "))

    # ------------------------------------------------------------------ search
    def find(self, forward=True):
        text = self.search.text().strip()
        if not text:
            return
        flags = QTextDocument.FindFlag(0) if forward else QTextDocument.FindFlag.FindBackward
        if not self.browser.find(text, flags):
            # wrap around: start again from the other end
            cursor = self.browser.textCursor()
            cursor.movePosition(cursor.MoveOperation.Start if forward else cursor.MoveOperation.End)
            self.browser.setTextCursor(cursor)
            if not self.browser.find(text, flags):
                self.found.setText("not found")
                return
        self.found.setText("")

    # ------------------------------------------------------------------ PDF
    def save_pdf_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save the manual as PDF",
                                              str(Path.home() / "PowerFlow IQ User Manual.pdf"), "PDF files (*.pdf)")
        if path:
            self.save_pdf(path)

    def save_pdf(self, path):
        """A4 PDF of the whole manual, always black on white (also in dark mode)."""
        document = self.browser.document().clone()
        # The pictures belong to the browser, not to the document: give the copy its own, page-wide at most
        for _, _, image_format in images(document):
            picture = self._picture(image_format.name())
            if picture is not None:
                document.addResource(IMAGE, QUrl(image_format.name()), picture)
        fit_images(document, 620, self._picture)          # about 16.5 cm at 96 dpi; A4 minus 2 cm margins is 17 cm
        writer = QPdfWriter(str(path))
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        # print_ adds its own 2 cm margins to a document without a page size, so the writer has none
        writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
        writer.setTitle("PowerFlow IQ – User's Manual")
        writer.setResolution(150)
        document.setDocumentMargin(0)
        document.print_(writer)
        return Path(path)
