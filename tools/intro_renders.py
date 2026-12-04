#!/usr/bin/env python3
"""Display transforms of the FACET release for small tiles: every stored product as an RGB image.

The transforms follow the homepage's clips (``make_homepage_clips.py``), adapted to tiles of
96 x 72 px on the opening splash's wall:

* depth: the 12-bit codes (millimetres) as a ramp from blue (near) to green (far), stretched over
  the depths the frame holds;
* surface normals: the stored encoding with its blue channel inverted, as the viewer shows them;
* edges: thresholded and thickened, so that the lines survive the reduction;
* optical flow: low magnitudes cut, the rest stretched to full brightness;
* instance tracks: every visible mask tinted in its track's colour, with its box, over the RGB;
* the end-effector trace: where the two end effectors are in the frame and where they were in the
  seconds around it, over the RGB;
* the DINOv2 and CLIP token codes: one coloured square per patch, its hue a hash of its code;
* the subtask intervals and the camera pose: drawn from the Parquet records.

Every function returns a uint8 RGB array of the tile's size, and raises ``ValueError`` when the
frame holds nothing to show, so that the caller can show another product instead.
"""

from __future__ import annotations

import base64
import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BACKDROP = (11, 15, 20)                     # the splash's background; for pixels without a value
DEPTH_NEAR, DEPTH_FAR = (13, 170, 255), (53, 255, 125)
DEPTH_VALID = (20, 4000)                    # 12-bit depth codes outside this range are missing
EDGE_THRESHOLD = 56                         # the stored edges are anti-aliased gray levels
FLOW_FLOOR_CAP = 48.0                       # the smallest magnitude that is stretched to full brightness
FLOW_MOTION = 0.01                          # the share of pixels that must move
MASK_ALPHA = 0.55
TRACE_BEFORE, TRACE_AFTER = 45, 15          # the frames of the end-effector trace around the frame
EE_COLOURS = {"left_ee": (255, 221, 87), "right_ee": (86, 180, 233)}
MARKER_FILL = (250, 244, 252)
PADDING_COLOUR = (242, 109, 161)            # the patches that pad the token grid to its input size
CODE_SATURATION, CODE_VALUE = 0.55, 0.95
GOLDEN_RATIO = 0.61803398875
TRACK_COLOURS = ((255, 127, 14), (23, 190, 207), (227, 119, 194), (255, 221, 51), (170, 255, 60),
                 (148, 103, 189), (140, 86, 75), (255, 120, 200), (80, 180, 255), (219, 219, 141))

TIMELINE_COLOURS = ((47, 111, 180), (46, 159, 176), (126, 107, 181), (184, 98, 122))
PLOT_INK = (42, 54, 70)
AXIS_COLOURS = ((201, 80, 58), (79, 143, 75), (44, 95, 168))
POSITIVE, NEGATIVE, NEUTRAL = (201, 80, 58), (44, 95, 168), (244, 246, 248)


