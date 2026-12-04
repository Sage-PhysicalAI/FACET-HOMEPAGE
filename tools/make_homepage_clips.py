#!/usr/bin/env python3
"""Render synchronized multi-modal annotation clips for the FACET homepage.

Entry point:

    /liuyu2/project/envs/cosmos/bin/python -I /liuyu2/project/annotation_release/repo/FACET_homepage/tools/make_homepage_clips.py \
        --output-dir /liuyu2/project/annotation_release/repo/FACET_homepage/homepage/assets/video

Each clip shows one released episode as a 2 x 3 grid (RGB, Depth, Surface
normal / Edge, Optical flow, Instance) decoded from the real released source
and annotation videos with the report's own display transforms (reused
read-only from ``/liuyu2/project/annotation_release/scripts``). Frames are
decoded in one batched FFmpeg pass per product instead of per-frame seeks;
every source row is mapped to its physical video frame through the same
``xcross._physical_frame`` contract as the report figures. Depth uses one
pooled display range per clip. Each segment is fixed by ``start`` (chosen with
``scan_chunks.py`` for visible optical flow and object-sized instance tracks)
or, without one, is the window with the strongest RGB motion. No text is burned into the frames; tile
rectangles are written to ``manifest.json`` for the page to label.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pyarrow.parquet as pq
from loguru import logger
from PIL import Image

SCRIPTS = Path("/liuyu2/project/annotation_release/scripts")
sys.path.insert(0, str(SCRIPTS))

import select_annotation_visualizations as sas  # noqa: E402
import visualize_annotation_frames as base  # noqa: E402
import visualize_cross_dataset_annotations as xcross  # noqa: E402

TILE_WIDTH = 320
GUTTER = 4
TILES = (
    ("rgb", "RGB"), ("depth", "Depth"), ("normal", "Surface normal"),
    ("edge", "Edge"), ("optical_flow", "Optical flow"),
    ("instance_segmentation", "Instance"),
)


# dataset names as written on the homepage and in the report
DISPLAY_NAMES = {"ABC-130K-v3": "ABC-130K", "AgibotWorld": "AgiBotWorld", "ABC-sim": "ABC-Sim"}


@dataclass(frozen=True)
class ClipPlan:
    """One homepage clip: a registry pick, output name and segment length."""

    pick_id: str
    name: str
    span: int  # source frames covered by the clip
    step: int  # source-frame stride between output frames
    start: int | None = None  # fixed first source frame (from scan_chunks.py); None = strongest RGB motion
    episode: int | None = None  # override the registry pick's episode (same dataset and camera)
    # display only: numeric flow below this magnitude (px) is drawn black; 0 = the report's transform.
    # ABC-Sim's top-camera flow carries ~0.1-0.5 px background motion that otherwise tints every pixel.
    flow_deadzone_px: float = 0.0


PLANS = (
    ClipPlan("abc_socks_top", "abc130k", span=240, step=2, start=546),
    # plate washing: one tight plate track, clear two-arm motion (scan_chunks.py --quality)
    ClipPlan("agibot_357_head", "agibot", span=160, step=2, start=3137),
    # RoboTwin is recorded at 15 fps; stride 1 keeps playback real-time and
    # smooth (stride 2 would give a choppy 7.5 fps clip).
    ClipPlan("robotwin_bowls_high", "robotwin", span=120, step=1, start=156),
    # lego sorting: first episode of its shared file, with released instance tracks
    ClipPlan("abcsim_ball_top", "abcsim", span=240, step=2, start=66, episode=15971, flow_deadzone_px=0.6),
)


def grid_layout(tile_size: tuple[int, int]) -> tuple[tuple[int, int], list[dict[str, Any]]]:
    """Return the canvas size and the six tile rectangles in output pixels."""
    tile_width, tile_height = tile_size
    tiles = []
    for position, (key, label) in enumerate(TILES):
        row, column = divmod(position, 3)
        tiles.append({
            "key": key, "label": label,
            "x": GUTTER + column * (tile_width + GUTTER),
            "y": GUTTER + row * (tile_height + GUTTER),
            "w": tile_width, "h": tile_height,
        })
    canvas = (GUTTER + 3 * (tile_width + GUTTER), GUTTER + 2 * (tile_height + GUTTER))
    return canvas, tiles


def best_window(
    sample_frames: Sequence[int], sample_scores: Sequence[float],
    candidate_starts: Sequence[int], span: int,
) -> int:
    """Return the start frame whose ``[start, start + span)`` has most motion.

    Raises:
        ValueError: If no candidate start covers any scored sample.
    """
    frames = np.asarray(sample_frames)
    scores = np.asarray(sample_scores, dtype=float)
    best_start, best_score = None, -1.0
    for start in candidate_starts:
        inside = (frames >= start) & (frames < start + span)
        if inside.any() and scores[inside].mean() > best_score:
            best_start, best_score = start, float(scores[inside].mean())
    if best_start is None:
        raise ValueError("No candidate window covers a scored motion sample")
    return int(best_start)


def to_tile(image: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Resize one display frame to the tile size (area down, cubic up)."""
    interpolation = cv2.INTER_AREA if image.shape[1] >= size[0] else cv2.INTER_CUBIC
    return cv2.resize(image, size, interpolation=interpolation)


