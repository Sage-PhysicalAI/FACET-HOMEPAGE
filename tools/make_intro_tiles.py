#!/usr/bin/env python3
"""Build the tile atlas of the FACET homepage's opening splash from the FACET release on the datahub.

The splash shows a wall of tiles for fifteen seconds, and no two of them show the same picture.
Each tile is one annotation product (or the source RGB) of one randomly drawn frame of a released
robot episode, rendered the way the homepage's overview figure shows that product
(``intro_renders.py``), so that the wall is a contact sheet of what FACET stores: the video streams
(depth, surface normals, edges, optical flow), the Parquet records (instance tracks, the
end-effector trace, the DINOv2 and CLIP token codes) and the RGB frames they annotate.

The wall has a tile for every place the camera can see, so the atlas has a cell for each of them,
laid out as the wall is: a row of cells for a row of tiles, and a cell as large as its tiles are on
screen when the wall is drawn at its largest, 1920 x 1080 (``intro_wall.py`` repeats intro.js's
geometry for the build). Which wall tile shows which picture is drawn at random, so that the
datasets and the products are mixed over the wall. The frames are drawn from a fixed seed, thirteen
sixteenths of them from real robots:

* ABC-130K (seven tiles in sixteen) and AgiBotWorld (six): every task once, the rest drawn at
  random; for each tile one of the task's video chunks is drawn, then an episode of the chunk,
  then a frame;
* RoboTwin (two in sixteen) and ABC-Sim (one), simulation: tasks, chunks, episodes and frames all
  drawn at random.

A frame is kept only if it is worth looking at: not blank, and with an end effector well inside
the image (``assess``); otherwise the next frame is drawn. The products are spread over the tiles
in the proportions
rgb : depth : normal : edge : flow : instance : ee : dinov2 : clip = 3 : 2 : 2 : 2 : 2 : 2 : 2 : 1 : 1,
shuffled per dataset; a product that has nothing to show for its
frame (nothing moves, no instance is visible) gives way to another product of the same frame.
ABC-130K keeps to few surface normals (``RATIOS``): one camera over one table makes them all but
the same picture.

Outputs, written to ``homepage/assets/intro``:

* ``tiles.jpg``: the atlas, 2880 x 1388 px (about 800 KB). A cell is as large as its tile is on
  screen at 1920 x 1080: 240 x 208 px in the nearest row, where the tiles are largest, 20 x 8 px
  in the farthest, where they are thin strips; so no tile is enlarged by more than a little,
  whatever the wave does to it;
* ``tiles-preview.js``: the same pictures, at 12 x 9 px each, as a WebP data URL (about 95 KB)
  inside the page, so that the wall is photographic before the atlas has arrived;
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
import math
import random
import shutil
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
import intro_wall  # noqa: E402
from datahub import DATASETS, PIXEL_FORMATS, SPLITS, Datahub, Dataset, Episode, VIDEO_FOLDERS  # noqa: E402

LOGGER = logging.getLogger("make_intro_tiles")

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "homepage"
DEFAULT_WORK_DIR = Path.home() / ".cache" / "facet-homepage" / "intro-tiles"

# The wall is laid out as intro.js lays it out (intro_wall.py): one cell for every tile, in the
# wall's order, a row of cells for a row of tiles, each as large as its tiles are on screen.
WALL_ROWS, ATLAS_WIDTH, ATLAS_HEIGHT = intro_wall.size_cells(intro_wall.wall_rows())
ATLAS_SIZE = (ATLAS_WIDTH, ATLAS_HEIGHT)
COUNT = intro_wall.count(WALL_ROWS)
ROW_OF = intro_wall.row_of(WALL_ROWS)
# Which wall tile a slot's picture is shown on. The plan goes dataset by dataset; this draws the
# places at random, so that the datasets and the products are mixed over the wall.
WALL_TILE = list(range(COUNT))
random.Random("wall").shuffle(WALL_TILE)
PREVIEW_COLS = 44
PREVIEW_ROWS = math.ceil(COUNT / PREVIEW_COLS)
PREVIEW_CELL = (12, 9)                                # the in-page copy: a third smaller than half, so that it stays light
PREVIEW_CANVAS = (PREVIEW_COLS * PREVIEW_CELL[0], PREVIEW_ROWS * PREVIEW_CELL[1])
BACKDROP = (11, 15, 20)                                  # the splash's background; fills the unused canvas

LABELS = {
    "rgb": "RGB", "depth": "Depth", "normal": "Surface normal", "edge": "Edge", "optical_flow": "Optical flow",
    "instance_segmentation": "Instance tracks", "ee_trace": "EE trace", "dinov2": "DINOv2 codes", "clip": "CLIP codes",
}
STREAM_PRODUCTS = tuple(VIDEO_FOLDERS)                  # stored as video streams
# the products stored per frame in Parquet, with the fields of a record that a tile needs
RECORD_FIELDS = {
    "instance_segmentation": ("track_id", "bbox_xyxy_norm", "mask_height", "mask_width", "mask_rle", "visible"),
    "ee_trace": ("side", "centroid", "in_frame"),
    "dinov2": ("patch_grid_height", "patch_grid_width", "patch_tokens", "patch_codebook_size"),
    "clip": ("patch_grid_height", "patch_grid_width", "patch_tokens", "patch_codebook_size"),
}
# how the tiles are shared between the datasets, and between the products within each dataset
BUDGET = {"ABC-130K": 7, "AgibotWorld": 6, "robotwin": 2, "abc-sim": 1}
RATIO = {"rgb": 3, "depth": 2, "normal": 2, "edge": 2, "optical_flow": 2, "instance_segmentation": 2, "ee_trace": 2,
         "dinov2": 1, "clip": 1}
# ABC-130K is filmed by one camera over one table, so its surface normals are all but the same
# picture from every task and frame: it shows few of them and more of what changes with the task
# and the frame (the objects, their tracks, the arm's path), and the other datasets show more.
RATIOS = {
    "ABC-130K": {"rgb": 8, "depth": 3, "normal": 1, "edge": 3, "optical_flow": 3, "instance_segmentation": 5, "ee_trace": 5,
                 "dinov2": 2, "clip": 2},
    "AgibotWorld": {"rgb": 1, "normal": 3, **{product: weight for product, weight in RATIO.items() if product not in ("rgb", "normal")}},
}
FRAME_RANGE = (0.08, 0.92)                               # frames are drawn from this part of an episode
MIN_FRAMES = 30
EDGE_MARGIN = 0.05                                       # an end effector this close to the border does not count
MIN_MASK_SHARE = 0.02                                    # an instance tile needs instances over at least this share of the frame
MAX_DRAWS = 16                                           # frames drawn per tile before giving up
CLIP_REACH = 30                                          # how many frames away the nearest CLIP record may be

Tile = dict[str, Any]


@dataclass(frozen=True)
class Slot:
    """One tile of the plan: a product to show for a random frame of one task.

    Attributes:
        dataset: The dataset's name in ``DATASETS``.
        split: The split to draw from.
        task: The task's folder name (empty for ABC-Sim).
        product: The product the tile shows; ``rgb`` is the source frame.
    """

    dataset: str
    split: str
    task: str
    product: str


def parse_args() -> argparse.Namespace:
    """Return the command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, default=12, help="how many tiles to build at once")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR, help="where the frames and records are kept")
    parser.add_argument("--seed", type=int, default=20261204, help="the seed of the random draws")
    parser.add_argument("--resample", action="store_true", help="draw the frames again instead of reusing the work directory")
    parser.add_argument("--slots", type=int, default=0, help="build only the first so many tiles of each dataset, for trials")
    parser.add_argument("--quality", type=int, default=80, help="JPEG quality of the atlas")
    parser.add_argument("--preview-quality", type=int, default=46, help="WebP quality of the in-page preview")
    parser.add_argument("--output", type=Path, default=PAGE / "assets" / "intro", help="where to write the atlas (use another folder for trials)")
    return parser.parse_args()