def shrink(image: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Reduce an RGB frame to a tile's size, with antialiasing."""
    resized = Image.fromarray(np.ascontiguousarray(image, dtype=np.uint8)).resize(size, Image.LANCZOS)
    return np.asarray(resized)


def depth(codes: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Return a depth frame as a tile.

    Args:
        codes: The frame's 12-bit codes in the upper 12 bits of uint16.
        size: The tile size in pixels, as (width, height).

    Returns:
        The tile.

    Raises:
        ValueError: If too few pixels hold a depth.
    """
    values = codes >> 4
    valid = (values >= DEPTH_VALID[0]) & (values < DEPTH_VALID[1])
    if valid.mean() < 0.2:
        raise ValueError("the depth frame holds too few depths")
    low, high = np.percentile(values[valid], (1, 99))
    if high - low < 0.25 * high:                               # a flat scene: keep a span around it anyway
        middle = (low + high) / 2
        low, high = middle - 0.125 * high, middle + 0.125 * high
    share = np.clip((values.astype(np.float32) - low) / (high - low), 0, 1)[..., None]
    image = np.array(DEPTH_NEAR, dtype=np.float32) + share * (np.array(DEPTH_FAR, dtype=np.float32) - DEPTH_NEAR)
    image[~valid] = BACKDROP
    return shrink(image.round().astype(np.uint8), size)


def normal(frame: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Return a stored surface-normal frame as the viewer shows it, as a tile."""
    viewer = frame.copy()
    viewer[..., 2] = 255 - viewer[..., 2]
    return shrink(viewer, size)


def edge(frame: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Return a stored edge frame as a tile: white lines, one pixel wide after the reduction.

    Args:
        frame: The stored frame; its three channels hold the same gray levels.
        size: The tile size in pixels, as (width, height).

    Returns:
        The tile.

    Raises:
        ValueError: If the frame holds (almost) no edge.
    """
    binary = frame[..., 0] >= EDGE_THRESHOLD
    if binary.mean() < 0.002:
        raise ValueError("the edge frame holds almost no edge")
    kernel = max(3, round(frame.shape[1] / size[0]) | 1)       # one pixel at tile width
    thick = Image.fromarray(binary.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(kernel))
    return np.asarray(thick.resize(size, Image.BOX))


def flow(frame: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Return a stored optical-flow frame as a tile: what stands still is black, what moves is bright.

    Args:
        frame: The stored colour visualisation (hue the direction, brightness the magnitude).
        size: The tile size in pixels, as (width, height).

    Returns:
        The tile.

    Raises:
        ValueError: If hardly anything moves in the frame.
    """
    magnitude = frame.max(axis=2)
    moving = magnitude[magnitude > 8].astype(np.float32)
    if moving.size < FLOW_MOTION * magnitude.size:
        raise ValueError("hardly anything moves in the frame")
    cap = max(float(np.percentile(moving, 98)), FLOW_FLOOR_CAP)
    floor = 0.3 * cap
    stretched = np.clip((frame.astype(np.float32) - floor) / (cap - floor), 0, 1) * 255
    return shrink(stretched.round().astype(np.uint8), size)


def decode_mask(rle: bytes, height: int, width: int) -> np.ndarray:
    """Decode a COCO-style compressed run-length mask.

    The string holds the lengths of alternating runs of zeros and ones, starting with zeros, in
    column-major order; each length is a signed LEB128 number that is relative to the run two
    places before it.

    Args:
        rle: The mask's run-length string.
        height: The mask's height in pixels.
        width: The mask's width in pixels.

    Returns:
        The mask as a boolean array of shape (height, width).

    Raises:
        ValueError: If the runs do not add up to the mask's size.
    """
    counts: list[int] = []
    value = shift = 0
    for char in rle:
        digit = char - 48
        value |= (digit & 0x1F) << shift
        if digit & 0x20:
            shift += 5
            continue
        if digit & 0x10:
            value |= -1 << (shift + 5)
        if len(counts) > 2:
            value += counts[-2]
        counts.append(value)
        value = shift = 0
    if sum(counts) != height * width:
        raise ValueError(f"the mask's runs cover {sum(counts)} pixels, not {height} x {width}")
    runs = np.repeat(np.arange(len(counts)) % 2, counts)
    return runs.reshape(width, height).T.astype(bool)


def instance(rgb: np.ndarray, records: Sequence[dict[str, Any]], size: tuple[int, int]) -> np.ndarray:
    """Return a frame's instance tracks as a tile: masks tinted in their track's colour, and boxes.

    Args:
        rgb: The frame.
        records: The frame's instance records: ``track_id``, ``bbox_xyxy_norm``,
            ``mask_height``, ``mask_width``, ``mask_rle`` (base64) and ``visible``.
        size: The tile size in pixels, as (width, height).

    Returns:
        The tile.

    Raises:
        ValueError: If no instance is visible in the frame.
    """
    tile = shrink(rgb, size).astype(np.float32)
    boxes: list[tuple[tuple[float, float, float, float], tuple[int, int, int]]] = []
    for record in sorted((record for record in records if record["visible"]), key=lambda record: -_box_area(record["bbox_xyxy_norm"]))[:8]:
        colour = np.array(TRACK_COLOURS[record["track_id"] % len(TRACK_COLOURS)], dtype=np.float32)
        left, top, right, bottom = record["bbox_xyxy_norm"]
        box = (left * size[0], top * size[1], right * size[0], bottom * size[1])
        if _box_area(record["bbox_xyxy_norm"]) < 0.0004 or right - left < 0.03:  # a speck: its box only
            boxes.append((box, tuple(int(value) for value in colour)))
            continue
        mask = decode_mask(base64.b64decode(record["mask_rle"]), record["mask_height"], record["mask_width"])
        if mask.shape != rgb.shape[:2]:
            raise ValueError(f"the mask is {mask.shape[1]} x {mask.shape[0]}, the frame {rgb.shape[1]} x {rgb.shape[0]}")
        alpha = np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).resize(size, Image.BOX)).astype(np.float32) / 255
        tile = tile * (1 - MASK_ALPHA * alpha[..., None]) + colour * (MASK_ALPHA * alpha[..., None])
        boxes.append((box, tuple(int(value) for value in colour)))
    if not boxes:
        raise ValueError("no instance is visible in the frame")
    image = Image.fromarray(tile.round().astype(np.uint8))
    for box, colour in boxes:
        ImageDraw.Draw(image).rectangle(box, outline=colour, width=1)
    return np.asarray(image)


def _box_area(box: Sequence[float]) -> float:
    """Return the area of a normalised xyxy box."""
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def ee_trace(rgb: np.ndarray, records: Sequence[dict[str, Any]], trace: Sequence[dict[str, Any]], size: tuple[int, int]) -> np.ndarray:
    """Return a frame's end-effector trace as a tile: the path of each end effector around the frame, and where it is.

    Args:
        rgb: The frame.
        records: The frame's end-effector records: ``side``, ``centroid`` and ``in_frame``.
        trace: The same records of the frames around it, in order, with their ``side``.
        size: The tile size in pixels, as (width, height).

    Returns:
        The tile.

    Raises:
        ValueError: If no end effector is in the frame.
    """
    height, width = rgb.shape[:2]

    def placed(centroid: Sequence[float]) -> tuple[float, float]:
        return centroid[0] / width * size[0], centroid[1] / height * size[1]

    image = Image.fromarray(shrink(rgb, size))
    draw = ImageDraw.Draw(image, "RGBA")
    for side, colour in EE_COLOURS.items():
        points: list[tuple[float, float]] = []
        for record in [record for record in trace if record["side"] == side] + [record for record in records if record["side"] == side]:
            if not record["in_frame"]:
                if len(points) > 1:
                    draw.line(points, fill=colour + (190,), width=1)
                points = []
                continue
            points.append(placed(record["centroid"]))
        if len(points) > 1:
            draw.line(points, fill=colour + (190,), width=1)
    radius = max(2.0, round(size[0] * 0.03))
    shown = 0
    for record in records:
        if record["in_frame"]:
            x, y = placed(record["centroid"])
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=MARKER_FILL, outline=EE_COLOURS.get(record["side"], (255, 255, 255)) + (255,))
            shown += 1
    if shown == 0:
        raise ValueError("no end effector is in the frame")
    return np.asarray(image)


