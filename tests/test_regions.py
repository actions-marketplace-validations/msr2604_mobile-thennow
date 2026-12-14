"""Boxes around what differs, and the noise mask from a second base recording."""

import shutil
import struct
import zlib
from pathlib import Path

import pytest

from thennow import regions
from thennow.run import CHANGED, NOT_COMPARED, SAME, Journey, Recorder

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")

W, H = 320, 640
Rect = tuple[int, int, int, int, tuple[int, int, int]]


def png(*rects: Rect) -> bytes:
    """A white screen with filled rectangles."""
    rows = []
    for y in range(H):
        row = bytearray(b"\xff" * (W * 3))
        for x0, y0, x1, y1, (r, g, b) in rects:
            if y0 <= y < y1:
                row[x0 * 3:x1 * 3] = bytes((r, g, b)) * (x1 - x0)
        rows.append(b"\x00" + bytes(row))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    head = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
            + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b""))


RED, BLUE, GREY = (220, 0, 0), (0, 0, 220), (90, 90, 90)
BUTTON = (40, 300, 200, 360, BLUE)


def test_a_changed_area_is_boxed_on_block_edges() -> None:
    g = regions.grid(png(BUTTON), png((40, 300, 200, 360, RED)))
    assert regions.boxes(g) == [(32, 288, 208, 368)]


def test_a_few_pixels_are_noise() -> None:
    g = regions.grid(png(), png((100, 100, 102, 110, GREY)))     # a text cursor
    assert regions.boxes(g) == []


def test_the_status_bar_is_left_out() -> None:
    g = regions.grid(png((0, 0, W, 20, GREY)), png((0, 0, W, 20, RED)))
    assert regions.boxes(g, skip_top=0.04) == []


def test_boxes_that_touch_become_one() -> None:
    g = regions.grid(png(), png((40, 100, 120, 140, RED), (40, 150, 120, 200, RED)))
    assert len(regions.boxes(g)) == 1


def test_the_noise_mask_hides_what_moves_by_itself() -> None:
    clock_a, clock_b = (200, 500, 300, 540, GREY), (200, 500, 260, 540, GREY)
    base, base2 = png(BUTTON, clock_a), png(BUTTON, clock_b)
    head = png((40, 300, 200, 360, RED), clock_b)
    ignore = regions.mask(regions.grid(base, base2))
    assert regions.boxes(regions.grid(base, head), ignore=ignore) == [(32, 288, 208, 368)]


def test_compare_draws_boxes_and_uses_the_noise_recording(tmp_path: Path) -> None:
    feed_a, feed_b = (0, 400, W, 600, GREY), (0, 400, W, 600, BLUE)
    before, again = [(png(BUTTON, feed_a), True)], [(png(BUTTON, feed_b), True)]
    journey = Journey("Home")
    Recorder._compare(journey, before, [(png(BUTTON, feed_b), True)], 0.0, again, tmp_path)
    assert journey.status == SAME
    journey = Journey("Home")
    after = [(png((40, 300, 200, 360, RED), feed_b), True)]
    Recorder._compare(journey, before, after, 0.0, again, tmp_path)
    assert journey.status == CHANGED
    assert journey.boxes == {"0": [[32, 288, 208, 368]]}
    assert Path(journey.files["changes"]).exists()


def test_a_screen_that_changes_by_itself_is_not_compared(tmp_path: Path) -> None:
    before = [(png((0, 0, W, H, GREY)), True)]
    again = [(png((0, 0, W, H, BLUE)), True)]
    journey = Journey("Feed")
    Recorder._compare(journey, before, [(png((0, 0, W, H, RED)), True)], 0.0, again, tmp_path)
    assert journey.status == NOT_COMPARED
    assert journey.noisy == [0]