# ---- the plan


def plan(hub: Datahub, limit: int = 0) -> list[Slot]:
    """Return the plan: for every tile, the task it comes from and the product it shows.

    Args:
        hub: The datahub, for the task lists.
        limit: Keep only the first so many tiles of each dataset (all of them if 0).

    Returns:
        The slots, dataset by dataset; within a dataset every task comes first, then tasks drawn at
        random, each paired with one of the shuffled products.
    """
    rng = random.Random("plan")
    slots: list[Slot] = []
    budgets = Counter(_spread(COUNT, BUDGET))
    for name, dataset in DATASETS.items():
        budget = budgets[name]
        tasks = [(split, task) for split in SPLITS[name] for task in hub.tasks(dataset, split)]
        chosen = tasks if len(tasks) <= budget else rng.sample(tasks, budget)
        chosen += [rng.choice(tasks) for _ in range(budget - len(chosen))]
        products = _spread(budget, RATIOS.get(name, RATIO))
        rng.shuffle(products)
        made = [Slot(name, split, task, product) for (split, task), product in zip(chosen, products)]
        slots.extend(made[:limit] if limit else made)
    return slots


def extra_slots(hub: Datahub, how_many: int, round_number: int, seed: int) -> list[Slot]:
    """Return slots drawn wholly at random, to take the place of tiles that could not be built.

    Args:
        hub: The datahub, for the task lists.
        how_many: How many slots to return.
        round_number: Which attempt at filling the gaps this is; it seeds the draws.
        seed: The seed of the random draws.

    Returns:
        The slots.
    """
    rng = random.Random(f"extra|{seed}|{round_number}")
    slots: list[Slot] = []
    for _ in range(how_many):
        name = rng.choices(list(BUDGET), weights=list(BUDGET.values()))[0]
        split = rng.choice(SPLITS[name])
        product = rng.choice(_spread(len(RATIO), RATIO))
        slots.append(Slot(name, split, rng.choice(hub.tasks(DATASETS[name], split)), product))
    return slots