def hsv_to_rgb(hue: np.ndarray, saturation: float, value: float) -> np.ndarray:
    """Return colours from hues in [0, 1) at one saturation and value, as float RGB in [0, 1]."""
    sector = np.floor(hue * 6).astype(np.int64) % 6
    fraction = hue * 6 - np.floor(hue * 6)
    low = value * (1 - saturation)
    falling = value * (1 - saturation * fraction)
    rising = value * (1 - saturation * (1 - fraction))
    red = np.choose(sector, [value, falling, low, low, rising, value])
    green = np.choose(sector, [rising, value, value, falling, low, low])
    blue = np.choose(sector, [low, low, rising, value, value, falling])
    return np.stack([red, green, blue], axis=-1)


def token_grid(tokens: Sequence[int], grid: Sequence[int], codebook: int, size: tuple[int, int]) -> np.ndarray:
    """Return a frame's token codes as a tile: one square per patch of the padded rows.

    Args:
        tokens: The codes, row by row.
        grid: The grid's height and width, padding included.
        codebook: The number of codes the tokenizer has; codes at or above it are padding.
        size: The tile size in pixels, as (width, height).

    Returns:
        The tile.

    Raises:
        ValueError: If the tokens do not fill the grid or none is a code.
    """
    codes = np.asarray(tokens, dtype=np.int64)
    if codes.size != grid[0] * grid[1]:
        raise ValueError(f"{codes.size} tokens do not fill a {grid[0]} x {grid[1]} grid")
    codes = codes.reshape(grid)
    rows = np.nonzero((codes < codebook).any(axis=1))[0]
    if len(rows) == 0:
        raise ValueError("the grid holds no code")
    codes = codes[rows[0]:rows[-1] + 1]
    hue = (codes * GOLDEN_RATIO) % 1.0
    colours = np.round(hsv_to_rgb(hue, CODE_SATURATION, CODE_VALUE) * 255).astype(np.uint8)
    colours[codes >= codebook] = PADDING_COLOUR
    scale = math.ceil(size[1] / codes.shape[0])
    squares = np.repeat(np.repeat(colours, scale, axis=0), scale, axis=1)
    return shrink(squares, size)


