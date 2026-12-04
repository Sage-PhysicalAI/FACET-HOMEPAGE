#!/usr/bin/env python3
"""Display transforms of the FACET release for small tiles: every stored product as an RGB image.

The transforms follow the homepage's overview figure (``assets/hero.jpg``), adapted to the tiles
of 40 x 30 px on the opening splash's wall:

* depth: the 12-bit codes (millimetres) through the Turbo colormap, dark for near and red for far,
  stretched over the depths the frame holds;
* surface normals: the stored encoding with its blue channel inverted, as the viewer shows them;
* edges: thresholded and thickened, so that the lines survive the reduction;
* optical flow: what stands still is dark, what moves is bright;
* instance tracks: every visible mask as a solid colour over the RGB;
* the end-effector trace: where each end effector went around the frame, as a coloured curve, and
  where it is now;
* the DINOv2 and CLIP token codes: one colour per patch, its hue a hash of its code, as a smooth
  colour field; CLIP's coarser patches show as soft dots on a darker field.

Every function returns a uint8 RGB array of the tile's size, and raises ``ValueError`` when the
frame holds nothing to show, so that the caller can show another product instead.
"""

from __future__ import annotations

import base64
from collections.abc import Sequence
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BACKDROP = (11, 15, 20)                     # the splash's background; for pixels without a value
DEPTH_VALID = (20, 4000)                    # 12-bit depth codes outside this range are missing
DEPTH_FAR = 0.9                             # where the depth range ends on the colormap, short of its darkest red
EDGE_THRESHOLD = 56                         # the stored edges are anti-aliased gray levels
FLOW_NOISE = 8.0                            # magnitudes up to this are compression noise
FLOW_FLOOR_CAP = 48.0                       # the smallest magnitude that is stretched to full brightness
FLOW_MOTION = 0.08                          # the share of the frame that must move, and half of it clearly
FLOW_BACKGROUND = (8, 10, 22)               # what stands still
MASK_ALPHA = 0.78
TRACE_BEFORE, TRACE_AFTER = 240, 80         # the frames of the end-effector trace around the frame
TRACE_COLOURS = {"left_ee": ((30, 80, 230), (90, 230, 250)), "right_ee": ((250, 150, 30), (235, 40, 40))}   # oldest, newest
MARKER_COLOUR = (255, 255, 255)
CODE_SATURATION, CODE_VALUE = 0.55, 0.95
PADDING_COLOUR = (242, 109, 161)            # the patches that pad the token grid to its input size
GOLDEN_RATIO = 0.61803398875
FIELD_BLUR = 0.7                            # in patches: how soft the DINOv2 colour field is
DOT_FIELD_BLUR = 2.2                        # in patches: how soft the field under CLIP's dots is
DOT_FIELD_SHADE = 0.45                      # how dark that field is, next to the dots
DOT_SIGMA = 0.26                            # in patches: the radius of CLIP's dots
TRACK_COLOURS = ((230, 60, 220), (120, 230, 60), (240, 70, 60), (60, 200, 235), (250, 220, 60),
                 (255, 140, 40), (150, 110, 240), (60, 220, 170), (255, 90, 180), (200, 220, 60))
SUPERSAMPLE = 4                             # overlays are drawn at this many times the tile's size, then reduced

# Google's Turbo colormap, every eighth entry of the 256-entry table, as 33 RGB triples
TURBO = np.frombuffer(base64.b64decode("MBI7OSpzQECiRFbHRmvjRoD2QpT/N6j6KLzrHM3YGN3CH+mvMvKYTvl9bf5ii/9LpPw8ufY1zew039837s86+L45/aw0/pYr+34h9GYX61AO3z8I0C8FviECqRYBkgsBegQD"), dtype=np.uint8).reshape(33, 3)