def _spread(total: int, weights: dict[str, int]) -> list[str]:
    """Return `total` names in the given proportions, by largest remainder."""
    weight_sum = sum(weights.values())
    exact = {name: total * weight / weight_sum for name, weight in weights.items()}
    counts = {name: int(count) for name, count in exact.items()}
    remainder = sorted(exact, key=lambda name: exact[name] - counts[name], reverse=True)
    for name in remainder[: total - sum(counts.values())]:
        counts[name] += 1
    return [name for name, count in counts.items() for _ in range(count)]


def _stand_ins(dataset: Dataset, product: str) -> list[str]:
    """Return the products that may stand in for one that has nothing to show for a frame, in rotation."""
    ordinary = list(LABELS)
    start = (ordinary.index(product) + 1) % len(ordinary) if product in ordinary else 0
    return [item for item in ordinary[start:] + ordinary[:start] if item != product and item != "rgb"]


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


def _video_frame(hub: Datahub, dataset: Dataset, product: str, slot: Slot, episode: Episode, frame: int, schema: str) -> np.ndarray:
    """Return one frame of a task's RGB video (``rgb``) or of one of its product videos."""
    index = episode.video_frame(frame, dataset.fps)
    key = dataset.source_video(slot.split, slot.task, schema, episode.shard) if product == "rgb" \
        else dataset.product_video(product, slot.split, slot.task, schema, episode.shard)
    return hub.frame(key, index, dataset.fps, dataset.size, PIXEL_FORMATS.get(product, "rgb24"))