def render_instance(
    rgb: np.ndarray, records: Sequence[Mapping[str, Any]] | None, size: tuple[int, int],
) -> np.ndarray:
    """Overlay native-track masks and normalized boxes on RGB at tile size."""
    image = to_tile(rgb, size).copy()
    width, height = size
    for record in records or []:
        if not record["visible"]:
            continue
        color = base._track_color(int(record["track_id"]))
        mask = base.decode_mask(record["mask_rle"], int(record["mask_height"]), int(record["mask_width"]))
        mask = cv2.resize(mask.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST).astype(bool)
        image[mask] = (0.45 * image[mask] + 0.55 * np.asarray(color, dtype=np.float32)).astype(np.uint8)
        contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(image, contours, -1, color, 1, cv2.LINE_AA)
        x1, y1, x2, y2 = np.rint(
            np.asarray(record["bbox_xyxy_norm"], dtype=float) * [width - 1, height - 1, width - 1, height - 1]
        ).astype(int)
        cv2.rectangle(image, (x1, y1), (x2, y2), color, 1, cv2.LINE_AA)
    return image


class EpisodeDecoder:
    """Batch-decode aligned display frames of one pick's episode."""

    def __init__(self, pick: sas.Pick, flow_deadzone_px: float = 0.0) -> None:
        self.flow_deadzone_px = flow_deadzone_px
        self.pick = pick
        self.spec = sas._task_spec(pick)
        self.episode, self.data_relative, self.shard, self.rgb_shape = sas._episode_context(pick)
        self.is_agibot = pick.subtask_kind == "agibot_review"
        self._rows: dict[int, dict[str, Any]] = {}
        self._agibot_physical = self._agibot_frame_table() if self.is_agibot else {}
        self._physical_cache: dict[str, dict[int, int]] = {}
        self._infos: dict[str, dict[str, Any]] = {}
        self.source_info = json.loads((pick.source_root / "meta/info.json").read_text(encoding="utf-8"))

    def mappable_frames(self) -> list[int]:
        """Episode frames that can be mapped to video (Agibot: valid sync flags)."""
        if self.is_agibot:
            return sas._agibot_valid_frames(self.pick, self.data_relative)
        return list(range(int(self.episode["length"])))

    def source_row(self, frame: int) -> dict[str, Any]:
        if frame not in self._rows:
            self._rows[frame] = sas._load_source_row(self.pick, self.data_relative, frame)
        return self._rows[frame]

    def _agibot_frame_table(self) -> dict[int, int]:
        """One-pass source-frame -> physical-frame map from the pinned sidecar."""
        sidecar_path = xcross._video_path(
            self.pick.source_root, "rgb", self.pick.camera, self.shard).with_suffix(".parquet")
        metadata = pq.ParquetFile(sidecar_path).schema_arrow.metadata or {}
        if metadata.get(b"version") != b"agibot-sync30-v1":
            raise ValueError("Unsupported Agibot video sidecar version")
        column = "source_timestamp_nanosecond"
        if column not in pq.read_schema(sidecar_path).names:
            column = "source_timestamp_ns"
        table = pq.read_table(sidecar_path, columns=["episode_index", "mapping_status", "video_frame_index", column])
        return {
            int(row[column]): int(row["video_frame_index"])
            for row in table.to_pylist()
            if row["episode_index"] == self.pick.episode_index and row["mapping_status"] == "confirmed_by_rule"
        }

    def physical(self, product: str, path: Path, frame: int) -> int:
        """Map a source frame to the product video's physical frame."""
        if self.is_agibot:  # every Agibot product shares the source camera timeline
            timestamp = self.source_row(frame).get("source_timestamp")
            if timestamp not in self._agibot_physical:
                raise ValueError(f"Agibot timestamp {timestamp} has no confirmed physical frame")
            return self._agibot_physical[timestamp]
        if product not in self._physical_cache:
            mapping_path = path.with_suffix(".parquet")
            if mapping_path.exists():
                length = int(self.episode["length"])
                self._physical_cache[product] = dict(zip(
                    range(length),
                    base._video_frame_indices(mapping_path, self.pick.episode_index, list(range(length))),
                ))
            else:  # verified episode timestamp offset: physical = from_timestamp * fps + frame
                first = xcross._physical_frame(self.spec, path, self.source_row(0), self.episode)
                self._physical_cache[product] = {"offset": first}
        cache = self._physical_cache[product]
        if "offset" in cache:
            return int(cache["offset"]) + frame
        if frame not in cache:
            raise ValueError(f"{product}: no video mapping for episode frame {frame}")
        return int(cache[frame])

    def _video(self, product: str) -> Path:
        root = self.pick.source_root if product == "rgb" else self.pick.products[product]
        return xcross._video_path(root, product, self.pick.camera, self.shard)

    def _product_info(self, product: str, namespace: str) -> dict[str, Any]:
        if product not in self._infos:
            info = json.loads((self.pick.products[product] / "meta/info.json").read_text(encoding="utf-8"))
            self._infos[product] = info["features"][f"observation.{namespace}.{self.pick.camera}"]["info"]
        return self._infos[product]

    def decode(self, product: str, frames: Sequence[int]) -> list[np.ndarray]:
        """Decode display-ready frames (depth returns metric float maps)."""
        path = self._video(product)
        physical = [self.physical(product, path, frame) for frame in frames]
        if physical != sorted(set(physical)):
            raise ValueError(f"{product}: physical frames are not strictly increasing")
        pixel_format = "gray12le" if product == "depth" else "rgb24"
        flow_info = self._product_info(product, product) if product == "optical_flow" else None
        if flow_info is not None and flow_info.get("flow.representation") != "color_visualization":
            pixel_format = "gray12le"
        raw = base.decode_video_frames(path, physical, pixel_format)
        if product == "depth":
            metadata = self._product_info("depth", "depth")
            return [base.decode_metric_depth(codes, metadata) for codes in raw]
        if product == "optical_flow":
            cap = float(flow_info["flow.cap"])
            if pixel_format == "rgb24":
                return [xcross.enhance_flow_with_cap(frame, self.rgb_shape, cap) for frame in raw]
            if self.flow_deadzone_px <= 0:
                return [xcross.numeric_flow_to_display(codes, self.rgb_shape, cap) for codes in raw]
            frames = []
            for codes in raw:
                vectors = xcross.dequantize_flow(codes[None], cap)
                vectors[np.linalg.norm(vectors, axis=-1) < self.flow_deadzone_px] = 0
                frames.append(xcross.visualize_flow(vectors, *self.rgb_shape, 4.0)[0])
            return frames
        if product == "normal":
            return [base.normal_qc_to_viewer_rgb(frame) for frame in raw]
        if product == "edge":
            return [xcross.thicken_edge_display(frame) for frame in raw]
        return raw

    def instance_records(self, frames: Sequence[int]) -> dict[int, Any]:
        column = f"observation.instance_segmentation.{self.pick.camera}"
        table = xcross._read_episode(
            self.pick.products["instance_segmentation"] / self.data_relative,
            self.pick.episode_index, ["frame_index", column],
        )
        wanted = set(frames)
        return {int(row["frame_index"]): row[column] for row in table.to_pylist() if int(row["frame_index"]) in wanted}

    def instruction(self, frame: int) -> str:
        """Natural-language task of the episode (first clause for long Agibot texts)."""
        task_index = int(self.source_row(frame)["task_index"])
        for row in pq.read_table(self.pick.source_root / "meta/tasks.parquet").to_pylist():
            if int(row["task_index"]) == task_index:
                text = row.get("task") or row.get("__index_level_0__")
                return str(text).split(" | ")[0].strip()
        raise ValueError(f"task_index {task_index} missing from meta/tasks.parquet")


