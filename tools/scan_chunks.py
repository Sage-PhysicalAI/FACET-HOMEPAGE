#!/usr/bin/env python3
"""Rank candidate homepage clip windows by optical-flow and instance quality.

Entry point:

    /liuyu2/project/envs/cosmos/bin/python -I /liuyu2/project/annotation_release/work/homepage/video/scan_chunks.py \
        --out /liuyu2/project/annotation_release/work/homepage/video/scan.json

For every registry pick on a scene camera (top / head / cam_high), the released
optical-flow video and instance tracks are sampled every ``--stride`` source
frames. Each sample gets

* ``flow``: share of pixels whose flow display is visibly non-black, and
* ``inst``: number of visible tracks of object size (0.3 %-20 % of the frame),
  minus a penalty for background-sized masks (> 30 %).

A window of ``--span`` frames scores ``mean(min(flow, 0.35)) * mean(inst)``;
the best window per pick is written to ``--out`` with a contact sheet.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from loguru import logger

sys.path.insert(0, "/liuyu2/project/annotation_release/repo/FACET_homepage/tools")
import make_homepage_clips as mhc  # noqa: E402

SCENE_CAMERAS = ("top", "top_camera", "head", "cam_high")


def instance_score(records, size=(160, 120)) -> float:
    """Object-sized visible tracks minus background-sized ones."""
    good = bad = 0
    for record in records or []:
        if not record["visible"]:
            continue
        x1, y1, x2, y2 = record["bbox_xyxy_norm"]
        box = max(0.0, x2 - x1) * max(0.0, y2 - y1)
        mask = mhc.base.decode_mask(record["mask_rle"], int(record["mask_height"]), int(record["mask_width"]))
        area = float(mask.mean()) if mask.size else box
        if area > 0.30 or box > 0.55:
            bad += 1
        elif 0.003 <= area <= 0.20:
            good += 1
    return min(good, 5) - 1.5 * bad


def instance_quality(records) -> float:
    """``--quality`` mode: reward 2-5 tight, object-sized boxes; punish clutter and background masks.

    A box is "good" when its mask fills >= 45 % of it (the box hugs one object) and
    covers 0.4-12 % of the frame. More than five visible tracks scores as clutter.
    """
    good = bad = visible = 0
    for record in records or []:
        if not record["visible"]:
            continue
        visible += 1
        x1, y1, x2, y2 = record["bbox_xyxy_norm"]
        box = max(1e-6, (x2 - x1) * (y2 - y1))
        mask = mhc.base.decode_mask(record["mask_rle"], int(record["mask_height"]), int(record["mask_width"]))
        area = float(mask.mean()) if mask.size else 0.0
        if area > 0.25 or box > 0.40 or area / box < 0.30:
            bad += 1
        elif 0.004 <= area <= 0.12 and area / box >= 0.45:
            good += 1
    if visible > 6:
        return -1.0
    return min(good, 5) / (1 if good >= 2 else 2) - 1.5 * bad


def flow_quality(frame: np.ndarray) -> float:
    """``--quality`` mode: clear moving area minus the low-level background noise floor."""
    small = cv2.resize(frame, (160, 120), interpolation=cv2.INTER_AREA).max(axis=2)
    moving = float((small > 90).mean())
    noise = float(((small > 25) & (small <= 90)).mean())
    return max(0.0, min(moving, 0.35) - 0.5 * noise)


def flow_score(frame: np.ndarray) -> float:
    """Share of visibly moving pixels in a flow display frame."""
    small = cv2.resize(frame, (160, 120), interpolation=cv2.INTER_AREA)
    return float((small.max(axis=2) > 60).mean())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--stride", type=int, default=6)
    parser.add_argument("--span", type=int, default=240)
    parser.add_argument("--picks", nargs="*", default=None)
    parser.add_argument("--abcsim-episodes", nargs="*", type=int, default=None,
                        help="ABC-Sim top-camera episodes to scan instead of registry picks")
    parser.add_argument("--episodes", nargs="*", default=None,
                        help="PICK_ID:EPISODE pairs: scan another episode of a registry pick")
    parser.add_argument("--quality", action="store_true",
                        help="stricter scoring: tight 2-5 object boxes, low-noise flow, stable track count")
    args = parser.parse_args()
    results = []
    sheet_dir = args.out.parent / "scan_sheets"
    sheet_dir.mkdir(parents=True, exist_ok=True)
    registry = mhc.sas.selection_registry()
    if args.abcsim_episodes:
        ball = {p.pick_id: p for p in registry}["abcsim_ball_top"]
        registry = [dataclasses.replace(ball, pick_id=f"abcsim_ep{e}_top", episode_index=e) for e in args.abcsim_episodes]
    if args.episodes:
        by_id = {p.pick_id: p for p in mhc.sas.selection_registry()}
        registry = []
        for item in args.episodes:
            pick_id, episode = item.rsplit(":", 1)
            registry.append(dataclasses.replace(by_id[pick_id], pick_id=f"{pick_id}@{episode}", episode_index=int(episode)))
    for pick in registry:
        if args.picks and pick.pick_id not in args.picks:
            continue
        if pick.camera not in SCENE_CAMERAS:
            continue
        if {"optical_flow", "instance_segmentation"} & set(pick.excluded_modalities):
            continue
        try:
            decoder = mhc.EpisodeDecoder(pick)
            mappable = decoder.mappable_frames()
            span = args.span if pick.dataset != "RoboTwin" else args.span // 2
            samples = mappable[:: args.stride]
            fscore = flow_quality if args.quality else flow_score
            iscore = instance_quality if args.quality else instance_score
            flows = [fscore(f) for f in decoder.decode("optical_flow", samples)]
            records = decoder.instance_records(samples)
            insts = [iscore(records.get(f)) for f in samples]
        except Exception as error:  # noqa: BLE001 - a broken pick must not stop the scan
            logger.warning("{}: skipped ({})", pick.pick_id, error)
            continue
        frames = np.asarray(samples)
        flow = np.minimum(np.asarray(flows), 0.35)
        inst = np.asarray(insts, dtype=float)
        mappable_set = set(mappable)
        best = None
        for start in mappable[:: args.stride]:
            if start + span - 1 not in mappable_set:
                continue
            inside = (frames >= start) & (frames < start + span)
            if inside.sum() < 3:
                continue
            score = float(flow[inside].mean() * max(inst[inside].mean(), 0.0))
            if args.quality:  # boxes should not flicker: penalise track-score spread in the window
                score /= 1.0 + float(inst[inside].std())
            if best is None or score > best[0]:
                best = (score, start, float(flow[inside].mean()), float(inst[inside].mean()))
        if best is None:
            continue
        entry = {"pick_id": pick.pick_id, "dataset": pick.dataset, "task": pick.task,
                 "camera": pick.camera, "length": len(mappable), "span": span,
                 "score": best[0], "start": best[1], "flow": best[2], "inst": best[3]}
        logger.info("{}", entry)
        results.append(entry)
        # contact sheet: rgb / flow / instance at 4 frames of the best window
        show = [best[1] + k * span // 4 for k in range(4)]
        rgb = decoder.decode("rgb", show)
        flo = decoder.decode("optical_flow", show)
        rec = decoder.instance_records(show)
        tile = (240, round(240 * decoder.rgb_shape[1] / decoder.rgb_shape[0]))
        rows = [np.hstack([mhc.to_tile(r, tile), mhc.to_tile(f, tile), mhc.render_instance(r, rec.get(s), tile)])
                for r, f, s in zip(rgb, flo, show)]
        cv2.imwrite(str(sheet_dir / f"{pick.pick_id}.jpg"), cv2.cvtColor(np.vstack(rows), cv2.COLOR_RGB2BGR))
        args.out.write_text(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
