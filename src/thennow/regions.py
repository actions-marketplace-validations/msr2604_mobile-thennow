"""Where two screenshots differ, as boxes.

The screen is cut into square blocks. ffmpeg works out, for every block, how many of its
pixels differ between the two pictures. A pixel differs clearly when a channel moves by
`media.PIXEL_STEP` or more, and faintly from `FAINT_STEP` on. One clear pixel makes a block
differ. Faint ones do only when they fill the block: a background, a button or a theme
that changed its colour a little shifts whole areas evenly, which chance does not.
Blocks that differ and touch, or nearly touch, join into one box. Two things are left
out: the status bar, and the blocks of a noise mask, which are the blocks that already
differ between two recordings of the same base build (a clock, a feed, an ad).
"""

import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from thennow import media

BLOCK = 16                  # pixels on a side
GAP = 1                     # blocks: boxes closer than this join
MIN_SHARE = 0.0001          # of the screen: a box with fewer differing pixels is noise
NOISY = 0.5                 # of the screen: a mask larger than this cannot be judged
FAINT_STEP = 8              # a channel difference from here on is faint, below it nothing
CURSOR_WIDE = 8             # pixels: a text cursor is an upright line no wider than this
CURSOR_TALL = 160           # ... and no taller than this
FAINT_FILL = 0.9            # of a block: this much of it faint, and the block differs


