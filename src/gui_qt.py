"""Window for Windows and macOS (Qt)."""
import os, sys, threading

from PySide6.QtCore import Qt, QObject, QStandardPaths, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QProgressBar, QPushButton, QScrollArea,
                               QSplitter, QStackedWidget, QVBoxLayout, QWidget)

import engine
from app import rename

EMPTY = ("Drop screenshots or icon images here, or use Add images.\n\n"
         "Screenshots that overlap are joined into one image per game.\n"
         "Loose images are laid out as one image per folder.")


class Signals(QObject):
    say = Signal(str)
    done = Signal(object, object)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Icon Combiner")
        self.resize(1100, 720)
        self.setAcceptDrops(True)
        self.sets, self.inputs, self.busy, self.after = {}, [], False, None
        self.sig = Signals()
        self.sig.say.connect(lambda t: self.status.setText(t))
        self.sig.done.connect(self.finish)

        self.b_files = self.button("Add images", self.add_files)
        self.b_folder = self.button("Add folder", self.add_folder)
        self.b_clear = self.button("Clear", self.clear)
        self.b_save = self.button("Save all", self.save_all)
        self.b_save.setDefault(True)
        top = QHBoxLayout()
        for b in (self.b_files, self.b_folder, self.b_clear):
            top.addWidget(b)
        top.addStretch()
        self.b_one = self.button("Save selected", self.save_selected)
        top.addWidget(self.b_one)
        top.addWidget(self.b_save)

        self.list = QListWidget()
        self.list.currentItemChanged.connect(lambda *_: self.show_set())
        self.entry = QLineEdit()
        self.entry.returnPressed.connect(self.rename)
        self.b_rename = self.button("Rename", self.rename)
        row = QHBoxLayout()
        row.addWidget(self.entry)
        row.addWidget(self.b_rename)
        left = QWidget()
        lay = QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.list)
        lay.addWidget(QLabel("Name"))
        lay.addLayout(row)
        lay.addWidget(QLabel("Give two sets the same name to join them."))
        self.preview = QLabel(alignment=Qt.AlignTop | Qt.AlignHCenter)
        self.view = QScrollArea(widgetResizable=True)
        self.view.setWidget(self.preview)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.view)
        split.setSizes([330, 770])
        self.stack = QStackedWidget()
        self.stack.addWidget(QLabel(EMPTY, alignment=Qt.AlignCenter))
        self.stack.addWidget(split)

        self.status = QLabel()
        self.progress = QProgressBar(maximum=0, textVisible=False)
        self.progress.setFixedWidth(120)
        foot = QHBoxLayout()
        foot.addWidget(self.status, 1)
        foot.addWidget(self.progress)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.addLayout(top)
        lay.addWidget(self.stack, 1)
        lay.addLayout(foot)
        self.setCentralWidget(body)
        self.refresh()

    def button(self, text, fn):
        b = QPushButton(text)
        b.clicked.connect(lambda *_: fn())
        return b

    # ---- background work
    def run(self, work, after):
        self.busy, self.after = True, after
        self.refresh()

        def job():
            try:
                res, err = work(self.sig.say.emit), None
            except Exception as e:
                res, err = None, e
            self.sig.done.emit(res, err)
        threading.Thread(target=job, daemon=True).start()

    def finish(self, res, err):
        self.busy = False
        if err:
            self.status.setText(f"Something went wrong: {err}")
        else:
            self.after(res)
        self.refresh()

    def refresh(self):
        has = bool(self.sets)
        self.stack.setCurrentIndex(int(has))
        for b in (self.b_files, self.b_folder):
            b.setEnabled(not self.busy)
        for b in (self.b_clear, self.b_save, self.b_one, self.b_rename):
            b.setEnabled(has and not self.busy)
        self.progress.setVisible(self.busy)

    # ---- sets
    def load(self, paths):
        if self.busy or not paths:
            return
        inputs = self.inputs + paths

        def done(sets):
            if not sets:
                self.status.setText("No usable images found there.")
                return
            self.inputs, self.sets = inputs, sets
            self.fill()
            self.status.setText(f"{sum(s.count for s in sets.values())} images combined into {len(sets)}")
        self.run(lambda say: engine.load_sets(inputs, say), done)

    def fill(self, active=None):
        self.list.clear()
        for name, s in self.sets.items():
            item = QListWidgetItem(f"{name}  ({s.count})")
            item.setData(Qt.UserRole, name)
            self.list.addItem(item)
        names = list(self.sets)
        self.list.setCurrentRow(names.index(active) if active in names else 0)

    def current(self):
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def show_set(self):
        name = self.current()
        if name not in self.sets:
            return
        self.entry.setText(name)
        im = self.sets[name].render(name)
        w = 680
        im = im.resize((w, max(1, im.height * w // im.width)), engine.Image.LANCZOS)
        q = QImage(im.tobytes(), im.width, im.height, im.width * 3, QImage.Format_RGB888)
        self.preview.setPixmap(QPixmap.fromImage(q.copy()))
        self.view.verticalScrollBar().setValue(0)

    def rename(self):
        old, new = self.current(), engine.clean(self.entry.text())
        if old and not self.busy and new != old:
            joined = new in self.sets
            self.sets = rename(self.sets, old, new)
            self.fill(new)
            self.status.setText(f"Joined into {new}" if joined else f"Renamed to {new}")

    # ---- files
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.load([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def pictures(self):
        return QStandardPaths.writableLocation(QStandardPaths.PicturesLocation)

    def add_files(self):
        kinds = " ".join("*" + e for e in sorted(engine.EXTS))
        self.load(QFileDialog.getOpenFileNames(self, "Add images", self.pictures(), f"Images ({kinds})")[0])

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Add folder", self.pictures())
        self.load([d] if d else [])

    def clear(self):
        self.sets, self.inputs = {}, []
        self.status.setText("")
        self.refresh()

    def save_selected(self):
        name = self.current()
        if name not in self.sets:
            return
        s = self.sets[name]
        path, _ = QFileDialog.getSaveFileName(self, "Save selected image",
                                              os.path.join(self.pictures(), engine.slug(name) + ".png"), "PNG image (*.png)")
        if path:
            self.run(lambda say: engine.save_one(s, name, path), lambda p: self.status.setText(f"Saved {p}"))

    def save_all(self):
        d = QFileDialog.getExistingDirectory(self, "Choose where to save", self.pictures())
        if not d:
            return
        out, sets = os.path.join(d, "Combined Icons"), self.sets

        def done(_):
            self.status.setText(f"Saved {len(sets)} images to {out}")
            QDesktopServices.openUrl(QUrl.fromLocalFile(out))
        self.run(lambda say: engine.export(sets, out, say), done)


def main():
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Icon Combiner")
    icon = os.path.join(getattr(sys, "_MEIPASS", ""), "icon.png")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    w = Window()
    w.show()
    if os.environ.get("ICON_COMBINER_OPEN"):
        w.load(os.environ["ICON_COMBINER_OPEN"].split(os.pathsep))
    shot = os.environ.get("ICON_COMBINER_GRAB")      # used by the build to check the packaged app
    if shot:
        t = QTimer(w, interval=500)
        t.timeout.connect(lambda: w.busy or (w.grab().save(shot), app.quit()))
        t.start()
    return app.exec()
