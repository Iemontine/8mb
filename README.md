# 8MB Video Compressor (PyQt5)

This small tool compresses any input video into an ~8MB file using ffmpeg. It's intentionally aggressive — "at any cost" — so quality may be very low for long videos.

## Features
- Modern dark PyQt5 GUI with a coder/hacker aesthetic
- Select any input video, choose target size (default 8 MB)
- Two-pass ffmpeg encoding with bitrate calculation to meet target size
- Live progress and logs

## Requirements
- Python 3.8+
- PyQt5 (install via pip)
- ffmpeg (and ffprobe) must be installed and on PATH. Download from https://ffmpeg.org

## Quick install

1. Create virtualenv and install Python deps:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Make sure `ffmpeg` and `ffprobe` are on PATH (open a terminal and run `ffmpeg -version`).

How to run from source

```powershell
python main.py
```

## Building a standalone exe

```powershell
.\.venv\Scripts\Activate.ps1
pip install pyinstaller
pyinstaller --noconfirm --clean --onefile --windowed --name 8mb_compressor main.py
```

## Notes

### Notes about ffmpeg

- The app uses the system `ffmpeg` and `ffprobe` binaries — these are not bundled in the exe by default. The exe will look for `ffmpeg` on PATH at runtime.
- To make the exe portable, either:
	- Install ffmpeg on the target machine and add it to PATH; or
	- Copy `ffmpeg.exe` and `ffprobe.exe` next to the exe in the `dist` folder (the app will find them there).

### Troubleshooting

- If the GUI shows a message that ffmpeg is not found, verify from a PowerShell prompt:

```powershell
ffmpeg -version
ffprobe -version
```