def shrink(image: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Reduce an RGB frame to a tile's size, with antialiasing."""
    resized = Image.fromarray(np.ascontiguousarray(image, dtype=np.uint8)).resize(size, Image.LANCZOS)
    return np.asarray(resized)


def turbo(share: np.ndarray) -> np.ndarray:
    """Map values in [0, 1] through the Turbo colormap.

    Args:
        share: Where each value lies between the colormap's two ends.

    Returns:
        Colors of the same shape with a trailing axis of three, as uint8.
    """
    position = np.clip(share, 0, 1) * 32
    low = np.floor(position).astype(np.int64)
    high = np.minimum(low + 1, 32)
    mix = (position - low)[..., None]
    colours = TURBO[low].astype(np.float32) * (1 - mix) + TURBO[high].astype(np.float32) * mix
    return colours.round().astype(np.uint8)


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
    low, high = np.percentile(values[valid], (2, 98))
    if high - low < 0.25 * high:                               # a flat scene: keep a span around it anyway
        middle = (low + high) / 2
        low, high = middle - 0.125 * high, middle + 0.125 * high
    share = np.clip((values.astype(np.float32) - low) / (high - low), 0, 1) * DEPTH_FAR
    image = turbo(share)
    image[~valid] = BACKDROP
    return shrink(image, size)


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
    """Return a stored optical-flow frame as a tile: what stands still is dark, what moves is bright.

    Args:
        frame: The stored colour visualisation (hue the direction, brightness the magnitude).
        size: The tile size in pixels, as (width, height).

    Returns:
        The tile.

    Raises:
        ValueError: If too little of the frame moves, which would leave the tile almost dark.
    """
    magnitude = frame.max(axis=2).astype(np.float32)
    moving = magnitude[magnitude > FLOW_NOISE]
    if moving.size < FLOW_MOTION * magnitude.size:
        raise ValueError("hardly anything moves in the frame")
    cap = max(float(np.percentile(moving, 98)), FLOW_FLOOR_CAP)
    if (magnitude >= 0.35 * cap).mean() < 0.5 * FLOW_MOTION:
        raise ValueError("only a corner of the frame moves")
    share = np.clip((frame.astype(np.float32) - 0.2 * cap) / (0.8 * cap), 0, 1) ** 0.75
    tile = share * 255
    tile[magnitude <= FLOW_NOISE] = FLOW_BACKGROUND
    return shrink(tile.round().astype(np.uint8), size)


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
    """Return a frame's instance tracks as a tile: every visible mask as a solid colour over the frame.

    Args:
        rgb: The frame.
        records: The frame's instance records: ``track_id``, ``bbox_xyxy_norm``,
            ``mask_height``, ``mask_width``, ``mask_rle`` (base64) and ``visible``.
        size: The tile size in pixels, as (width, height).

    Returns:
        The tile.

    Raises:
        ValueError: If no instance is visible in the frame, or a mask does not fit the frame.
    """
    large = (size[0] * SUPERSAMPLE, size[1] * SUPERSAMPLE)
    tile = shrink(rgb, large).astype(np.float32)
    shown = 0
    for record in sorted((record for record in records if record["visible"]), key=_box_area):
        if _box_area(record) < 0.0005:                          # a speck: too small to paint
            continue
        mask = decode_mask(base64.b64decode(record["mask_rle"]), record["mask_height"], record["mask_width"])
        if mask.shape != rgb.shape[:2]:
            raise ValueError(f"the mask is {mask.shape[1]} x {mask.shape[0]}, the frame {rgb.shape[1]} x {rgb.shape[0]}")
        coverage = np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).resize(large, Image.BOX)).astype(np.float32) / 255
        colour = np.array(TRACK_COLOURS[record["track_id"] % len(TRACK_COLOURS)], dtype=np.float32)
        alpha = MASK_ALPHA * coverage[..., None]
        tile = tile * (1 - alpha) + colour * alpha
        shown += 1
    if shown == 0:
        raise ValueError("no instance is visible in the frame")
    return shrink(tile.round().astype(np.uint8), size)


def _box_area(record: dict[str, Any]) -> float:
    """Return the area of a record's normalised xyxy box."""
    box = record["bbox_xyxy_norm"]
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def ee_trace(rgb: np.ndarray, records: Sequence[dict[str, Any]], trace: Sequence[dict[str, Any]], size: tuple[int, int]) -> np.ndarray:
    """Return a frame's end-effector trace as a tile: the path of each end effector around the frame
    as a curve that shades from its oldest to its newest point, and where it is now.

    Args:
        rgb: The frame.
        records: The frame's end-effector records: ``side``, ``centroid`` and ``in_frame``.
        trace: The same records of the frames before it, in order.
        size: The tile size in pixels, as (width, height).

    Returns:
        The tile.

    Raises:
        ValueError: If no end effector is in the frame.
    """
    height, width = rgb.shape[:2]
    scale = SUPERSAMPLE
    image = Image.fromarray(shrink(rgb, (size[0] * scale, size[1] * scale)))
    draw = ImageDraw.Draw(image, "RGBA")
    line = max(3, round(size[0] * scale * 0.055))
    shown = 0
    for side, (oldest, newest) in TRACE_COLOURS.items():
        now = [record for record in records if record["side"] == side]
        runs: list[list[dict[str, Any]]] = [[]]
        for record in [record for record in trace if record["side"] == side] + now:
            if record["in_frame"]:
                runs[-1].append(record)
            elif len(runs[-1]) > 1:
                runs.append([])
        for run in runs:
            if len(run) < 2:
                continue
            points = [(record["centroid"][0] / width * size[0] * scale, record["centroid"][1] / height * size[1] * scale) for record in run]
            draw.line(points, fill=(20, 24, 36, 230), width=line + 2, joint="curve")       # a dark rim keeps the curve apart from the frame
            for index in range(len(points) - 1):
                share = index / max(1, len(points) - 2)
                colour = tuple(round(a + (b - a) * share) for a, b in zip(oldest, newest))
                draw.line(points[index:index + 2], fill=colour + (255,), width=line)
        for record in now:
            if record["in_frame"]:
                x, y = record["centroid"][0] / width * size[0] * scale, record["centroid"][1] / height * size[1] * scale
                radius = size[0] * scale * 0.065
                draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=newest + (255,))
                draw.ellipse((x - radius * 0.55, y - radius * 0.55, x + radius * 0.55, y + radius * 0.55), fill=MARKER_COLOUR + (255,))
                shown += 1
    if shown == 0:
        raise ValueError("no end effector is in the frame")
    return np.asarray(image.resize(size, Image.LANCZOS))


