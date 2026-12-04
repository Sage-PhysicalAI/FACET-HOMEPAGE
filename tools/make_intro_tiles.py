#!/usr/bin/env python3
"""Build the tile atlas of the FACET homepage's opening splash from the FACET release on the datahub.

The splash shows a wall of tiles. Each tile is one annotation product (or the source RGB) of a
released robot episode, rendered as the homepage renders it (``intro_renders.py``), so that the wall
is a contact sheet of what FACET stores: the video streams (depth, surface normals, edges, optical
flow), the Parquet records (instance tracks, the end-effector trace, the DINOv2 and CLIP token
codes, the subtask intervals, the camera pose) and the RGB frames they annotate.

The frames are drawn at random, from a fixed seed, and spread over every task of every dataset,
with real-robot data dominant:

* ABC-130K and AgiBotWorld (real robots): two episodes of each of the 96 and 83 tasks; five tiles
  per task (one RGB, four products), three quarters of the wall;
* RoboTwin (simulation): one episode of each task in both of its splits, an RGB tile and one
  product each;
* ABC-Sim (simulation), which has instructions rather than tasks: 27 episodes with as many
  different instructions, an RGB tile and two products each.

A frame is kept only if it is worth looking at: not blank, and with an end effector well inside
the image (``assess``); otherwise the next frame is drawn. A product that has nothing to show for
a frame (nothing moves, no instance is visible) gives way to another product of the same frame.
The products rotate from task to task, so that each has about as many tiles.

Outputs, written to ``homepage/assets/intro``:

* ``tiles.jpg``: the atlas. Cells of 96 x 72 px in 42 columns x 28 rows on a 4096 x 2048 px canvas
  (a power of two, so that the renderer can mipmap it);
* ``tiles-preview.js``: the same cells, in the same order, at 24 x 18 px as a WebP data URL inside
  the page, so that the wall is photographic before the atlas has arrived;
* ``tiles.json``: the product, dataset, task, episode and frame of every cell.

The frames and records the tiles are made of are kept under ``--work-dir``, so that the display
transforms can be changed and the atlas rebuilt without fetching everything again.

Usage, from the repository root (the datahub's credentials: see ``datahub.py``)::

    python3 tools/make_intro_tiles.py [--workers 12] [--resample]
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import logging
import random
import re
import sys
import traceback
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intro_renders  # noqa: E402
from datahub import DATASETS, PIXEL_FORMATS, SPLITS, Datahub, Dataset, Episode, VIDEO_FOLDERS  # noqa: E402

LOGGER = logging.getLogger("make_intro_tiles")

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "homepage"
DEFAULT_WORK_DIR = Path.home() / ".cache" / "facet-homepage" / "intro-tiles"

CELL = (96, 72)
COLS, ROWS = 42, 28                                      # 1176 cells on 4096 x 2048 px
CANVAS = (COLS * CELL[0], ROWS * CELL[1])
PREVIEW_CELL = (24, 18)
BACKDROP = (11, 15, 20)                                  # the splash's background; fills the unused canvas

LABELS = {
    "rgb": "RGB", "depth": "Depth", "normal": "Surface normal", "edge": "Edge", "optical_flow": "Optical flow",
    "instance_segmentation": "Instance tracks", "ee_trace": "EE trace", "dinov2": "DINOv2 codes", "clip": "CLIP codes",
    "subtask": "Subtask intervals", "camera_pose": "Camera pose",
}
POSE_VIEWS = ("matrix", "frame")                         # the camera pose is drawn as its matrix or as its frustum
STREAM_PRODUCTS = tuple(VIDEO_FOLDERS)                  # stored as video streams
# the products stored per frame in Parquet, with the fields of a record that a tile needs
RECORD_FIELDS = {
    "instance_segmentation": ("track_id", "bbox_xyxy_norm", "mask_height", "mask_width", "mask_rle", "visible"),
    "ee_trace": ("side", "centroid", "in_frame"),
    "dinov2": ("patch_grid_height", "patch_grid_width", "patch_tokens", "patch_codebook_size"),
    "clip": ("patch_grid_height", "patch_grid_width", "patch_tokens", "patch_codebook_size"),
    "camera_pose": (),
}
# how the plan fills the atlas: product tiles per task, episodes drawn per task
PRODUCT_SLOTS = {"ABC-130K": 4, "AgibotWorld": 4, "robotwin": 1, "abc-sim": 2}
DRAWS = {"ABC-130K": 2, "AgibotWorld": 2, "robotwin": 1, "abc-sim": 1}
ABC_SIM_UNITS = 27
POSE_EVERY = 24                                          # one camera-pose tile per this many product slots
FRAME_RANGE = (0.08, 0.92)                               # frames are drawn from this part of an episode
MIN_FRAMES = 30
EDGE_MARGIN = 0.05                                       # an end effector this close to the border does not count
MAX_DRAWS = 16                                           # frames drawn per episode slot before giving up
CLIP_REACH = 30                                          # how many frames away the nearest CLIP record may be

Tile = dict[str, Any]


@dataclass(frozen=True)
class Unit:
    """One part of the plan: the frames to draw for one task, and the tiles to make of them.

    Attributes:
        dataset: The dataset's name in ``DATASETS``.
        split: The split to draw from.
        task: The task's folder name (empty for ABC-Sim).
        slots: Which episode slot (0, 1, ...), product and view each tile shows.
    """

    dataset: str
    split: str
    task: str
    slots: tuple[tuple[int, str, str], ...]

    @property
    def draws(self) -> int:
        """Return how many episodes the unit draws."""
        return 1 + max(slot[0] for slot in self.slots)

    @property
    def key(self) -> str:
        """Return the unit's name in the work directory."""
        return re.sub(r"[^A-Za-z0-9_.=-]+", "_", f"{self.dataset}--{self.split}--{self.task or 'all'}")