def rgb(frame: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Return a source RGB frame as a tile."""
    return shrink(frame, size)


def blend(first: Sequence[int], second: Sequence[int], amount: float) -> tuple[int, ...]:
    """Mix two colours; `amount` 0 gives the first, 1 the second."""
    return tuple(round(a + (b - a) * amount) for a, b in zip(first, second))


def subtask(intervals: Sequence[dict[str, Any]], total: int, frame: int, size: tuple[int, int]) -> np.ndarray:
    """Draw a subtask record as a tile: the episode's intervals with the play head at `frame`.

    Args:
        intervals: The episode's intervals, each with ``start_frame`` and ``end_frame``.
        total: The episode's frame count.
        frame: Where to put the play head.
        size: The tile size in pixels.

    Returns:
        The tile, drawn at four times its size and reduced.

    Raises:
        ValueError: If the episode has no interval.
    """
    if not intervals:
        raise ValueError("the episode has no subtask interval")
    width, height = size[0] * 4, size[1] * 4
    image = Image.new("RGB", (width, height), (16, 22, 32))
    draw = ImageDraw.Draw(image)
    left, right = round(width * 0.08), round(width * 0.92)
    top, bottom = round(height * 0.37), round(height * 0.64)

    def at(source_frame: float) -> float:
        return left + (right - left) * source_frame / total

    for index, interval in enumerate(intervals):
        colour = TIMELINE_COLOURS[index % len(TIMELINE_COLOURS)]
        active = interval["start_frame"] <= frame < interval["end_frame"] or (frame == total and index == len(intervals) - 1)
        draw.rectangle((round(at(interval["start_frame"])), top, round(at(interval["end_frame"])) - 1, bottom),
                       fill=colour if active else blend((16, 22, 32), colour, 0.62))
        if active:
            draw.rectangle((round(at(interval["start_frame"])), top, round(at(interval["end_frame"])) - 1, bottom), outline=(255, 255, 255), width=2)
    ruler = round(height * 0.78)
    draw.line((left, ruler, right, ruler), fill=PLOT_INK, width=2)
    for tick in range(0, total + 1, 100):
        draw.line((round(at(tick)), ruler - 8, round(at(tick)), ruler + 8), fill=PLOT_INK, width=2)
    head = round(at(frame))
    draw.line((head, round(height * 0.28), head, round(height * 0.88)), fill=(255, 255, 255), width=4)
    return np.asarray(image.resize(size, Image.LANCZOS))


def diverging(value: float) -> tuple[int, ...]:
    """Map a number in [-1, 1] to blue (negative), near-white (zero) or red (positive)."""
    return NEUTRAL if value == 0 else blend(NEUTRAL, POSITIVE if value > 0 else NEGATIVE, min(1.0, abs(value)))


def transform_rows(values: Sequence[float]) -> list[list[float]]:
    """Return a 4 x 4 transform, row by row, after checking its homogeneous last row.

    Raises:
        ValueError: If `values` does not hold 16 numbers or its last row is not 0 0 0 1.
    """
    if len(values) != 16:
        raise ValueError(f"a 4 x 4 transform has 16 entries, got {len(values)}")
    rows = [list(values[start:start + 4]) for start in range(0, 16, 4)]
    if any(abs(value - unit) > 1e-3 for value, unit in zip(rows[3], (0, 0, 0, 1))):
        raise ValueError(f"the last row of a transform is 0 0 0 1, got {rows[3]}")
    return rows


def pose_matrix(values: Sequence[float], size: tuple[int, int]) -> np.ndarray:
    """Draw a camera-to-reference transform as a tile: one coloured cell per entry of its 3 x 4 data
    block (the rotation and the translation), red for positive, blue for negative.

    The rotation is in [-1, 1] by construction; the translation is scaled by its largest
    magnitude so that it uses the same colours. The homogeneous last row is not data and is
    left out.

    Args:
        values: The matrix, row by row.
        size: The tile size in pixels.

    Returns:
        The tile.

    Raises:
        ValueError: If `values` does not hold 16 numbers.
    """
    rows = transform_rows(values)
    reach = max(abs(rows[row][3]) for row in range(3)) or 1.0
    width, height = size[0] * 4, size[1] * 4
    image = Image.new("RGB", (width, height), (16, 22, 32))
    cell_w, cell_h = round(width * 0.19), round(height * 0.2)
    left, top = (width - 4 * cell_w) // 2, (height - 3 * cell_h) // 2
    for row in range(3):
        for column in range(4):
            shown = rows[row][column] / reach if column == 3 else rows[row][column]
            x, y = left + column * cell_w, top + row * cell_h
            image.paste(Image.new("RGB", (cell_w - 4, cell_h - 4), diverging(shown)), (x + 2, y + 2))
    return np.asarray(image.resize(size, Image.LANCZOS))


def pose_frame(values: Sequence[float], size: tuple[int, int]) -> np.ndarray:
    """Draw a camera-to-reference transform as a tile: the camera, as a frustum that reaches the
    ground, placed and aimed by the transform inside the reference frame.

    Args:
        values: The matrix, row by row (rotation in the top left 3 x 3, translation in the
            right column).
        size: The tile size in pixels.

    Returns:
        The tile.

    Raises:
        ValueError: If `values` is not a 4 x 4 transform.
    """
    rows = transform_rows(values)
    axes = [(rows[0][column], rows[1][column], rows[2][column]) for column in range(3)]   # the camera's axes, in reference coordinates
    origin = [rows[row][3] for row in range(3)]                                           # where the camera sits
    width, height = size[0] * 4, size[1] * 4
    image = Image.new("RGB", (width, height), (16, 22, 32))
    draw = ImageDraw.Draw(image)
    yaw, tilt = math.radians(28), math.radians(58)
    unit = width / 3.6                                                   # pixels per metre
    yaw_cos, yaw_sin, tilt_cos, tilt_sin = math.cos(yaw), math.sin(yaw), math.cos(tilt), math.sin(tilt)

    def project(point: Sequence[float]) -> tuple[float, float]:
        """Project a reference point (x, y on the ground, z up) onto the tile."""
        x, y, z = point
        across = x * yaw_cos - y * yaw_sin
        away = x * yaw_sin + y * yaw_cos
        return width * 0.5 + across * unit, height * 0.78 - (z * tilt_cos - away * tilt_sin) * unit

    def line(points: Sequence[Sequence[float]], colour: tuple[int, ...], thickness: int = 2) -> None:
        draw.line([project(point) for point in points], fill=colour, width=thickness, joint="curve")

    for step in (-1.0, -0.5, 0.0, 0.5, 1.0):                             # the reference frame's ground grid
        line(((step, -1, 0), (step, 1, 0)), PLOT_INK)
        line(((-1, step, 0), (1, step, 0)), PLOT_INK)
    for axis, colour in zip(((1, 0, 0), (0, 1, 0), (0, 0, 1)), AXIS_COLOURS):
        line(((0, 0, 0), axis), blend((16, 22, 32), colour, 0.55), 3)

    def placed(point: Sequence[float]) -> list[float]:
        """Map a camera-space point (x, y, z forward) to reference coordinates."""
        return [origin[index] + sum(point[column] * axes[column][index] for column in range(3)) for index in range(3)]

    if abs(axes[2][2]) > 1e-6:                                           # the frustum reaches the ground plane
        reach = origin[2] / -axes[2][2]
        corners = [placed((0.3 * across, 0.24 * up, reach)) for across, up in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        line(corners + corners[:1], (236, 128, 107), 2)
        for corner in corners:
            line((origin, corner), (236, 128, 107), 2)
    for axis, colour in zip(axes, AXIS_COLOURS):                         # the camera's own axes, where it sits
        tip = placed(tuple(0.42 * value for value in axis))
        line((origin, tip), colour, 5)
        end = project(tip)
        draw.ellipse((end[0] - 7, end[1] - 7, end[0] + 7, end[1] + 7), fill=colour)
    end = project(origin)
    draw.ellipse((end[0] - 6, end[1] - 6, end[0] + 6, end[1] + 6), fill=(236, 243, 253))
    return np.asarray(image.resize(size, Image.LANCZOS))