@dataclass(slots=True, frozen=True)
class Grid:
    """How many pixels of each block differ, row by row: clearly, and at least faintly."""
    cols: int
    rows: int
    width: int
    height: int
    counts: tuple[int, ...]
    faint: tuple[int, ...] = ()

    def hot(self) -> set[int]:
        return {i for i in range(len(self.counts)) if self.pixels(i)}

    def pixels(self, i: int) -> int:
        """The pixels of block `i` that count as differing."""
        faint = self.faint[i] if self.faint and self._filled(i) else 0
        return max(self.counts[i], faint)

    def _filled(self, i: int) -> bool:
        wide = min(BLOCK, self.width - i % self.cols * BLOCK)
        high = min(BLOCK, self.height - i // self.cols * BLOCK)
        return self.faint[i] >= FAINT_FILL * wide * high


Box = tuple[int, int, int, int]          # x0, y0, x1, y1 in pixels, x1 and y1 exclusive


def grid(a: bytes, b: bytes) -> Grid:
    """The block grid of two screenshots of the same size."""
    (wa, ha), (wb, hb) = media.size(a), media.size(b)
    if (wa, ha) != (wb, hb):
        raise ValueError("the screenshots are not the same size")
    cols, rows = -(-wa // BLOCK), -(-ha // BLOCK)
    hit = (f"if(gte(val\\,{media.PIXEL_STEP})\\,255\\,if(gte(val\\,{FAINT_STEP})\\,128"
           "\\,0))")
    # ffmpeg says for each pixel whether it differs, clearly (white) or faintly (grey), in any
    # of the three colours; the blocks are counted here. Builds of ffmpeg disagree on what
    # black is in a grey picture (0, or 16 on GitHub's Linux), so nothing is converted or
    # averaged there, and a pixel is read as nearest black, grey or white, never by its
    # exact value.
    chain = (f"[0]format=gbrp[x];[1]format=gbrp[y];[x][y]blend=all_mode=difference,"
             f"lutrgb=r='{hit}':g='{hit}':b='{hit}',extractplanes=r+g+b[r][g][b];"
             f"[r][g]blend=all_mode=lighten[rg];[rg][b]blend=all_mode=lighten")
    with tempfile.TemporaryDirectory(prefix="thennow-") as tmp:
        pa, pb = Path(tmp) / "a.png", Path(tmp) / "b.png"
        pa.write_bytes(a)
        pb.write_bytes(b)
        done = subprocess.run([media.ffmpeg(), "-loglevel", "error", "-i", str(pa), "-i",
                               str(pb), "-filter_complex", chain, "-frames:v", "1",
                               "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                              capture_output=True, check=False)
    if done.returncode or len(done.stdout) != wa * ha:
        raise ValueError(f"ffmpeg could not compare two screenshots: {done.stderr[-200:]!r}")
    return Grid(cols, rows, wa, ha, _count(done.stdout, wa, ha, cols, rows, _WHITE),
                _count(done.stdout, wa, ha, cols, rows, _NOT_BLACK))


_WHITE = bytes(int(v > 191) for v in range(256))
_NOT_BLACK = bytes(int(v > 64) for v in range(256))


def _count(picture: bytes, width: int, height: int, cols: int, rows: int,
           level: bytes) -> tuple[int, ...]:
    """How many pixels of a grey picture are at `level` or lighter, block by block."""
    white = picture.translate(level)
    counts = [0] * (cols * rows)
    for y in range(height):
        line = white[y * width:(y + 1) * width]
        if 1 not in line:
            continue
        at = y // BLOCK * cols
        for col in range(cols):
            counts[at + col] += line.count(1, col * BLOCK, (col + 1) * BLOCK)
    return tuple(counts)


def mask(noise: Grid) -> set[int]:
    """The blocks to leave out: those that differ between two base recordings, and their
    neighbours (a moving thing does not stop exactly at a block's edge)."""
    return _grow(noise.hot(), noise.cols, noise.rows, 1)


def boxes(g: Grid, skip_top: float = 0.0, ignore: frozenset[int] | set[int] = frozenset()
          ) -> list[Box]:
    """The boxes around what differs, largest first, leaving out the top `skip_top` share
    of the height and the blocks in `ignore`."""
    top = int(g.height * skip_top) // BLOCK + (1 if skip_top else 0)
    hot = {i for i in g.hot() if i // g.cols >= top and i not in ignore}
    least = MIN_SHARE * g.width * g.height
    found: list[tuple[int, Box]] = []
    for group in _groups(hot, g.cols):
        pixels = sum(g.pixels(i) for i in group)
        if pixels < least or _cursor(g, group, pixels):
            continue
        xs = [i % g.cols for i in group]
        ys = [i // g.cols for i in group]
        box = (min(xs) * BLOCK, min(ys) * BLOCK, min((max(xs) + 1) * BLOCK, g.width),
               min((max(ys) + 1) * BLOCK, g.height))
        found.append((pixels, box))
    return [b for _, b in _merge(found)]


def _cursor(g: Grid, group: set[int], pixels: int) -> bool:
    """Is this difference a text cursor that blinked: a thin upright line, taller than one
    block and a few pixels wide? It shows in one screenshot and not in the next whatever
    the app does, on every screen with a text field in focus."""
    if len({i % g.cols for i in group}) > 2:
        return False
    rows: dict[int, int] = {}
    for i in group:
        rows[i // g.cols] = rows.get(i // g.cols, 0) + g.pixels(i)
    return (2 <= len(rows) <= CURSOR_TALL // BLOCK and pixels <= CURSOR_WIDE * CURSOR_TALL
            and all(n <= CURSOR_WIDE * BLOCK for n in rows.values()))


def share(blocks: set[int], g: Grid) -> float:
    return len(blocks) / (g.cols * g.rows)


# ---- helpers -------------------------------------------------------------------------------
def _groups(hot: set[int], cols: int) -> list[set[int]]:
    """Blocks joined when they are at most GAP blocks apart."""
    left, out = set(hot), []
    reach = GAP + 1
    while left:
        start = left.pop()
        group, todo = {start}, [start]
        while todo:
            i = todo.pop()
            x, y = i % cols, i // cols
            for dy in range(-reach, reach + 1):
                for dx in range(-reach, reach + 1):
                    j = (y + dy) * cols + (x + dx)
                    if 0 <= x + dx < cols and j in left:
                        left.discard(j)
                        group.add(j)
                        todo.append(j)
        out.append(group)
    return out


def _merge(found: list[tuple[int, Box]]) -> list[tuple[int, Box]]:
    """Boxes that overlap or nearly touch become one (a layout shift moves everything
    below it), largest first."""
    out = list(found)
    joined = True
    while joined:
        joined = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                (pa, a), (pb, b) = out[i], out[j]
                near = BLOCK * (GAP + 1)
                if (a[0] < b[2] + near and b[0] < a[2] + near and a[1] < b[3] + near
                        and b[1] < a[3] + near):
                    out[i] = (pa + pb, (min(a[0], b[0]), min(a[1], b[1]),
                                        max(a[2], b[2]), max(a[3], b[3])))
                    del out[j]
                    joined = True
                    break
            if joined:
                break
    return sorted(out, key=lambda f: -f[0])


def _grow(blocks: set[int], cols: int, rows: int, by: int) -> set[int]:
    out = set(blocks)
    for i in blocks:
        x, y = i % cols, i // cols
        for dy in range(-by, by + 1):
            for dx in range(-by, by + 1):
                if 0 <= x + dx < cols and 0 <= y + dy < rows:
                    out.add((y + dy) * cols + x + dx)
    return out