def parse_args() -> argparse.Namespace:
    """Return the command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, default=12, help="how many tasks to build at once")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR, help="where the frames and records are kept")
    parser.add_argument("--seed", type=int, default=20261204, help="the seed of the random draws")
    parser.add_argument("--resample", action="store_true", help="draw the frames again instead of reusing the work directory")
    parser.add_argument("--units", type=int, default=0, help="build only the first so many units of each dataset, for trials")
    parser.add_argument("--quality", type=int, default=80, help="JPEG quality of the atlas")
    parser.add_argument("--preview-quality", type=int, default=50, help="WebP quality of the in-page preview")
    parser.add_argument("--output", type=Path, default=PAGE / "assets" / "intro", help="where to write the atlas (use another folder for trials)")
    return parser.parse_args()


# ---- the plan


def plan(hub: Datahub, limit: int) -> list[Unit]:
    """Return the units of the plan: every task of every dataset, with its tiles.

    Args:
        hub: The datahub, for the task lists.
        limit: Keep only the first so many units of each dataset (all of them if 0).

    Returns:
        The units, datasets in the order of ``DATASETS`` and tasks in the order of the datahub.
    """
    units: list[Unit] = []
    for name, dataset in DATASETS.items():
        made: list[Unit] = []
        stream = _product_stream(dataset)
        for split in SPLITS[name]:
            tasks = hub.tasks(dataset, split) if name != "abc-sim" else [""] * ABC_SIM_UNITS
            for task in tasks:
                products = [next(stream) for _ in range(PRODUCT_SLOTS[name])]
                random.Random(f"{name}|{split}|{task}").shuffle(products)
                per_episode = -(-PRODUCT_SLOTS[name] // DRAWS[name])
                slots = [(0, "rgb", "")] + [(1 + position // per_episode, product, view) for position, (product, view) in enumerate(products)]
                made.append(Unit(name, split, task, tuple(slots)))
        units.extend(made[:limit] if limit else made)
    return units


def _product_stream(dataset: Dataset) -> Any:  # noqa: ANN401 - an infinite generator
    """Yield the products in a rotation that gives each as many tiles, with the view for the camera pose.

    The camera pose is the same for every frame of a task, so it comes only every ``POSE_EVERY``
    slots, alternately as its matrix and as its frustum. ABC-Sim's release has no subtask intervals.
    """
    ordinary = [product for product in LABELS if product not in ("rgb", "camera_pose", "subtask")]
    if dataset.name != "abc-sim":
        ordinary.append("subtask")
    position = 0
    while True:
        if position % POSE_EVERY == POSE_EVERY - 1:
            yield "camera_pose", POSE_VIEWS[(position // POSE_EVERY) % 2]
        else:
            yield ordinary[position % len(ordinary)], ""
        position += 1


def _stand_ins(unit: Unit, product: str) -> list[tuple[str, str]]:
    """Return the products that may stand in for one that has nothing to show for a frame.

    A product the unit already shows is not a stand-in, so that no task shows a product twice.
    """
    shown = {slot[1] for slot in unit.slots}
    stream = _product_stream(DATASETS[unit.dataset])
    return [(candidate, view) for candidate, view in (next(stream) for _ in range(36))
            if candidate not in shown and candidate != product][:6]


# ---- drawing frames


def assess(rgb: np.ndarray, records: Sequence[dict[str, Any]], flags: dict[str, Any]) -> list[str]:
    """Return why a frame does not qualify for a tile: an empty list if it does.

    Args:
        rgb: The frame.
        records: The frame's end-effector records.
        flags: The release row's top-level flags, such as ``valid_frame``.

    Returns:
        The reasons the frame is rejected.
    """
    reasons: list[str] = []
    luminance = rgb.astype(np.float32).mean(axis=2)
    if luminance.std() < 18:
        reasons.append("flat")
    mean = float(luminance.mean())
    if not 14 <= mean <= 232:
        reasons.append("too dark" if mean < 14 else "too bright")
    if (luminance < 6).mean() > 0.5:
        reasons.append("mostly black")
    if np.abs(np.diff(luminance, axis=1)).mean() < 1.2:
        reasons.append("blank")
    if flags.get("valid_frame") is False or flags.get("valid_video_frame") is False:
        reasons.append("an invalid frame")
    height, width = rgb.shape[:2]
    inside = [record for record in records
              if record["in_frame"] and EDGE_MARGIN * width <= record["centroid"][0] < (1 - EDGE_MARGIN) * width
              and EDGE_MARGIN * height <= record["centroid"][1] < (1 - EDGE_MARGIN) * height]
    if not inside:
        reasons.append("no end effector in the image")
    return reasons


def _jsonable(value: Any) -> Any:
    """Return a value with its bytes as base64, so that it can be stored as JSON."""
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    return value


def _save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_jsonable(value)), encoding="utf-8")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _video_frame(hub: Datahub, dataset: Dataset, product: str, unit: Unit, episode: Episode, frame: int, schema: str) -> np.ndarray:
    """Return one frame of a task's RGB video (``rgb``) or of one of its product videos."""
    index = episode.video_frame(frame, dataset.fps)
    if product == "rgb":
        key = dataset.source_video(unit.split, unit.task, schema, episode.shard)
    else:
        key = dataset.product_video(product, unit.split, unit.task, schema, episode.shard)
    return hub.frame(key, index, dataset.fps, dataset.size, PIXEL_FORMATS.get(product, "rgb24"))


