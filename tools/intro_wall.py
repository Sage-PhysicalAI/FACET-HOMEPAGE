"""The wall of the FACET homepage's opening splash as intro.js lays it out, in NumPy.

make_intro_tiles.py builds one atlas cell for every tile of the wall, and gives a cell as many
pixels as its tile has on screen. Which tiles the wall has and how large they are on screen
follows from intro.js: its ``WALL``, ``CAM`` and ``LIFT``, its ``wave`` and the projection in
``buildWall``. This module repeats that geometry for the build, so the two must be kept in step.
Which tiles the wall has has to agree exactly (a cell is found by its tile's place); how large
they are only decides how sharp a tile is. A harness that compares intro.js's ``__intro().rows``
with the ``rows`` of ``assets/intro/tiles.json`` shows when the two have drifted apart.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

WALL = {"cols": 72, "rows": 50, "near": 2, "tileW": 0.5, "tileH": 0.39}
CAM = {"dist": 1.2, "height": 2.6, "pitch": 0.62, "focal": 700}
LIFT = 1.1                                    # how far the wave can raise or lower a tile's corner
OUT_W, OUT_H = 1280, 720                     # the buffer the wall is drawn into at scale 1
SEAM = 0.92                                   # the tile's share of its place; the rest is the seam
CULL = 40.0                                   # a tile this far outside the buffer is still drawn
CORNER_X = (0.0, 1.0, 1.0, 0.0)               # corners far-left, far-right, near-right, near-left
CORNER_Y = (1.0, 1.0, 0.0, 0.0)
PLAY_SECONDS = 15.0                           # how long the wall plays
SAMPLES_PER_SECOND = 4                        # how often the wall is looked at while it plays
SCALE = 1.5                                   # the largest buffer intro.js draws (1920 x 1080): the cells are sized for it
NEAR_WIDTH = 56.0                             # a tile this wide at scale 1 (in buffer px) is one of the large, near ones
MID_WIDTH = 32.0                              # ... this wide, one of the middle ones
NEAR_SHARE = 0.6                              # the share of the time a near tile is no larger than its cell
OTHER_SHARE = 0.55                            # the same for the other tiles
MID_FACTOR = 0.9                              # middle tiles take this share of a pixel per screen pixel ...
FAR_FACTOR = 0.7                              # ... and far ones this, which is all their size shows
MIN_CELL = (16, 8)

COS_P, SIN_P = math.cos(CAM["pitch"]), math.sin(CAM["pitch"])


@dataclass(frozen=True)
class Row:
    """One row of the wall.

    Attributes:
        first: The first column of the grid that the row has.
        last: The last column of the grid that the row has.
        k: The number of the row's first tile in the wall's order (row by row, then left to right).
        count: How many tiles the row has.
        cell: The size of the row's cells in the atlas, as (width, height).
        y: Where the row's cells start in the atlas.
    """

    first: int
    last: int
    k: int
    count: int
    cell: tuple[int, int] = (0, 0)
    y: int = 0


def wall_rows() -> list[Row | None]:
    """Return the wall's rows: those that can come into view, each with its columns; None for the others.

    This is intro.js's ``wallRows``. A tile can be seen if, at some lift the wave can give it, one
    of its corners falls inside the buffer; a tile is at its smallest on screen, and at its highest
    and its lowest, at an end of the range of lifts, so the two ends are all that are looked at.
    """
    rows: list[Row | None] = []
    count = 0
    for r in range(WALL["rows"]):
        cy = (r - WALL["near"]) * WALL["tileH"] + WALL["tileH"] / 2
        smallest, top, bottom, seen = math.inf, math.inf, -math.inf, False
        for end in (-1, 1):
            pz = end * LIFT - CAM["height"]
            for corner_y in (CORNER_Y[0], CORNER_Y[3]):     # the tile's two edges that lie in depth
                wy = cy + (corner_y - .5) * SEAM * WALL["tileH"] + CAM["dist"]
                forward = wy * COS_P - pz * SIN_P
                if forward <= 0.2 or forward > 40:          # as in buildWall: such a corner is never drawn
                    continue
                seen = True
                smallest = min(smallest, CAM["focal"] / forward)
                sy = OUT_H / 2 - (wy * SIN_P + pz * COS_P) * CAM["focal"] / forward
                top = min(top, sy)
                bottom = max(bottom, sy)
        if not seen or bottom < 0 or top > OUT_H:
            rows.append(None)
            continue
        span = OUT_W / 2 / smallest / WALL["tileW"] + 0.46  # how far from the centre, in columns, a tile can be seen
        middle = WALL["cols"] / 2 - 0.5
        first = max(0, math.ceil(middle - span))
        last = min(WALL["cols"] - 1, math.floor(middle + span))
        rows.append(Row(first, last, k=count, count=last - first + 1))
        count += last - first + 1
    return rows


def count(rows: list[Row | None]) -> int:
    """Return how many tiles the wall has."""
    return sum(row.count for row in rows if row)


def row_of(rows: list[Row | None]) -> np.ndarray:
    """Return, for every tile in the wall's order, the number of its row (-1 where the wall has none)."""
    owner = np.full(count(rows), -1, dtype=np.int64)
    for r, row in enumerate(rows):
        if row:
            owner[row.k:row.k + row.count] = r
    return owner


