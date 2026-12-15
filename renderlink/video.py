"""Frames folder + MP4 with ffmpeg."""
import os
import shutil
import subprocess

from . import config

NO_WINDOW = 0x08000000 if config.IS_WIN else 0


def find_ffmpeg():
    for c in (shutil.which("ffmpeg"), "/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg",
              os.path.join(config.BIN, "ffmpeg.exe" if config.IS_WIN else "ffmpeg")):
        if c and os.path.isfile(c):
            return c
    return None


def link_or_copy(src, dst):
    if os.path.exists(dst):
        try:
            if os.path.samefile(src, dst):
                return
        except OSError:
            pass
        os.remove(dst)  # only our own copy inside output/<job>/frames
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def build_frames_folder(sources, out_dir, progress=lambda f: None):
    """sources: ordered list of PNG paths -> out_dir/0000.png, 0001.png ... (finish.py style)."""
    os.makedirs(out_dir, exist_ok=True)
    digits = max(4, len(str(len(sources) - 1)))
    for i, src in enumerate(sources):
        link_or_copy(src, os.path.join(out_dir, "%0*d.png" % (digits, i)))
        if i % 25 == 0:
            progress(i / max(len(sources), 1))
    return digits


def make_mp4(frames_dir, digits, fps, out_mp4, audio=None, crf=16, log_path=None):
    ff = find_ffmpeg()
    if not ff:
        raise RuntimeError("ffmpeg not found. Install it with: brew install ffmpeg")
    cmd = [ff, "-y", "-v", "error", "-framerate", str(fps), "-start_number", "0",
           "-i", os.path.join(frames_dir, "%0" + str(digits) + "d.png")]
    if audio and os.path.isfile(audio):
        cmd += ["-i", audio]
    cmd += ["-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2:out_color_matrix=bt709", "-c:v", "libx264", "-crf", str(crf),
            "-preset", "slow", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
            "-color_trc", "bt709"]
    if audio and os.path.isfile(audio):
        cmd += ["-c:a", "aac", "-b:a", "256k", "-shortest"]
    cmd += ["-movflags", "+faststart", out_mp4]
    p = subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WINDOW)
    if log_path:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(" ".join(cmd) + "\n" + p.stderr + "\n")
    if p.returncode != 0 or not os.path.isfile(out_mp4):
        raise RuntimeError("ffmpeg fail: " + p.stderr[-500:])
    return out_mp4
