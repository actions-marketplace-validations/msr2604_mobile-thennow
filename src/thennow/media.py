"""Screenshots compared, and videos put side by side.

The comparison is the basic V1 check (R21): two screenshots match when nearly every pixel
is the same. There are no boxes and no masked regions here; the status bar is made the
same on both builds before recording instead (demo mode). Videos are scaled to 720p at
15 fps and joined with ffmpeg (R19, R20).
"""

import shutil
import struct
import subprocess
from pathlib import Path

from mobile_screen_graph import SetupError

PIXEL_STEP = 24                 # a channel difference smaller than this is noise
SHARE_ALLOWED = 0.001           # share of pixels that may differ in a match
HEIGHT = 720
FPS = 15


# ---- screenshots ---------------------------------------------------------------------
PNG = b"\x89PNG\r\n\x1a\n"

def size(png: bytes) -> tuple[int, int]:
    if not png.startswith(PNG):
        raise ValueError("not a PNG")
    width, height = struct.unpack(">II", png[16:24])
    return width, height


def rgb(png: bytes) -> bytes:
    """The pixels of a PNG as RGB bytes, decoded by ffmpeg."""
    done = subprocess.run([ffmpeg(), "-loglevel", "error", "-f", "png_pipe", "-i", "-",
                           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], input=png,
                          capture_output=True, check=False)
    if done.returncode:
        raise ValueError(f"ffmpeg could not read a screenshot: {done.stderr[-200:]!r}")
    return done.stdout


def same(a: bytes, b: bytes, skip_top: float = 0.0) -> bool:
    """Do two screenshots show the same thing? `skip_top`: the share of the height, from
    the top, left out (the status bar: its clock moves between two recordings). Rows that
    are byte-for-byte equal are skipped; in the others a pixel differs when a channel moves
    by PIXEL_STEP or more."""
    if a == b:
        return True
    (wa, ha), (wb, hb) = size(a), size(b)
    if (wa, ha) != (wb, hb):
        return False
    pa, pb = rgb(a), rgb(b)
    stride = wa * 3
    allowed = int(wa * ha * SHARE_ALLOWED)
    differ = 0
    for y in range(int(ha * skip_top), ha):
        ra, rb = pa[y * stride:(y + 1) * stride], pb[y * stride:(y + 1) * stride]
        if ra == rb:
            continue
        for i in range(0, stride, 3):
            if (abs(ra[i] - rb[i]) >= PIXEL_STEP or abs(ra[i + 1] - rb[i + 1]) >= PIXEL_STEP
                    or abs(ra[i + 2] - rb[i + 2]) >= PIXEL_STEP):
                differ += 1
                if differ > allowed:
                    return False
    return True


# ---- videos -----------------------------------------------------------------------------
def ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe is None:
        raise SetupError("ffmpeg was not found: install it (brew install ffmpeg)")
    return exe


def seconds(video: Path) -> float:
    probe = shutil.which("ffprobe")
    if probe is None:
        return 0.0
    out = subprocess.run([probe, "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(video)], capture_output=True, text=True,
                         check=False).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def normalise(src: Path, dest: Path) -> Path:
    """720p tall, 15 fps, H.264 with a bitrate cap: small enough to post."""
    _run(["-i", str(src), "-vf", f"scale=-2:{HEIGHT},fps={FPS}", "-c:v", "libx264",
          "-preset", "veryfast", "-crf", "28", "-maxrate", "1500k", "-bufsize", "3000k",
          "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart", str(dest)])
    return dest


def side_by_side(before: Path, after: Path, mp4: Path, animated: Path) -> None:
    """Before on the left, after on the right; the shorter one holds its last frame."""
    longest = max(seconds(before), seconds(after), 1.0)
    pad = f"tpad=stop_mode=clone:stop_duration={longest:.2f}"
    joined = (f"[0:v]scale=-2:{HEIGHT},fps={FPS},{pad},setsar=1[a];"
              f"[1:v]scale=-2:{HEIGHT},fps={FPS},{pad},setsar=1[b];"
              f"[a][b]hstack=inputs=2,trim=duration={longest:.2f}[v]")
    _run(["-i", str(before), "-i", str(after), "-filter_complex", joined, "-map", "[v]",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-maxrate", "2500k",
          "-bufsize", "5000k", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4)])
    gif(mp4, animated)


def gif(video: Path, out: Path, width: int = 480) -> Path:
    """A small looping GIF of a video, for places that do not play videos (a PR comment)."""
    _run(["-i", str(video), "-filter_complex",
          f"fps=8,scale={width}:-2:flags=lanczos,split[x][y];[x]palettegen=max_colors=96[p];"
          "[y][p]paletteuse=dither=bayer:bayer_scale=4", str(out)])
    return out


def _run(args: list[str]) -> None:
    done = subprocess.run([ffmpeg(), "-y", "-loglevel", "error", *args], capture_output=True,
                          text=True, check=False)
    if done.returncode:
        raise SetupError(f"ffmpeg failed: {done.stderr.strip()[-300:]}")