def _ee_records(hub: Datahub, dataset: Dataset, slot: Slot, episode: Episode, frame: int, schema: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Return the frame's end-effector records, those of the frames around it, and the row's flags.

    Raises:
        LookupError: If the release holds no end-effector row for the frame.
    """
    root = dataset.release_root("ee_trace", slot.split, slot.task, schema)
    column = f"observation.ee_trace.{dataset.camera}"
    location = hub.locate(dataset, root, episode.index, frame)
    row = None if location is None else hub.row(location, column, RECORD_FIELDS["ee_trace"], extra=("valid_frame", "valid_video_frame", "episode_index"))
    if row is None or location is None or row[column] is None:
        raise LookupError(f"no end-effector row for episode {episode.index}, frame {frame}")
    flags = {key: value for key, value in row.items() if key != column}
    window = [record for item in hub.rows(location, column, RECORD_FIELDS["ee_trace"], extra=("episode_index",),
                                          before=intro_renders.TRACE_BEFORE, after=intro_renders.TRACE_AFTER)
              if item["episode_index"] == episode.index for record in item[column] or []]
    return row[column], window, flags


def fetch_product(hub: Datahub, dataset: Dataset, slot: Slot, episode: Episode, frame: int, schema: str, product: str, folder: Path) -> None:
    """Fetch what a tile of `product` shows for one frame and keep it in the frame's folder.

    Video products are kept as PNG (depth as uint16 codes in a NumPy file), records as JSON.

    Args:
        hub: The datahub.
        dataset: The dataset the frame belongs to.
        slot: The slot the frame belongs to.
        episode: The frame's episode.
        frame: The frame's number in the episode.
        schema: The task's camera schema.
        product: The product; ``rgb`` is the source frame.
        folder: The frame's folder in the work directory.

    Raises:
        LookupError: If the release holds no such product for the frame.
        RuntimeError: If the datahub cannot be read.
    """
    if product == "depth":
        target = folder / "depth.npy"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            np.save(target, _video_frame(hub, dataset, "depth", slot, episode, frame, schema))
        return
    if product == "rgb" or product in STREAM_PRODUCTS:
        target = folder / f"{product}.png"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(_video_frame(hub, dataset, product, slot, episode, frame, schema)).save(target)
        return
    target = folder / f"{product}.json"
    if target.exists():
        return
    root = dataset.release_root(product, slot.split, slot.task, schema)
    column = f"observation.{product}.{dataset.camera}"
    if product == "clip":                                 # the CLIP codes come at 2 Hz: take the nearest frame's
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


def render_product(product: str, folder: Path, size: tuple[int, int]) -> np.ndarray:
    """Return the tile a product makes of the frame whose material lies in `folder`.

    Args:
        product: The product; ``rgb`` is the source frame.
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
        return renders.token_grid(value["patch_tokens"], (value["patch_grid_height"], value["patch_grid_width"]),
                                  value["patch_codebook_size"], size, dots=product == "clip")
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


_TASKS: dict[tuple[str, str, str, str], tuple[str, list[list[Episode]]]] = {}


def _released_chunks(hub: Datahub, dataset: Dataset, slot: Slot) -> tuple[str, list[list[Episode]]]:
    """Return a task's camera schema and its released episodes grouped by video chunk.

    Raises:
        LookupError: If the release holds no episode of the task, or none from the camera.
    """
    cache_key = (dataset.name, slot.split, slot.task, dataset.camera)
    if cache_key in _TASKS:
        return _TASKS[cache_key]
    schema = hub.schema(dataset.release_root("depth", slot.split, slot.task))
    episodes = [episode for episode in hub.episodes(dataset, slot.split, slot.task, schema) if episode.frames >= MIN_FRAMES]
    trace_root = dataset.release_root("ee_trace", slot.split, slot.task, schema)
    if not hub.has_column(trace_root, f"observation.ee_trace.{dataset.camera}"):
        raise LookupError(f"{dataset.name}/{slot.task or slot.split} has no end-effector trace from {dataset.camera}")
    released = hub.released_episodes(dataset, trace_root, max((episode.index for episode in episodes), default=-1) + 1)
    kept = episodes if released is None else [episode for episode in episodes if episode.index in released]
    chunks: dict[int, list[Episode]] = {}
    for episode in kept:
        chunks.setdefault(episode.shard, []).append(episode)
    if not chunks:
        raise LookupError(f"{dataset.name}/{slot.task or slot.split} holds no released episode")
    _TASKS[cache_key] = (schema, list(chunks.values()))
    return _TASKS[cache_key]


def _draw(hub: Datahub, dataset: Dataset, slot: Slot, rng: random.Random, folder: Path, seed: int) -> dict[str, Any]:
    """Draw a chunk, an episode of it and a frame at random until the frame qualifies; keep its RGB and records.

    Args:
        hub: The datahub.
        dataset: The dataset.
        slot: The slot the frame belongs to.
        rng: The slot's random generator.
        folder: Where to keep the frame.
        seed: The seed of the random draws, recorded with the frame.

    Returns:
        What the frame's folder records about the frame, with the number of draws it took.

    Raises:
        LookupError: If no frame of ``MAX_DRAWS`` qualifies.
    """
    schema, chunks = _released_chunks(hub, dataset, slot)
    reasons: Counter[str] = Counter()
    for attempt in range(MAX_DRAWS):
        episode = rng.choice(rng.choice(chunks))
        frame = int(rng.uniform(*FRAME_RANGE) * episode.frames)
        try:
            rgb = _video_frame(hub, dataset, "rgb", slot, episode, frame, schema)
            records, trace, flags = _ee_records(hub, dataset, slot, episode, frame, schema)
            rejected = assess(rgb, records, flags)
            if not rejected and slot.product == "instance_segmentation" and _instance_share(hub, dataset, slot, episode, frame, schema) < MIN_MASK_SHARE:
                rejected = ["too little of an instance in the image"]
        except (LookupError, RuntimeError) as error:         # the release holds no row for the frame
            reasons[f"{error.__class__.__name__}: {error}"] += 1
            continue
        if rejected:
            reasons["+".join(rejected)] += 1
            continue
        folder.mkdir(parents=True, exist_ok=True)
        Image.fromarray(rgb).save(folder / "rgb.png")
        _save_json(folder / "ee_trace.json", {"records": records, "trace": trace})
        sample = {"dataset": slot.dataset, "split": slot.split, "task": slot.task, "instruction": episode.instruction,
                  "episode": episode.index, "frames": episode.frames, "chunk": episode.shard, "camera": dataset.camera,
                  "frame": frame, "start": episode.start, "schema": schema, "seed": seed, "draws": attempt + 1}
        _save_json(folder / "sample.json", sample)
        return sample
    raise LookupError(f"no frame of {MAX_DRAWS} qualified: {dict(reasons)}")


def _folder_name(index: int, slot: Slot) -> str:
    """Return the name of a slot's folder in the work directory."""
    return f"{index:04d}-{slot.dataset}--{slot.split}--{slot.task or 'all'}--{slot.product}"


def _cell(index: int) -> tuple[int, int]:
    """Return the size of the atlas cell of slot number `index` of the plan, as (width, height).

    Raises:
        IndexError: If the plan has no slot number `index`.
    """
    return WALL_ROWS[ROW_OF[WALL_TILE[index]]].cell


def _instance_share(hub: Datahub, dataset: Dataset, slot: Slot, episode: Episode, frame: int, schema: str) -> float:
    """Return the share of a frame that the boxes of its visible instances cover together.

    Raises:
        LookupError: If the release holds no instance row for the frame.
    """
    root = dataset.release_root("instance_segmentation", slot.split, slot.task, schema)
    column = f"observation.instance_segmentation.{dataset.camera}"
    location = hub.locate(dataset, root, episode.index, frame)
    row = None if location is None else hub.row(location, column, RECORD_FIELDS["instance_segmentation"])
    if row is None or location is None:
        raise LookupError(f"no instance row for episode {episode.index}, frame {frame}")
    boxes = [record["bbox_xyxy_norm"] for record in row[column] or [] if record["visible"]]
    return sum(max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1]) for box in boxes)