def hsv_to_rgb(hue: np.ndarray, saturation: float, value: float) -> np.ndarray:
    """Return colors from hues in [0, 1) at one saturation and value, as float RGB in [0, 1]."""
    sector = np.floor(hue * 6).astype(np.int64) % 6
    fraction = hue * 6 - np.floor(hue * 6)
    low = value * (1 - saturation)
    falling = value * (1 - saturation * fraction)
    rising = value * (1 - saturation * (1 - fraction))
    red = np.choose(sector, [value, falling, low, low, rising, value])
    green = np.choose(sector, [rising, value, value, falling, low, low])
    blue = np.choose(sector, [low, low, rising, value, value, falling])
    return np.stack([red, green, blue], axis=-1)


def dominant(codes: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Return the codes with each patch taking the most common code among its neighbours and itself.

    A region that mostly holds one code (an object) grows to its edges that way, and the colour
    field shows it as one patch of colour instead of a speckled one.

    Args:
        codes: The grid of codes.
        valid: Which of them are codes rather than padding.

    Returns:
        The grid of the locally most common codes.
    """
    grown = codes.copy()
    for line in range(codes.shape[0]):
        for column in range(codes.shape[1]):
            window = valid[max(0, line - 1):line + 2, max(0, column - 1):column + 2]
            picks = codes[max(0, line - 1):line + 2, max(0, column - 1):column + 2][window]
            if len(picks):
                values, counts = np.unique(picks, return_counts=True)
                grown[line, column] = values[np.argmax(counts)]
    return grown


def token_grid(tokens: Sequence[int], grid: Sequence[int], codebook: int, size: tuple[int, int], dots: bool = False) -> np.ndarray:
    """Return a frame's token codes as a tile: a smooth colour field with one colour per patch.

    Args:
        tokens: The codes, row by row.
        grid: The grid's height and width, padding included.
        codebook: The number of codes the tokenizer has; codes at or above it are padding.
        size: The tile size in pixels, as (width, height).
        dots: Whether to show each patch as a soft bright dot on a darker field (CLIP, whose
            patches are few).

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
    valid = codes < codebook
    codes = dominant(codes, valid)
    hue = (codes * GOLDEN_RATIO) % 1.0
    colours = hsv_to_rgb(hue, CODE_SATURATION, CODE_VALUE)
    if not valid.all():                                        # padding inside the rows: the colour around it
        colours[~valid] = colours[valid].mean(axis=0)
    unit = 16                                                  # pixels per patch while the field is built
    large = (size[0] * SUPERSAMPLE, size[1] * SUPERSAMPLE)
    field = Image.fromarray(np.round(colours * 255).astype(np.uint8))
    field = field.resize((codes.shape[1] * unit, codes.shape[0] * unit), Image.BICUBIC)
    if not dots:
        field = field.filter(ImageFilter.GaussianBlur(FIELD_BLUR * unit)).resize(large, Image.LANCZOS)
        return np.asarray(field.resize(size, Image.LANCZOS))
    field = field.filter(ImageFilter.GaussianBlur(DOT_FIELD_BLUR * unit)).resize(large, Image.LANCZOS)
    base = np.asarray(field).astype(np.float32) * DOT_FIELD_SHADE
    # one soft dot per patch: where a dot is strongest, its colour shows
    columns, lines = np.meshgrid((np.arange(large[0]) + 0.5) / large[0] * codes.shape[1],
                                 (np.arange(large[1]) + 0.5) / large[1] * codes.shape[0])
    glow = np.zeros(base.shape[:2], dtype=np.float32)
    tint = np.zeros(base.shape, dtype=np.float32)
    for line in range(codes.shape[0]):
        for column in range(codes.shape[1]):
            weight = np.exp(-((columns - column - 0.5) ** 2 + (lines - line - 0.5) ** 2) / (2 * DOT_SIGMA ** 2))
            stronger = weight > glow
            glow = np.maximum(glow, weight)
            tint[stronger] = colours[line, column] * 255
    dots_rgb = tint + (255 - tint) * 0.35                      # lighter than pure, so that the dots stand out
    image = base * (1 - glow[..., None]) + dots_rgb * glow[..., None]
    return np.asarray(Image.fromarray(image.round().astype(np.uint8)).resize(size, Image.LANCZOS))


def rgb(frame: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Return a source RGB frame as a tile."""
    return shrink(frame, size)
