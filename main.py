import sys
import os
from pathlib import Path
from PyQt5 import QtWidgets, QtGui, QtCore
from video_compressor import CompressorThread
import subprocess
import urllib.parse


class LogEmitter(QtCore.QObject):
    log = QtCore.pyqtSignal(str)
    progress = QtCore.pyqtSignal(int)


def sanitize_path(p: str) -> str:
    """Convert file:// URLs and encoded paths to a plain filesystem path.

    Examples handled:
    - file:///C:/path/to/file.mp4
    - file://localhost/C:/path/to/file.mp4
    - file://c:/path (rare)
    - plain paths with surrounding quotes
    """
    if not p:
        return p
    p = p.strip().strip('"')
    if p.startswith('file://'):
        # use urlparse to extract path and unquote percent-encoded chars
        parsed = urllib.parse.urlparse(p)
        path = urllib.parse.unquote(parsed.path)
        # on Windows a leading slash may be present: '/C:/...'
        if path.startswith('/') and len(path) > 2 and path[2] == ':':
            path = path[1:]
        return path
    # also handle file:/C:/something
    if p.startswith('file:/'):
        path = urllib.parse.unquote(p[len('file:'):])
        if path.startswith('/') and len(path) > 2 and path[2] == ':':
            path = path[1:]
        return path
    return p


