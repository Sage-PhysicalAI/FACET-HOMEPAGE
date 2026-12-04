#!/usr/bin/env python3
"""Extract DAP in-flight runtimes from the report's appendix overlap figures.

Entry point:

    python3 /liuyu2/project/annotation_release/repo/FACET_homepage/tools/extract_dap_overlap.py \
        > /liuyu2/project/annotation_release/repo/FACET_homepage/homepage/assets/data/dap_overlap.json

Reads (never writes) the SVG sources in the Overleaf checkout. Each node row of a
figure lists ``runtime m / GPU % / speedup x`` for in-flight limits 1, 2, 4 and 8.
The output feeds the race above homepage Figure 7b. Every best speedup is checked
against the Figure 7b table so the two never disagree.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

FIG_DIR = Path("/liuyu2/overleaf-6ae951d1/paper/figures")
FILES = {
    "ABC-130K": "annotation-overlap-abc-130k-exp10.svg",
    "AgiBotWorld": "annotation-overlap-agibotworld-exp10.svg",
    "RoboTwin": "annotation-overlap-robotwin-exp9.svg",
    "ABC-Sim": "annotation-overlap-abc-sim-exp9.svg",
}
NODES = {  # label in the report figure -> label on the homepage
    "CLIP": "CLIP", "Optical flow": "Optical Flow", "DINOv2": "DINOv2", "Subtask (2 GPUs)": "Subtask",
    "Depth": "Depth", "Instance segmentation": "Instance", "Surface normal": "Normal", "Edge": "Edge",
}
LIMITS = (1, 2, 4, 8)
# best speedup per node in Figure 7b (ABC-130K, AgiBotWorld, RoboTwin, ABC-Sim)
FIG7B = {
    "CLIP": (2.66, 3.43, 1.33, 2.41), "Optical Flow": (2.24, 2.35, 1.58, 1.67),
    "DINOv2": (1.22, 1.33, 1.21, 1.78), "Subtask": (1.29, 1.46, 1.24, 1.32),
    "Depth": (1.43, 1.51, 1.17, 1.13), "Instance": (1.01, 1.04, 1.18, 1.08),
    "Normal": (1.09, 1.07, 1.05, 1.07), "Edge": (1.01, 1.03, 1.04, 1.05),
}


def parse(path: Path) -> dict[str, list[float]]:
    """Runtime in minutes at each in-flight limit, per node.

    Raises:
        ValueError: If a node row does not have four runtime/utilization/speedup triples.
    """
    texts = [t.strip() for t in re.findall(r"<text[^>]*>([^<]+)</text>", path.read_text())]
    out: dict[str, list[float]] = {}
    for k, t in enumerate(texts):
        if t not in NODES:
            continue
        row = texts[k + 1:k + 1 + 4 * 4]
        if len(row) != 16 or any(row[i + 1] != "m" for i in range(0, 16, 4)):
            raise ValueError(f"{path.name}: unexpected row for {t}: {row}")
        out[NODES[t]] = [float(row[i]) for i in range(0, 16, 4)]
    return out


def main() -> int:
    data = {ds: parse(FIG_DIR / name) for ds, name in FILES.items()}
    for j, ds in enumerate(FILES):
        for node, best in FIG7B.items():
            rt = data[ds][node]
            # runtimes are printed to 0.1 min, so recomputed ratios may differ slightly from the reported ones
            ratio = rt[0] / min(rt[1:])
            assert abs(ratio - best[j]) <= 0.06 * best[j], f"{ds} {node}: {ratio:.2f} vs {best[j]}"
    json.dump({"limits": LIMITS, "unit": "min", "datasets": list(FILES), "runtime": data}, sys.stdout, indent=1)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