def motion_scores(decoder: EpisodeDecoder, frames: Sequence[int]) -> list[float]:
    """Score sampled source frames by RGB frame-to-frame change (0 = still).

    The episode's own RGB stream is decoded in one batched pass; consecutive
    samples are differenced on a coarse grid so the score is cheap and robust
    to compression noise.
    """
    raw = decoder.decode("rgb", frames)
    small = [cv2.resize(frame, (64, 48), interpolation=cv2.INTER_AREA).astype(np.int16) for frame in raw]
    scores = [0.0]
    for a, b in zip(small, small[1:]):
        scores.append(float(np.abs(b - a).mean()))
    return scores


def choose_segment(decoder: EpisodeDecoder, plan: ClipPlan) -> list[int]:
    """Pick the clip's source frames inside the strongest-motion window."""
    mappable = decoder.mappable_frames()
    mappable_set = set(mappable)
    if plan.start is not None:
        frames = list(range(plan.start, plan.start + plan.span, plan.step))
        if not set(frames) <= mappable_set:
            raise ValueError(f"{plan.pick_id}: fixed window at {plan.start} leaves mappable frames")
        return frames
    starts = [
        start for start in mappable[:: 4]
        if all(frame in mappable_set for frame in range(start, start + plan.span, plan.step))
    ]
    if not starts:
        raise ValueError(f"{plan.pick_id}: no contiguous mappable window of {plan.span} frames")
    samples = mappable[:: max(2, round(len(mappable) / plan.span / 4))]
    scores = motion_scores(decoder, samples)
    start = best_window(samples, scores, starts, plan.span)
    logger.info("{}: segment start {} (episode length {})", plan.pick_id, start, decoder.episode["length"])
    return list(range(start, start + plan.span, plan.step))