def ensure_ffmpeg_available():
    """Return True if ffmpeg and ffprobe are available on PATH."""
    try:
        subprocess.check_call(["ffmpeg", "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.check_call(["ffprobe", "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


class DarkWindow(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        # Use a frameless window so we can draw a custom title bar that matches the theme
        self.setWindowFlags(QtCore.Qt.Window | QtCore.Qt.FramelessWindowHint)
        self.setWindowTitle("8MB Video Compressor")
        self.setMinimumSize(800, 480)
        self._drag_pos = None
        self._is_maximized = False
        self.setup_ui()

    def setup_ui(self):
        self.setStyleSheet(self.load_styles())

        layout = QtWidgets.QVBoxLayout(self)

        # custom title bar
        title_bar = QtWidgets.QWidget()
        title_bar.setObjectName("titleBar")
        title_layout = QtWidgets.QHBoxLayout(title_bar)
        title_layout.setContentsMargins(8, 4, 8, 4)
        title_layout.setSpacing(6)

        title_label = QtWidgets.QLabel("8MB Compressor")
        title_label.setObjectName("titleLabel")
        title_label.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        title_layout.addWidget(title_label)

        title_layout.addStretch()

        btn_min = QtWidgets.QPushButton("—")
        btn_min.setObjectName("minButton")
        btn_min.setFixedSize(36, 24)
        btn_min.clicked.connect(self.showMinimized)
        title_layout.addWidget(btn_min)

        btn_close = QtWidgets.QPushButton("✕")
        btn_close.setObjectName("closeButton")
        btn_close.setFixedSize(36, 24)
        btn_close.clicked.connect(self.close)
        title_layout.addWidget(btn_close)

        layout.addWidget(title_bar)

        grid = QtWidgets.QGridLayout()

        self.input_edit = QtWidgets.QLineEdit()
        btn_browse = QtWidgets.QPushButton("Browse")
        btn_browse.clicked.connect(self.browse)

        grid.addWidget(QtWidgets.QLabel("Input video:"), 0, 0)
        grid.addWidget(self.input_edit, 0, 1)
        grid.addWidget(btn_browse, 0, 2)

        self.output_edit = QtWidgets.QLineEdit(str(Path.cwd() / "out_8mb.mp4"))
        btn_out = QtWidgets.QPushButton("Choose output")
        btn_out.clicked.connect(self.choose_output)
        grid.addWidget(QtWidgets.QLabel("Output:"), 1, 0)
        grid.addWidget(self.output_edit, 1, 1)
        grid.addWidget(btn_out, 1, 2)

        self.size_spin = QtWidgets.QSpinBox()
        self.size_spin.setRange(1, 1000)
        self.size_spin.setValue(8)
        self.size_spin.setSuffix(" MB")
        grid.addWidget(QtWidgets.QLabel("Target size:"), 2, 0)
        grid.addWidget(self.size_spin, 2, 1)

        self.audio_spin = QtWidgets.QSpinBox()
        self.audio_spin.setRange(8, 512)
        self.audio_spin.setValue(64)
        self.audio_spin.setSuffix(" kbps")
        grid.addWidget(QtWidgets.QLabel("Audio bitrate:"), 3, 0)
        grid.addWidget(self.audio_spin, 3, 1)

        self.preset_combo = QtWidgets.QComboBox()
        self.preset_combo.addItems(["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow"]) 
        self.preset_combo.setCurrentText("veryfast")
        grid.addWidget(QtWidgets.QLabel("Preset:"), 4, 0)
        grid.addWidget(self.preset_combo, 4, 1)

        layout.addLayout(grid)

        hbox = QtWidgets.QHBoxLayout()
        self.btn_start = QtWidgets.QPushButton("Compress to 8MB")
        self.btn_start.clicked.connect(self.start)
        self.btn_cancel = QtWidgets.QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_cancel.setEnabled(False)
        self.btn_open_location = QtWidgets.QPushButton("Open file location")
        self.btn_open_location.clicked.connect(self.open_file_location)
        # hidden until a successful output is produced
        self.btn_open_location.setVisible(False)
        hbox.addWidget(self.btn_start)
        hbox.addWidget(self.btn_cancel)
        hbox.addWidget(self.btn_open_location)
        layout.addLayout(hbox)

        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        layout.addWidget(self.progress)

        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log, 1)

        footer = QtWidgets.QLabel("made by lemontine!")
        footer.setObjectName("footer")
        layout.addWidget(footer)

        # runtime fields
        self.compressor = None
        self.emitter = LogEmitter()
        self.emitter.log.connect(self.log_line)
        self.emitter.progress.connect(self.set_progress)

    def load_styles(self):
        return """
        QWidget { background: #0f1720; color: #d1f1ff; font-family: Consolas, 'Courier New', monospace }
        QWidget#titleBar { background: #07111a; border-bottom: 1px solid #123; }
        QLabel#titleLabel { font-size: 18px; color: #61dafb; padding-left: 6px }
        QLabel#footer { color: #6b7280; font-size: 11px }
        QLineEdit, QComboBox, QSpinBox, QPlainTextEdit { background: #071021; border: 1px solid #123; padding: 6px }
        QPushButton { background: #13293d; border: 1px solid #1f6; padding: 8px; color: #bfe }
        QPushButton:hover { background: #163a50 }
        QPushButton#minButton { background: transparent; border: 1px solid #123; color: #9ee; }
        QPushButton#closeButton { background: transparent; border: 1px solid #123; color: #f88; }
        QProgressBar { background: #061018; border: 1px solid #123; height: 16px }
        QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #5eead4, stop:1 #34d399) }
        """

    # implement dragging by mouse on the custom title bar area
    def mousePressEvent(self, event: QtGui.QMouseEvent):
        if event.button() == QtCore.Qt.LeftButton:
            self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QtGui.QMouseEvent):
        if self._drag_pos and event.buttons() & QtCore.Qt.LeftButton:
            self.move(event.globalPos() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent):
        self._drag_pos = None
        event.accept()

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent):
        # maximize/restore on double-click
        if self._is_maximized:
            self.showNormal()
            self._is_maximized = False
        else:
            self.showMaximized()
            self._is_maximized = True
        event.accept()

    def browse(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Select video file")
        if path:
            self.input_edit.setText(path)

    def choose_output(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Choose output file", filter="MP4 files (*.mp4);;All files (*)")
        if path:
            self.output_edit.setText(path)

    def log_line(self, text):
        self.log.appendPlainText(text)

    def set_progress(self, val):
        self.progress.setValue(val)

    def start(self):
        inp = sanitize_path(self.input_edit.text().strip())
        out = sanitize_path(self.output_edit.text().strip())
        if not inp or not os.path.isfile(inp):
            QtWidgets.QMessageBox.warning(self, "Input missing", "Please choose a valid input video file.")
            return
        if not out:
            QtWidgets.QMessageBox.warning(self, "Output missing", "Please choose an output path.")
            return

        target_mb = int(self.size_spin.value())
        target_bytes = target_mb * 1024 * 1024
        audio_kbps = int(self.audio_spin.value())
        preset = self.preset_combo.currentText()

        self.log.clear()
        self.log_line(f"Starting compression: target {target_mb} MB, audio {audio_kbps} kbps, preset {preset}")

        # pass the emitter's signal emit methods so the worker thread doesn't call GUI methods directly
        self.compressor = CompressorThread(
            inp, out, target_bytes, audio_kbps, preset,
            self.emitter.log.emit, self.emitter.progress.emit
        )
        self.compressor.start()

        self.btn_start.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        # hide open-location while running
        self.btn_open_location.setVisible(False)

        # start a timer to poll thread completion
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.check_thread)
        self.timer.start()

    def cancel(self):
        if self.compressor:
            self.log_line("Cancel requested — stopping thread")
            self.compressor.stop()
            self.btn_cancel.setEnabled(False)

    def check_thread(self):
        if self.compressor and not self.compressor.is_alive():
            self.timer.stop()
            self.btn_start.setEnabled(True)
            self.btn_cancel.setEnabled(False)
            self.log_line("Compression finished or stopped.")
            # enable open location button if output exists
            try:
                out = sanitize_path(self.output_edit.text().strip())
                if out and os.path.exists(out):
                    self.btn_open_location.setVisible(True)
                    self.btn_open_location.setEnabled(True)
            except Exception:
                pass

    def open_file_location(self):
        """Open the output file location in Explorer and select the file."""
        out = sanitize_path(self.output_edit.text().strip())
        if not out:
            return
        abspath = os.path.abspath(out)
        if os.path.exists(abspath):
            # explorer /select,<path>
            try:
                subprocess.Popen(["explorer", "/select,", abspath])
            except Exception:
                # fallback: open folder
                folder = os.path.dirname(abspath)
                subprocess.Popen(["explorer", folder])
        else:
            QtWidgets.QMessageBox.information(self, "Not found", "Output file not found on disk.")


def main():
    app = QtWidgets.QApplication(sys.argv)
    if not ensure_ffmpeg_available():
        QtWidgets.QMessageBox.critical(None, "ffmpeg not found", "ffmpeg and/or ffprobe are not available on PATH. Please install ffmpeg before running this app.")
        return

    w = DarkWindow()
    w.show()
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