def build_slot(slot: Slot, index: int, work_dir: Path, seed: int, resample: bool = False) -> dict[str, Any]:
    """Draw a slot's frame (unless it was drawn before), fetch what its tile shows and render the tile.

    Runs in a worker process. The frame a former draw left in the folder is kept, so that another
    cell size or display transform does not fetch it again; ``resample`` draws it anew.

    Args:
        slot: The slot to build.
        index: The slot's number in the plan, which seeds its draws and names its folder.
        work_dir: The work directory.
        seed: The seed of the random draws.
        resample: Whether to draw the frame again instead of keeping the one that was drawn before.

    Returns:
        The tile: its description and the path of its image under the work directory.

    Raises:
        LookupError: If no frame qualifies or the release holds nothing to show for it.
        RuntimeError: If the worker was not started or the datahub cannot be read.
    """
    hub = _HUB
    if hub is None:
        raise RuntimeError("the worker was not started")
    name = _folder_name(index, slot)
    folder = work_dir / name
    dataset = DATASETS[slot.dataset]
    if resample or not (folder / "sample.json").exists():
        if folder.exists():                                # what a former frame left behind belongs to another frame
            shutil.rmtree(folder)
        drawn = _draw(hub, dataset, slot, random.Random(f"{seed}|{name}"), folder, seed)
    else:                                                   # a frame drawn for an earlier atlas
        drawn = _load_json(folder / "sample.json")
    episode = Episode(drawn["episode"], drawn["frames"], drawn["instruction"], drawn["chunk"], drawn["start"])
    product = slot.product
    stand_ins = [] if product == "rgb" else _stand_ins(dataset, product)
    attempts: list[str] = []
    while True:
        try:
            fetch_product(hub, dataset, slot, episode, drawn["frame"], drawn["schema"], product, folder)
            image = render_product(product, folder, _cell(index))
        except (ValueError, LookupError) as error:              # nothing to show: another product stands in
            attempts.append(f"{product}: {error}")
            if not stand_ins:
                LOGGER.warning("%s: no tile (%s)", name, "; ".join(attempts))
                raise LookupError("; ".join(attempts)) from error
            product = stand_ins.pop(0)
        else:
            break
    if attempts:
        LOGGER.info("%s: %s stood in (%s)", name, product, "; ".join(attempts))
    path = folder / "tile.png"
    tile = {"slot": index, "planned": slot.product, "product": product, "label": LABELS[product],
            "storage": "source" if product == "rgb" else "video" if product in STREAM_PRODUCTS else "parquet",
            "dataset": slot.dataset, "kind": dataset.kind, "split": slot.split, "task": slot.task,
            "instruction": drawn["instruction"], "episode": drawn["episode"], "chunk": drawn["chunk"], "camera": drawn["camera"],
            "frame": drawn["frame"], "draws": drawn["draws"], "file": str(path.relative_to(work_dir))}
    Image.fromarray(image).save(path)                      # the tile first, then what says what it shows
    _save_json(folder / "result.json", tile)
    return tile