def _tilt(columns: np.ndarray, row_numbers: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return the slight tilt of every tile, which intro.js fixes by its place on the wall."""
    def to_int32(value: np.ndarray) -> np.ndarray:
        return ((value + (1 << 31)) % (1 << 32) - (1 << 31)).astype(np.int32)

    mixed = to_int32(columns * 73856093) ^ to_int32(row_numbers * 19349663) ^ to_int32(columns * row_numbers * 83492791)
    held = mixed.astype(np.uint32)
    return ((held & 1023) / 1023 - .5) * .07, ((held >> 10) & 1023) / 1023 * .07 - .035


def _wave(x: np.ndarray, y: np.ndarray, t: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the wave's height and its gradient along x and y at every (x, y) at time t."""
    height = (np.sin(x * 0.55 + t * 0.55) * 0.55 + np.sin(y * 0.42 - t * 0.38 + 1.7) * 0.45
              + np.sin((x + y) * 0.30 + t * 0.27 + 0.6) * 0.65 + np.sin(x * 1.7 - y * 1.1 + t * 0.9) * 0.07)
    fine = np.cos(x * 1.7 - y * 1.1 + t * 0.9) * 0.07
    along = np.cos(x * 0.55 + t * 0.55) * 0.55 * 0.55 + np.cos((x + y) * 0.30 + t * 0.27 + 0.6) * 0.65 * 0.30 + fine * 1.7
    across = np.cos(y * 0.42 - t * 0.38 + 1.7) * 0.45 * 0.42 + np.cos((x + y) * 0.30 + t * 0.27 + 0.6) * 0.65 * 0.30 - fine * 1.1
    return height, along, across


def screen_sizes(rows: list[Row | None], row_numbers: np.ndarray, columns: np.ndarray, times: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return how wide and how tall every tile is on screen, at scale 1, at every given time.

    A tile that is not drawn at a time (a corner behind the camera, or the whole tile beyond the
    buffer's margin) has NaN there.

    Args:
        rows: The wall's rows.
        row_numbers: Every tile's row.
        columns: Every tile's column in its row.
        times: The times, in seconds, to look at the wall.

    Returns:
        The widths and the heights, each of shape (len(times), tiles).
    """
    x = (columns - WALL["cols"] / 2 + 0.5) * WALL["tileW"]
    y = (row_numbers - WALL["near"]) * WALL["tileH"] + WALL["tileH"] / 2
    tilt_x, tilt_y = _tilt(columns, row_numbers)
    widths = np.full((len(times), len(x)), np.nan)
    heights = np.full(widths.shape, np.nan)
    for index, t in enumerate(times):
        height, along, across = _wave(x, y, float(t))
        lift = height * 0.55 - CAM["height"]
        gradient_x, gradient_y = along * 0.55 + tilt_x, across * 0.55 + tilt_y
        px, py, drawn = [], [], np.ones(len(x), dtype=bool)
        for corner_x, corner_y in zip(CORNER_X, CORNER_Y):
            dx = (corner_x - .5) * SEAM * WALL["tileW"]
            dy = (corner_y - .5) * SEAM * WALL["tileH"]
            wy = y + dy + CAM["dist"]
            pz = lift + gradient_x * dx + gradient_y * dy
            forward = wy * COS_P - pz * SIN_P
            drawn &= (forward > 0.2) & (forward <= 40)
            scale = CAM["focal"] / forward
            px.append(OUT_W / 2 + (x + dx) * scale)
            py.append(OUT_H / 2 - (wy * SIN_P + pz * COS_P) * scale)
        px, py = np.array(px), np.array(py)
        drawn &= (px.max(axis=0) >= -CULL) & (px.min(axis=0) <= OUT_W + CULL) & (py.max(axis=0) >= -CULL) & (py.min(axis=0) <= OUT_H + CULL)
        width = (np.abs(px[1] - px[0]) + np.abs(px[2] - px[3])) / 2
        tall = (np.abs(py[3] - py[0]) + np.abs(py[2] - py[1])) / 2
        widths[index, drawn] = width[drawn]
        heights[index, drawn] = tall[drawn]
    return widths, heights


def _share(samples: np.ndarray, share: float) -> float:
    """Return the value below which `share` of the samples lie."""
    ordered = np.sort(samples[np.isfinite(samples)])
    return float(ordered[min(len(ordered) - 1, int(len(ordered) * share))]) if len(ordered) else 0.0


def _round_up(value: float) -> int:
    """Round a cell's side up: to a multiple of 16 where JPEG's colour blocks would otherwise straddle two cells, else of 4."""
    step = 16 if value >= NEAR_WIDTH else 4
    return int(math.ceil(value / step - 1e-9) * step)


def size_cells(rows: list[Row | None]) -> tuple[list[Row | None], int, int]:
    """Give every row its cell: as large as its tiles typically are on screen at the largest buffer intro.js draws.

    A tile's size on screen swings with the wave, most for the nearest ones, and every cell is one
    fixed size: it is sized so that a tile is no larger than its cell for most of the time (a
    little more often for the large, near tiles, which are the ones to look at) and a little
    smaller than a pixel per screen pixel for the middle and far ones, which cannot show the
    difference.

    Args:
        rows: The wall's rows, as ``wall_rows`` returns them.

    Returns:
        The rows with their cells and their place in the atlas, and the atlas's width and height.
    """
    owner = row_of(rows)
    columns = np.concatenate([np.arange(row.first, row.last + 1) for row in rows if row]).astype(np.int64)
    times = np.arange(0, PLAY_SECONDS + 1e-9, 1 / SAMPLES_PER_SECOND)
    widths, heights = screen_sizes(rows, owner, columns, times)
    sized: list[Row | None] = []
    y = atlas_width = 0
    for r, row in enumerate(rows):
        if not row:
            sized.append(None)
            continue
        mine = owner == r
        typical_width = _share(widths[:, mine], 0.6)
        if typical_width >= NEAR_WIDTH:
            share, factor = NEAR_SHARE, 1.0
        elif typical_width >= MID_WIDTH:
            share, factor = OTHER_SHARE, MID_FACTOR
        else:
            share, factor = OTHER_SHARE, FAR_FACTOR
        width = max(MIN_CELL[0], _round_up(_share(widths[:, mine], share) * SCALE * factor))
        height = max(MIN_CELL[1], _round_up(_share(heights[:, mine], share) * SCALE * factor))
        sized.append(Row(row.first, row.last, row.k, row.count, (width, height), y))
        y += height
        atlas_width = max(atlas_width, row.count * width)
    return sized, atlas_width, y
