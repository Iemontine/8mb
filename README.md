# 8MB Video Compressor (PyQt5)

This small tool compresses any input video into an ~8MB file using ffmpeg. It's intentionally aggressive — "at any cost" — so quality may be very low for long videos.

Features
- Modern dark PyQt5 GUI with a coder/hacker aesthetic
- Select any input video, choose target size (default 8 MB)
- Two-pass ffmpeg encoding with bitrate calculation to meet target size
- Live progress and logs

Requirements
- Python 3.8+
- PyQt5 (install via pip)
- ffmpeg (and ffprobe) must be installed and on PATH. Download from https://ffmpeg.org

Quick install

1. Create virtualenv and install Python deps:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Make sure `ffmpeg` and `ffprobe` are on PATH (open a terminal and run `ffmpeg -version`).

How to run

```powershell
python main.py
```

Notes and warnings
- This program calls ffmpeg command-line and relies on it for the actual encoding.
- For very short clips it may overshoot/undershoot the exact size; you can tweak audio bitrate in the UI.
- Use at your own risk — conversion is destructive to quality.
