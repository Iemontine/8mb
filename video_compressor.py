import os
import subprocess
import threading


def run_command(cmd, on_output=None, stop_event: threading.Event = None):
    # Runs a subprocess and streams stdout/stderr lines to on_output
    # On Windows, prevent a separate console window from appearing for ffmpeg by
    # using CREATE_NO_WINDOW and a STARTUPINFO that hides the window.
    popen_kwargs = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    if os.name == 'nt':
        try:
            popen_kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = subprocess.SW_HIDE
            popen_kwargs['startupinfo'] = si
        except Exception:
            # fallback: ignore startupinfo if not available
            pass

    p = subprocess.Popen(cmd, **popen_kwargs)
    try:
        for line in p.stdout:
            if on_output:
                on_output(line.rstrip())
            if stop_event and stop_event.is_set():
                try:
                    p.terminate()
                except Exception:
                    pass
                break
        p.wait()
        return p.returncode
    finally:
        try:
            if p and p.poll() is None:
                p.kill()
        except Exception:
            pass


def probe_duration(filepath):
    # Use ffprobe to get duration in seconds
    cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", filepath]
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, universal_newlines=True)
        return float(out.strip())
    except Exception:
        return None


def calculate_bitrates_for_size(filesize_bytes, duration_seconds, audio_bitrate_kbps=64):
    # filesize_bytes: target size in bytes
    # duration_seconds: video duration
    # audio_bitrate_kbps: desired audio bitrate in kbps
    # Returns video_bitrate_kbps, audio_bitrate_kbps
    if duration_seconds <= 0:
        return None, None

    audio_bits_total = audio_bitrate_kbps * 1000 * duration_seconds
    target_bits = filesize_bytes * 8
    video_bits = max(target_bits - audio_bits_total - 2000, 1000)  # reserve tiny overhead
    video_bitrate_kbps = max(64, int(video_bits / 1000 / duration_seconds))
    return video_bitrate_kbps, audio_bitrate_kbps


def build_ffmpeg_two_pass_cmds(input_path, output_path, video_bitrate_kbps, audio_bitrate_kbps, preset="veryfast", crf=None):
    # Build two ffmpeg commands for two-pass encoding using libx264
    # We use average bitrate (-b:v) target; CRF is optional but here we want strict size target so bitrate is primary.
    # Use a temp log file base
    log_file = os.path.join(os.path.dirname(output_path), "ffmpeg2pass")
    v_b = f"{video_bitrate_kbps}k"
    a_b = f"{audio_bitrate_kbps}k"

    pass1 = [
        "ffmpeg", "-y", "-i", input_path,
        "-c:v", "libx264", "-b:v", v_b, "-pass", "1", "-preset", preset,
        "-an", "-f", "mp4", os.devnull
    ]

    pass2 = [
        "ffmpeg", "-y", "-i", input_path,
        "-c:v", "libx264", "-b:v", v_b, "-pass", "2", "-preset", preset,
        "-c:a", "aac", "-b:a", a_b,
        output_path
    ]

    return pass1, pass2


class CompressorThread(threading.Thread):
    def __init__(self, input_path, output_path, target_bytes, audio_kbps, preset, log_callback, progress_callback):
        super().__init__()
        self.input_path = input_path
        self.output_path = output_path
        self.target_bytes = target_bytes
        self.audio_kbps = audio_kbps
        self.preset = preset
        self.log = log_callback
        self.progress = progress_callback
        # avoid using name `_stop` because Thread uses that internally
        self._stop_event = threading.Event()

    def stop(self):
        self._stop_event.set()

    def run(self):
        self.log(f"Probing duration...")
        duration = probe_duration(self.input_path)
        if not duration:
            self.log("Failed to probe input duration; aborting.")
            return

        self.log(f"Duration: {duration:.2f}s")
        v_kbps, a_kbps = calculate_bitrates_for_size(self.target_bytes, duration, self.audio_kbps)
        self.log(f"Calculated video bitrate: {v_kbps} kbps, audio: {a_kbps} kbps")

        pass1, pass2 = build_ffmpeg_two_pass_cmds(self.input_path, self.output_path, v_kbps, a_kbps, preset=self.preset)

        def on_out(line):
            self.log(line)
            # rudimentary progress parsing: look for time= in ffmpeg output
            if self._stop_event.is_set():
                # if cancel requested, try to stop by logging and leaving; ffmpeg processes will complete current action
                self.log("Stop requested — aborting current ffmpeg run soon.")
                return
            if "time=" in line:
                try:
                    # find time=HH:MM:SS.xxx
                    part = line.split("time=")[1].split(" ")[0]
                    h, m, s = part.split(":")
                    seconds = float(h) * 3600 + float(m) * 60 + float(s)
                    pct = min(100, int(100 * seconds / duration))
                    self.progress(pct)
                except Exception:
                    pass

        # Run pass1 and pass2
        self.log("Starting pass 1...")
        rc1 = run_command(pass1, on_output=on_out, stop_event=self._stop_event)
        self.log(f"Pass 1 exit: {rc1}")
        if rc1 != 0:
            self.log("Pass 1 failed; aborting.")
            return

        self.log("Starting pass 2...")
        rc2 = run_command(pass2, on_output=on_out, stop_event=self._stop_event)
        self.log(f"Pass 2 exit: {rc2}")
        if rc2 != 0:
            self.log("Pass 2 failed.")
            return

        # Final size check
        try:
            out_size = os.path.getsize(self.output_path)
            self.log(f"Output size: {out_size / (1024*1024):.2f} MB")
        except Exception:
            self.log("Could not read final output size.")