def _ee_records(hub: Datahub, dataset: Dataset, unit: Unit, episode: Episode, frame: int, schema: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Return the frame's end-effector records, those of the frames around it, and the row's flags.

    Raises:
        LookupError: If the release holds no end-effector row for the frame.
    """
    root = dataset.release_root("ee_trace", unit.split, unit.task, schema)
    column = f"observation.ee_trace.{dataset.camera}"
    location = hub.locate(dataset, root, episode.index, frame)
    row = None if location is None else hub.row(location, column, RECORD_FIELDS["ee_trace"], extra=("valid_frame", "valid_video_frame", "episode_index"))
    if row is None:
        raise LookupError(f"no end-effector row for episode {episode.index}, frame {frame}")
    flags = {key: value for key, value in row.items() if key != column}
    window = []
    if location is not None:
        window = [record for item in hub.rows(location, column, RECORD_FIELDS["ee_trace"], extra=("episode_index",),
                                              before=intro_renders.TRACE_BEFORE, after=intro_renders.TRACE_AFTER)
                  if item["episode_index"] == episode.index for record in item[column]]
    return row[column], window, flags


def fetch_product(hub: Datahub, unit: Unit, episode: Episode, frame: int, schema: str, product: str, folder: Path) -> None:
    """Fetch what a tile of `product` shows for one frame and keep it in the frame's folder.

    Video products are kept as PNG (depth as uint16 codes in a NumPy file), records as JSON.

    Args:
        hub: The datahub.
        unit: The unit the frame belongs to.
        episode: The frame's episode.
        frame: The frame's number in the episode.
        schema: The task's camera schema.
        product: The product; ``rgb`` is the source frame.
        folder: The frame's folder in the work directory.

    Raises:
        LookupError: If the release holds no such product for the frame.
        RuntimeError: If the datahub cannot be read.
    """
    dataset = DATASETS[unit.dataset]
    if product == "depth":
        target = folder / "depth.npy"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            np.save(target, _video_frame(hub, dataset, "depth", unit, episode, frame, schema))
        return
    if product == "rgb" or product in STREAM_PRODUCTS:
        target = folder / f"{product}.png"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(_video_frame(hub, dataset, product, unit, episode, frame, schema)).save(target)
        return
    target = folder / f"{product}.json"
    if target.exists():
        return
    value: Any
    if product == "subtask":
        root = dataset.release_root("subtask", unit.split, unit.task, schema)
        intervals = [row for key, _ in hub.list(root + "meta/") if key.endswith(".parquet")
                     for row in hub.table(key, ["episode_index", "start_frame", "end_frame"]) if row["episode_index"] == episode.index]
        if not intervals:
            raise LookupError("the episode has no subtask interval")
        value = {"intervals": sorted(intervals, key=lambda row: row["start_frame"]), "frames": episode.frames}
    else:
        root = dataset.release_root(product, unit.split, unit.task, schema)
        column = f"observation.{product}.{dataset.camera}"
        if product == "clip":                             # the CLIP codes come at 2 Hz: take the nearest frame's
            location = hub.nearest(dataset, root, episode.index, frame, CLIP_REACH)
        else:
            location = hub.locate(dataset, root, episode.index, frame)
        row = None if location is None else hub.row(location, column, RECORD_FIELDS[product])
        value = row[column] if row else None
        if product in ("dinov2", "clip"):
            value = value[0] if value else None
        if not value:
            raise LookupError(f"no {product} record for the frame")
    _save_json(target, value)


def render_product(product: str, view: str, folder: Path, size: tuple[int, int]) -> np.ndarray:
    """Return the tile a product makes of the frame whose material lies in `folder`.

    Args:
        product: The product; ``rgb`` is the source frame.
        view: Which camera-pose tile to draw: ``matrix`` or ``frame``.
        folder: The frame's folder in the work directory.
        size: The tile size in pixels, as (width, height).

    Returns:
        The tile.

    Raises:
        ValueError: If the frame has nothing to show for the product.
        LookupError: If the material was not fetched.
    """
    renders = intro_renders
    if product == "depth":
        path = folder / "depth.npy"
        if not path.exists():
            raise LookupError("depth was not fetched")
        return renders.depth(np.load(path), size)
    if product == "rgb" or product in STREAM_PRODUCTS:
        path = folder / f"{product}.png"
        if not path.exists():
            raise LookupError(f"{product} was not fetched")
        frame = np.asarray(Image.open(path).convert("RGB"))
        return {"rgb": renders.rgb, "normal": renders.normal, "edge": renders.edge, "optical_flow": renders.flow}[product](frame, size)
    path = folder / f"{product}.json"
    if not path.exists():
        raise LookupError(f"{product} was not fetched")
    value = _load_json(path)
    if product == "instance_segmentation":
        return renders.instance(_frame(folder), value, size)
    if product == "ee_trace":
        return renders.ee_trace(_frame(folder), value["records"], value["trace"], size)
    if product in ("dinov2", "clip"):
        return renders.token_grid(value["patch_tokens"], (value["patch_grid_height"], value["patch_grid_width"]), value["patch_codebook_size"], size)
    if product == "camera_pose":
        return renders.pose_frame(value, size) if view == "frame" else renders.pose_matrix(value, size)
    if product == "subtask":
        return renders.subtask(value["intervals"], value["frames"], _load_json(folder / "sample.json")["frame"], size)
    raise ValueError(f"unknown product {product}")


def _frame(folder: Path) -> np.ndarray:
    """Return the frame's RGB image from its folder.

    Raises:
        LookupError: If the frame was not fetched.
    """
    path = folder / "rgb.png"
    if not path.exists():
        raise LookupError("the RGB frame was not fetched")
    return np.asarray(Image.open(path).convert("RGB"))


def _draw(hub: Datahub, dataset: Dataset, unit: Unit, rng: random.Random, candidates: Sequence[Episode],
          folder: Path, schema: str, seed: int) -> dict[str, Any]:
    """Draw frames of the task at random until one qualifies, then keep its RGB frame and end-effector records.

    Args:
        hub: The datahub.
        dataset: The dataset.
        unit: The unit the frame belongs to.
        rng: The unit's random generator.
        candidates: The released episodes to draw from.
        folder: Where to keep the frame.
        schema: The task's camera schema.
        seed: The seed of the random draws, recorded with the frame.

    Returns:
        What the frame's folder records about the frame, with the number of draws it took.

    Raises:
        LookupError: If no frame of ``MAX_DRAWS`` qualifies.
    """
    reasons: Counter[str] = Counter()
    for attempt in range(MAX_DRAWS):
        episode = rng.choice(candidates)
        frame = int(rng.uniform(*FRAME_RANGE) * episode.frames)
        try:
            rgb = _video_frame(hub, dataset, "rgb", unit, episode, frame, schema)
            records, trace, flags = _ee_records(hub, dataset, unit, episode, frame, schema)
        except (LookupError, RuntimeError) as error:
            reasons[error.__class__.__name__] += 1
            continue
        rejected = assess(rgb, records, flags)
        if rejected:
            reasons["+".join(rejected)] += 1
            continue
        folder.mkdir(parents=True, exist_ok=True)
        Image.fromarray(rgb).save(folder / "rgb.png")
        _save_json(folder / "ee_trace.json", {"records": records, "trace": trace})
        sample = {"dataset": unit.dataset, "split": unit.split, "task": unit.task, "instruction": episode.instruction,
                  "episode": episode.index, "frames": episode.frames, "camera": dataset.camera, "frame": frame,
                  "shard": episode.shard, "schema": schema, "seed": seed}
        _save_json(folder / "sample.json", sample)
        return {**sample, "draws": attempt + 1}
    raise LookupError(f"no frame of {MAX_DRAWS} qualified: {dict(reasons)}")


def build_unit(unit: Unit, work_dir: Path, seed: int) -> dict[str, Any]:
    """Draw a unit's frames, fetch what its tiles show and keep it all under the work directory.

    Runs in a worker process.

    Args:
        unit: The unit to build.
        work_dir: The work directory.
        seed: The seed of the random draws.

    Returns:
        The unit's result: its frames and its tiles.

    Raises:
        LookupError: If the task holds no released episode or no frame qualifies.
        RuntimeError: If the worker was not started or the datahub cannot be read.
    """
    hub = _HUB
    if hub is None:
        raise RuntimeError("the worker was not started")
    dataset = DATASETS[unit.dataset]
    rng = random.Random(f"{seed}|{unit.dataset}|{unit.split}|{unit.task}")
    folder = work_dir / unit.key
    schema = hub.schema(dataset.release_root("depth", unit.split, unit.task))
    episodes = [episode for episode in hub.episodes(dataset, unit.split, unit.task, schema) if episode.frames >= MIN_FRAMES]
    released = hub.released_episodes(dataset.release_root("ee_trace", unit.split, unit.task, schema))
    candidates = [episode for episode in episodes if episode.index in released]
    if not candidates:
        raise LookupError(f"{dataset.name}/{unit.task or unit.split} holds no released episode")
    samples: list[dict[str, Any]] = []
    for slot in range(unit.draws):
        fresh = [episode for episode in candidates if episode.index not in {sample["episode"] for sample in samples}]
        samples.append(_draw(hub, dataset, unit, rng, fresh or candidates, folder / str(slot), schema, seed))
    tiles: list[dict[str, Any]] = []
    for slot, product, view in unit.slots:
        episode = next(episode for episode in episodes if episode.index == samples[slot]["episode"])
        stand_ins = [] if product == "rgb" else _stand_ins(unit, product)
        attempts: list[str] = []
        image: np.ndarray | None = None
        while True:
            try:
                fetch_product(hub, unit, episode, samples[slot]["frame"], schema, product, folder / str(slot))
                image = render_product(product, view, folder / str(slot), CELL)
            except (ValueError, LookupError) as error:              # nothing to show: another product stands in
                attempts.append(f"{product}: {error}")
                if not stand_ins:
                    LOGGER.warning("%s, slot %d: no tile (%s)", unit.key, slot, "; ".join(attempts))
                    break
                product, view = stand_ins.pop(0)
            else:
                if attempts:
                    LOGGER.info("%s, slot %d: %s stood in (%s)", unit.key, slot, product, "; ".join(attempts))
                break
        if image is None:
            continue
        path = folder / "tiles" / f"{len(tiles)}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(image).save(path)
        tiles.append({"slot": slot, "product": product, "view": view, "label": LABELS[product] + (f" ({view})" if view else ""),
                      "storage": "source" if product == "rgb" else "video" if product in STREAM_PRODUCTS else "parquet",
                      "dataset": unit.dataset, "kind": dataset.kind, "split": unit.split, "task": unit.task,
                      "instruction": samples[slot]["instruction"], "episode": samples[slot]["episode"], "camera": dataset.camera,
                      "frame": samples[slot]["frame"], "file": str(path.relative_to(work_dir))})
    result = {"unit": unit.key, "dataset": unit.dataset, "kind": dataset.kind, "split": unit.split, "task": unit.task,
              "samples": samples, "tiles": tiles}
    _save_json(folder / "result.json", result)
    return result


_HUB: Datahub | None = None


def _start_worker(cache_dir: Path) -> None:
    """Start a worker process with its own datahub connection."""
    global _HUB
    _HUB = Datahub(cache_dir)


def build_all(units: Sequence[Unit], work_dir: Path, seed: int, workers: int, resample: bool) -> list[dict[str, Any]]:
    """Return every unit's result, building those the work directory does not hold yet."""
    results: list[dict[str, Any]] = []
    pending: list[Unit] = []
    for unit in units:
        path = work_dir / unit.key / "result.json"
        if path.exists() and not resample:
            results.append(_load_json(path))
        else:
            pending.append(unit)
    LOGGER.info("%d units: %d kept from the work directory, %d to build", len(units), len(results), len(pending))
    if not pending:
        return results
    failures = 0
    with ProcessPoolExecutor(max_workers=workers, initializer=_start_worker, initargs=(work_dir / "cache",)) as pool:
        futures = {pool.submit(build_unit, unit, work_dir, seed): unit for unit in pending}
        for done, future in enumerate(as_completed(futures), start=1):
            try:
                results.append(future.result())
            except Exception as error:  # noqa: BLE001 - a unit that cannot be built must not stop the others
                failures += 1
                LOGGER.error("%s failed: %s\n%s", futures[future].key, error, traceback.format_exc(limit=2))
            if done % 25 == 0 or done == len(pending):
                LOGGER.info("built %d of %d units (%d failed)", done, len(pending), failures)
    return results


# ---- the atlas


def compose(tiles: Sequence[Tile]) -> tuple[Image.Image, Image.Image]:
    """Lay the tiles out in order on the atlas and on the preview sheet.

    Args:
        tiles: The tiles, each with an ``image``.

    Returns:
        The atlas and the preview sheet.

    Raises:
        ValueError: If the tiles do not fit the atlas.
    """
    if len(tiles) > COLS * ROWS:
        raise ValueError(f"{len(tiles)} tiles do not fit the {COLS} x {ROWS} atlas")
    atlas = Image.new("RGB", CANVAS, BACKDROP)
    preview = Image.new("RGB", (COLS * PREVIEW_CELL[0], ROWS * PREVIEW_CELL[1]), BACKDROP)
    for index, tile in enumerate(tiles):
        image = tile["image"]
        atlas.paste(image, ((index % COLS) * CELL[0], (index // COLS) * CELL[1]))
        preview.paste(image.resize(PREVIEW_CELL, Image.LANCZOS), ((index % COLS) * PREVIEW_CELL[0], (index // COLS) * PREVIEW_CELL[1]))
    return atlas, preview


def write_preview(path: Path, sheet: Image.Image, quality: int) -> int:
    """Write the preview sheet as `tiles-preview.js` and return the size of the file in bytes.

    The script sets ``window.FACET_INTRO_PREVIEW`` to the sheet as a data URL together with
    its own layout, so that intro.js needs no other number from this build.

    Args:
        path: Where to write the script.
        sheet: The preview sheet.
        quality: WebP quality.
    """
    buffer = io.BytesIO()
    sheet.save(buffer, "WEBP", quality=quality, method=6)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    width, height = sheet.size
    header = (
        "/* FACET homepage - opening splash: preview of the tile atlas, shipped inside the page.\n\n"
        f"   A {PREVIEW_CELL[0]} x {PREVIEW_CELL[1]} px copy of every cell of assets/intro/tiles.jpg ({width} x {height} px WebP)\n"
        "   in the atlas's order, as a data URL with its layout. intro.js draws it from its first frame, so the wall\n"
        "   is photographic without waiting for the network, and swaps in the full atlas once that has arrived.\n\n"
        "   GENERATED FILE - rebuild with tools/make_intro_tiles.py. */\n"
        "window.FACET_INTRO_PREVIEW = { src: \"data:image/webp;base64,"
    )
    layout = f'\", cols: {COLS}, cellW: {PREVIEW_CELL[0]}, cellH: {PREVIEW_CELL[1]}, width: {width}, height: {height} }};\n'
    path.write_text(header + encoded + layout, encoding="ascii")
    return path.stat().st_size


def write_sheets(tiles: Sequence[Tile], folder: Path) -> None:
    """Write a contact sheet per product and per dataset, to look the tiles over."""
    per_row = 24
    groups: dict[str, list[Tile]] = {}
    for tile in tiles:
        groups.setdefault(f"product {tile['product']}", []).append(tile)
        groups.setdefault(f"dataset {tile['dataset']}", []).append(tile)
    folder.mkdir(parents=True, exist_ok=True)
    for name, group in groups.items():
        sheet = Image.new("RGB", (per_row * CELL[0], -(-len(group) // per_row) * CELL[1]), BACKDROP)
        for index, tile in enumerate(group):
            sheet.paste(tile["image"], ((index % per_row) * CELL[0], (index // per_row) * CELL[1]))
        sheet.save(folder / (name.replace(" ", "_") + ".png"))


def main() -> None:
    """Plan the tiles, build them from the datahub and write the atlas, the preview and the manifest."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(process)d %(levelname)s %(message)s", datefmt="%H:%M:%S")
    args = parse_args()
    LOGGER.info("work directory: %s", args.work_dir)
    units = plan(Datahub(args.work_dir / "cache"), args.units)
    LOGGER.info("plan: %d units, %d tiles", len(units), sum(len(unit.slots) for unit in units))
    results = build_all(units, args.work_dir, args.seed, args.workers, args.resample)
    order = {unit.key: index for index, unit in enumerate(units)}   # the plan's order, whatever order the workers finish in
    results.sort(key=lambda result: order.get(result["unit"], len(order)))
    tiles: list[Tile] = []
    for result in results:
        for tile in result["tiles"]:
            path = args.work_dir / tile.pop("file")
            tiles.append({**tile, "image": Image.open(path).convert("RGB")})
    if not tiles:
        raise SystemExit("no tile was built")
    atlas, preview = compose(tiles)
    folder = args.output
    folder.mkdir(parents=True, exist_ok=True)
    atlas.save(folder / "tiles.jpg", "JPEG", quality=args.quality, optimize=True, progressive=True)
    preview_size = write_preview(folder / "tiles-preview.js", preview, args.preview_quality)
    for index, tile in enumerate(tiles):
        tile.update({"index": index, "col": index % COLS, "row": index // COLS})
    manifest = {
        "cell_w": CELL[0], "cell_h": CELL[1], "cols": COLS, "rows": ROWS, "canvas": list(CANVAS), "seed": args.seed,
        "preview": {"cell_w": PREVIEW_CELL[0], "cell_h": PREVIEW_CELL[1], "cols": COLS, "canvas": list(preview.size)},
        "tiles": [{key: value for key, value in tile.items() if key != "image"} for tile in tiles],
    }
    (folder / "tiles.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    write_sheets(tiles, args.work_dir / "sheets")
    real = sum(1 for tile in tiles if tile["kind"] == "real")
    LOGGER.info("%d tiles from %d units: %d real-robot, %d simulation", len(tiles), len(results), real, len(tiles) - real)
    LOGGER.info("datasets: %s", ", ".join(f"{name} {count}" for name, count in Counter(tile["dataset"] for tile in tiles).most_common()))
    LOGGER.info("products: %s", ", ".join(f"{label} {count}" for label, count in Counter(tile["label"] for tile in tiles).most_common()))
    LOGGER.info("wrote tiles.jpg (%d KB), tiles-preview.js (%d KB), tiles.json; contact sheets in %s",
                (folder / "tiles.jpg").stat().st_size // 1024, preview_size // 1024, args.work_dir / "sheets")


if __name__ == "__main__":
    main()