_HUB: Datahub | None = None


def _start_worker(cache_dir: Path) -> None:
    """Start a worker process with its own datahub connection."""
    global _HUB
    _HUB = Datahub(cache_dir)


def _kept_tile(folder: Path, cell: tuple[int, int]) -> dict[str, Any] | None:
    """Return the tile a folder holds if it was rendered for this atlas's cell, else None.

    Args:
        folder: The slot's folder in the work directory.
        cell: The size the tile must have, as (width, height).
    """
    result = folder / "result.json"
    if not result.exists():
        return None
    tile = _load_json(result)
    try:
        with Image.open(folder / "tile.png") as image:
            size = image.size
    except OSError:
        return None
    return tile if size == cell else None


def build_all(items: Sequence[tuple[int, Slot]], work_dir: Path, seed: int, workers: int, resample: bool) -> list[dict[str, Any]]:
    """Return the tile of every slot given, building those the work directory does not hold for this atlas.

    Args:
        items: The slots to build, each with its number in the plan, which names its folder.
        work_dir: The work directory.
        seed: The seed of the random draws.
        workers: How many tiles to build at once.
        resample: Whether to draw the frames again instead of keeping the ones drawn before.

    Returns:
        The tiles, built or kept, in no particular order.
    """
    tiles: list[dict[str, Any]] = []
    pending: list[tuple[int, Slot]] = []
    for index, slot in items:
        kept = None if resample else _kept_tile(work_dir / _folder_name(index, slot), _cell(index))
        if kept:
            tiles.append(kept)
        else:
            pending.append((index, slot))
    LOGGER.info("%d slots: %d kept from the work directory, %d to build", len(items), len(tiles), len(pending))
    if not pending:
        return tiles
    failures = 0
    with ProcessPoolExecutor(max_workers=workers, initializer=_start_worker, initargs=(work_dir / "cache",)) as pool:
        futures = {pool.submit(build_slot, slot, index, work_dir, seed, resample): (index, slot) for index, slot in pending}
        for done, future in enumerate(as_completed(futures), start=1):
            try:
                tiles.append(future.result())
            except Exception as error:  # noqa: BLE001 - a tile that cannot be built must not stop the others
                failures += 1
                LOGGER.error("slot %d failed: %s", futures[future][0], error)
                LOGGER.debug(traceback.format_exc(limit=3))
            if done % 200 == 0 or done == len(pending):
                LOGGER.info("built %d of %d slots (%d failed)", done, len(pending), failures)
    return tiles


def _same_pictures(tiles: Sequence[dict[str, Any]]) -> set[int]:
    """Return the slots, other than the first of each group, whose tile shows the same picture as
    another slot's: the same product of the same episode of the same task.

    Args:
        tiles: The tiles built so far.

    Returns:
        The numbers of the slots in the plan.
    """
    first: set[tuple[str, str, str, str, int]] = set()
    again: set[int] = set()
    for tile in sorted(tiles, key=lambda tile: tile["slot"]):
        key = (tile["dataset"], tile["split"], tile["task"], tile["product"], tile["episode"])
        if key in first:
            again.add(tile["slot"])
        first.add(key)
    return again


def draw_again(tiles: Sequence[dict[str, Any]], slots: Sequence[Slot], work_dir: Path, seed: int, workers: int) -> list[dict[str, Any]]:
    """Return the tiles with every tile that shows the same picture as another drawn from another frame.

    Args:
        tiles: The tiles built for `slots`.
        slots: The plan.
        work_dir: The work directory.
        seed: The seed of the random draws.
        workers: How many tiles to build at once.

    Returns:
        The tiles, every slot's among them unless its frame could not be drawn anew.
    """
    tiles = list(tiles)
    for attempt in range(1, 4):
        again = _same_pictures(tiles)
        if not again:
            break
        LOGGER.info("%d slots show the same picture as another slot: drawing their frames again", len(again))
        tiles = [tile for tile in tiles if tile["slot"] not in again]
        tiles.extend(build_all([(index, slots[index]) for index in sorted(again)], work_dir, f"{seed}|again|{attempt}", workers, resample=True))
    return tiles