def render_clip(plan: ClipPlan, output_dir: Path, work_dir: Path) -> dict[str, Any]:
    """Render one clip and its poster; return the manifest entry."""
    pick = {pick.pick_id: pick for pick in sas.selection_registry()}[plan.pick_id]
    if plan.episode is not None:
        pick = dataclasses.replace(pick, episode_index=plan.episode)
    decoder = EpisodeDecoder(pick, plan.flow_deadzone_px)
    frames = choose_segment(decoder, plan)
    width, height = decoder.rgb_shape
    tile_size = (TILE_WIDTH, round(TILE_WIDTH * height / width / 2) * 2)
    canvas_size, tiles = grid_layout(tile_size)

    rgb = decoder.decode("rgb", frames)
    depth_metric = decoder.decode("depth", frames)
    depth_range = xcross.pooled_depth_display_range(depth_metric)
    panels = {
        "rgb": rgb,
        "depth": [xcross.metric_depth_to_display(depth, depth_range) for depth in depth_metric],
        "normal": decoder.decode("normal", frames),
        "edge": decoder.decode("edge", frames),
        "optical_flow": decoder.decode("optical_flow", frames),
    }
    records = decoder.instance_records(frames)
    missing = [frame for frame in frames if frame not in records]
    if missing:
        raise ValueError(f"{plan.pick_id}: instance rows missing for frames {missing[:5]}")

    source_fps = float(decoder.source_info["fps"])
    output_fps = source_fps / plan.step
    video_path = output_dir / f"{plan.name}.mp4"
    poster_path = output_dir / f"{plan.name}.jpg"
    command = [
        "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{canvas_size[0]}x{canvas_size[1]}", "-r", f"{output_fps:g}", "-i", "pipe:0",
        "-an", "-c:v", "libx264", "-preset", "slow", "-crf", "28", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(video_path),
    ]
    encoder = subprocess.Popen(command, stdin=subprocess.PIPE)
    for index, frame in enumerate(frames):
        canvas = np.full((canvas_size[1], canvas_size[0], 3), 255, dtype=np.uint8)
        for tile in tiles:
            key = tile["key"]
            image = (
                render_instance(rgb[index], records[frame], tile_size)
                if key == "instance_segmentation" else to_tile(panels[key][index], tile_size)
            )
            canvas[tile["y"]:tile["y"] + tile["h"], tile["x"]:tile["x"] + tile["w"]] = image
        if index == 0:
            Image.fromarray(canvas).save(poster_path, quality=80)
        if index in (0, len(frames) // 2, len(frames) - 1):
            Image.fromarray(canvas).save(work_dir / f"{plan.name}_{frame:05d}.png")
        encoder.stdin.write(canvas.tobytes())
    encoder.stdin.close()
    if encoder.wait():
        raise RuntimeError(f"ffmpeg failed for {video_path}")
    logger.info("{}: wrote {} ({} frames, {:.1f} KB)", plan.name, video_path, len(frames), video_path.stat().st_size / 1024)
    return {
        "file": f"assets/video/{video_path.name}", "poster": f"assets/video/{poster_path.name}",
        "dataset": DISPLAY_NAMES.get(pick.dataset, pick.dataset), "task": pick.task, "instruction": decoder.instruction(frames[0]),
        "episode_index": pick.episode_index, "camera": pick.camera,
        "source_frame_start": frames[0], "source_frame_end": frames[-1], "frame_step": plan.step,
        "source_fps": source_fps, "output_fps": output_fps,
        "depth_display_range_m": [round(value, 3) for value in depth_range],
        "flow_display_deadzone_px": plan.flow_deadzone_px,
        "width": canvas_size[0], "height": canvas_size[1], "tiles": tiles,
    }


def main() -> int:
    """Render every planned clip and write the manifest."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, default=Path("/liuyu2/project/annotation_release/work/homepage/video/frames"))
    parser.add_argument("--only", nargs="*", default=None, help="clip names to render")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    args.work_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = args.output_dir / "manifest.json"
    entries = {entry["file"]: entry for entry in (json.loads(manifest_path.read_text()) if manifest_path.exists() else [])}
    for plan in PLANS:
        if args.only and plan.name not in args.only:
            continue
        entry = render_clip(plan, args.output_dir, args.work_dir)
        entries[entry["file"]] = entry
    order = [f"assets/video/{plan.name}.mp4" for plan in PLANS]
    manifest_path.write_text(json.dumps([entries[key] for key in order if key in entries], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