def fill_gaps(tiles: Sequence[dict[str, Any]], slots: Sequence[Slot], work_dir: Path, seed: int, workers: int) -> list[dict[str, Any]]:
    """Return the tiles with a tile for every slot of the plan, building extra ones for the slots that failed.

    An extra tile is built under the number of the slot it takes the place of, so that it gets that
    slot's wall tile, and its cell.

    Args:
        tiles: The tiles built so far.
        slots: The plan they belong to.
        work_dir: The work directory.
        seed: The seed of the random draws.
        workers: How many tiles to build at once.

    Returns:
        The tiles: every slot's tile, its own or an extra one.
    """
    tiles = list(tiles)
    for round_number in range(3):
        failed = [index for index in range(len(slots)) if index not in {tile["slot"] for tile in tiles}]
        if not failed:
            break
        LOGGER.info("%d slots failed: drawing as many slots at random to take their place", len(failed))
        extras = extra_slots(Datahub(work_dir / "cache"), len(failed), round_number, seed)
        tiles.extend(build_all(list(zip(failed, extras)), work_dir, f"{seed}|extra|{round_number}", workers, resample=False))
    return tiles


# ---- the atlas


def compose(tiles: Sequence[Tile]) -> tuple[Image.Image, Image.Image]:
    """Lay the tiles on the atlas, a row of cells for a row of the wall, and on the preview sheet.

    Args:
        tiles: The tiles, each with the number of its wall tile (``tile``) and an ``image`` the size
            of that tile's cell.

    Returns:
        The atlas and the preview sheet.

    Raises:
        ValueError: If a tile's image is not the size of its cell, or two tiles claim one wall tile.
    """
    atlas = Image.new("RGB", ATLAS_SIZE, BACKDROP)
    preview = Image.new("RGB", PREVIEW_CANVAS, BACKDROP)
    by_tile: dict[int, Tile] = {}
    for tile in tiles:
        if tile["tile"] in by_tile:
            raise ValueError(f"two tiles for wall tile {tile['tile']}")
        by_tile[tile["tile"]] = tile
    for row in (row for row in WALL_ROWS if row):
        for column in range(row.first, row.last + 1):
            tile = by_tile.get(row.k + column - row.first)
            if tile is None:                               # a trial that builds only some of the tiles
                continue
            if tile["image"].size != row.cell:
                raise ValueError(f"slot {tile['slot']} is {tile['image'].size[0]} x {tile['image'].size[1]} px, its cell {row.cell[0]} x {row.cell[1]}")
            atlas.paste(tile["image"], ((column - row.first) * row.cell[0], row.y))
    for number, tile in by_tile.items():
        preview.paste(tile["image"].resize(PREVIEW_CELL, Image.LANCZOS), ((number % PREVIEW_COLS) * PREVIEW_CELL[0], (number // PREVIEW_COLS) * PREVIEW_CELL[1]))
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
        f"   A {PREVIEW_CELL[0]} x {PREVIEW_CELL[1]} px copy of every cell of assets/intro/tiles.jpg, in the\n"
        f"   atlas's order ({width} x {height} px WebP), as a data URL with its layout. intro.js draws it\n"
        "   from its first frame, so the wall is photographic without waiting for the network, and\n"
        "   swaps in the full atlas once that has arrived.\n\n"
        "   GENERATED FILE - rebuild with tools/make_intro_tiles.py. */\n"
        "window.FACET_INTRO_PREVIEW = { src: \"data:image/webp;base64,"
    )
    layout = f'\", cols: {PREVIEW_COLS}, cells: {COUNT}, cellW: {PREVIEW_CELL[0]}, cellH: {PREVIEW_CELL[1]}, width: {width}, height: {height} }};\n'
    path.write_text(header + encoded + layout, encoding="ascii")
    return path.stat().st_size


def write_sheets(tiles: Sequence[Tile], folder: Path) -> None:
    """Write a contact sheet per product and per dataset, to look the tiles over (every tile at 64 x 48 px)."""
    per_row, size = 16, (64, 48)
    groups: dict[str, list[Tile]] = {}
    for tile in tiles:
        groups.setdefault(f"product {tile['product']}", []).append(tile)
        groups.setdefault(f"dataset {tile['dataset']}", []).append(tile)
    folder.mkdir(parents=True, exist_ok=True)
    for name, group in groups.items():
        sheet = Image.new("RGB", (per_row * size[0], -(-len(group) // per_row) * size[1]), BACKDROP)
        for index, tile in enumerate(group):
            sheet.paste(tile["image"].resize(size, Image.LANCZOS), ((index % per_row) * size[0], (index // per_row) * size[1]))
        sheet.save(folder / (name.replace(" ", "_") + ".png"))


def main() -> None:
    """Plan the tiles, build them from the datahub and write the atlas, the preview and the manifest."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(process)d %(levelname)s %(message)s", datefmt="%H:%M:%S")
    args = parse_args()
    LOGGER.info("work directory: %s", args.work_dir)
    slots = plan(Datahub(args.work_dir / "cache"), args.slots)
    built = build_all(list(enumerate(slots)), args.work_dir, args.seed, args.workers, args.resample)
    if not args.slots:
        built = draw_again(built, slots, args.work_dir, args.seed, args.workers)
        built = fill_gaps(built, slots, args.work_dir, args.seed, args.workers)
    tiles: list[Tile] = []
    for tile in built:
        image = Image.open(args.work_dir / tile["file"]).convert("RGB")
        tiles.append({key: value for key, value in tile.items() if key != "file"} | {"image": image, "index": tile["slot"]})
    if not tiles:
        raise SystemExit("no tile was built")
    tiles.sort(key=lambda tile: tile["index"])
    del tiles[COUNT:]                                         # the plan's tiles, and as many extra ones as there are failed slots
    for tile in tiles:
        tile["tile"] = WALL_TILE[tile["slot"]]                 # the wall tile that shows it
    twice = [key for key, times in Counter((tile["dataset"], tile["task"], tile["episode"], tile["frame"], tile["product"]) for tile in tiles).items() if times > 1]
    if twice:
        LOGGER.warning("%d pictures were drawn twice, the first: %s", len(twice), twice[0])
    atlas, preview = compose(tiles)                           # the wall's order is the atlas's order
    folder = args.output
    folder.mkdir(parents=True, exist_ok=True)
    atlas.save(folder / "tiles.jpg", "JPEG", quality=args.quality, optimize=True, progressive=True)
    preview_size = write_preview(folder / "tiles-preview.js", preview, args.preview_quality)
    for tile in tiles:
        row = WALL_ROWS[ROW_OF[tile["tile"]]]
        tile.update({"cell": [(tile["tile"] - row.k) * row.cell[0], row.y, row.cell[0], row.cell[1]]})
    manifest = {
        "canvas": list(ATLAS_SIZE), "seed": args.seed,
        "rows": [list(row.cell) + [row.y, row.first, row.last] if row else None for row in WALL_ROWS],
        "preview": {"cell_w": PREVIEW_CELL[0], "cell_h": PREVIEW_CELL[1], "cols": PREVIEW_COLS, "canvas": list(PREVIEW_CANVAS)},
        "tiles": [{key: value for key, value in tile.items() if key != "image"} for tile in tiles],
    }
    (folder / "tiles.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    write_sheets(tiles, args.work_dir / "sheets")
    real = sum(1 for tile in tiles if tile["kind"] == "real")
    LOGGER.info("%d tiles: %d real-robot, %d simulation", len(tiles), real, len(tiles) - real)
    LOGGER.info("datasets: %s", ", ".join(f"{name} {count}" for name, count in Counter(tile["dataset"] for tile in tiles).most_common()))
    LOGGER.info("products: %s", ", ".join(f"{label} {count}" for label, count in Counter(tile["label"] for tile in tiles).most_common()))
    LOGGER.info("wrote tiles.jpg (%d KB), tiles-preview.js (%d KB), tiles.json; contact sheets in %s",
                (folder / "tiles.jpg").stat().st_size // 1024, preview_size // 1024, args.work_dir / "sheets")
    LOGGER.info("intro.js's ATLAS: width %d, height %d, rows \"%s\"",
                ATLAS_SIZE[0], ATLAS_SIZE[1], " ".join(f"{row.count}:{row.cell[0]}x{row.cell[1]}" if row else "0" for row in WALL_ROWS))


if __name__ == "__main__":
    main()
