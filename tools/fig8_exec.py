#!/usr/bin/env python3
"""Generate panel (b) of homepage Figure 6: in-flight limit 1 vs 2 as an explicit schedule.

Entry point:

    python3 /liuyu2/project/annotation_release/repo/FACET_homepage/tools/fig8_exec.py \
        > /liuyu2/project/annotation_release/work/homepage/fig8_panel_b.svg

Prints the SVG elements of panel (b) only (no <svg> wrapper); they replace the
markup after ``<!-- panel b -->`` inside ``#fig-exec`` in homepage/index.html.

Each task runs P (prepare, CPU, 2 units) -> I (infer, GPU, 2 units) -> W (write,
CPU, 1 unit). The schedules are schematic, not measured.
"""

from __future__ import annotations

P, I, W = 2, 2, 1
TASKS = 3
X0, U = 484, 23          # time origin (px) and px per unit
PANEL_X, PANEL_W = 429, 430
ROW_H = 16


def serial() -> tuple[list, list]:
    """In-flight limit 1: a task is admitted only after the previous one is written."""
    cpu, gpu, t = [], [], 0
    for k in range(1, TASKS + 1):
        cpu.append(("P", k, t, t + P)); gpu.append(("I", k, t + P, t + P + I))
        cpu.append(("W", k, t + P + I, t + P + I + W)); t += P + I + W
    return cpu, gpu


def overlapped() -> tuple[list, list]:
    """In-flight limit 2 (one CPU lane, one GPU lane): the next task is prepared while the GPU infers."""
    cpu = [("P", 1, 0, 2), ("P", 2, 2, 4), ("W", 1, 4, 5), ("P", 3, 5, 7), ("W", 2, 7, 8), ("W", 3, 9, 10)]
    gpu = [("I", 1, 2, 4), ("I", 2, 4, 6), ("I", 3, 7, 9)]
    return cpu, gpu


def validate(cpu: list, gpu: list, limit: int) -> None:
    """Check lane exclusivity, P -> I -> W order and the in-flight limit.

    Raises:
        AssertionError: If the schedule violates any rule.
    """
    for segs in (cpu, gpu):
        ordered = sorted(segs, key=lambda s: s[2])
        for (_, _, _, end), (_, _, start, _) in zip(ordered, ordered[1:]):
            assert end <= start, "two segments overlap on one lane"
    span = {(kind, k): (a, b) for kind, k, a, b in cpu + gpu}
    for k in range(1, TASKS + 1):
        assert span[("P", k)][1] <= span[("I", k)][0] and span[("I", k)][1] <= span[("W", k)][0], f"task {k} order"
        assert span[("P", k)][1] - span[("P", k)][0] == P and span[("I", k)][1] - span[("I", k)][0] == I
    for t in range(max(b for *_, b in cpu + gpu)):
        live = sum(span[("P", k)][0] <= t < span[("W", k)][1] for k in range(1, TASKS + 1))
        assert live <= limit, f"{live} tasks in flight at t={t}"


def lane(y: float, segs: list, total: int) -> str:
    """Draw one lane: segments plus dashed idle gaps on the GPU lane."""
    cls = {"P": "ln-prep", "I": "ln-infer", "W": "ln-write"}
    out = []
    for kind, k, a, b in segs:
        x, w = X0 + a * U, (b - a) * U
        out.append(f'<rect x="{x + 0.75:.1f}" y="{y}" width="{w - 1.5:.1f}" height="{ROW_H}" rx="3" class="{cls[kind]}"/>'
                   f'<text x="{x + w / 2:.1f}" y="{y + 11.5}" text-anchor="middle" class="d-seg">{kind}{k}</text>')
    return "".join(out)


def gaps(y: float, segs: list, total: int) -> str:
    """Dashed boxes where the GPU lane is idle before the schedule ends."""
    out, t = [], 0
    for _, _, a, b in sorted(segs, key=lambda s: s[2]):
        if a > t:
            out.append(f'<rect x="{X0 + t * U + 0.75:.1f}" y="{y}" width="{(a - t) * U - 1.5:.1f}" height="{ROW_H}" rx="3" class="ln-idle"/>')
        t = b
    if total > t:
        out.append(f'<rect x="{X0 + t * U + 0.75:.1f}" y="{y}" width="{(total - t) * U - 1.5:.1f}" height="{ROW_H}" rx="3" class="ln-idle"/>')
    return "".join(out)


def block(y0: float, title: str, cpu: list, gpu: list, end_cls: str, end_text: str) -> str:
    total = max(b for *_, b in cpu + gpu)
    s = [f'<text x="446" y="{y0}" class="d-strong">{title}</text>',
         f'<text x="446" y="{y0 + 22}" class="d-tiny">CPU</text>',
         f'<text x="446" y="{y0 + 44}" class="d-tiny">GPU</text>',
         gaps(y0 + 32, gpu, total), lane(y0 + 10, cpu, total), lane(y0 + 32, gpu, total)]
    ex = X0 + total * U
    color = "#3E8E5A" if end_cls == "d-ok" else "#94A3B8"
    s.append(f'<path d="M{ex} {y0 + 6}v{ROW_H * 2 + 12}" stroke="{color}" stroke-width="1.3" stroke-dasharray="3 3"/>')
    s.append(f'<text x="{ex - 4}" y="{y0}" text-anchor="end" class="{end_cls}">{end_text}</text>')
    return "".join(s)


def main() -> None:
    c1, g1 = serial()
    c2, g2 = overlapped()
    validate(c1, g1, 1)
    validate(c2, g2, 2)
    t1, t2 = max(b for *_, b in c1 + g1), max(b for *_, b in c2 + g2)
    assert X0 + t1 * U <= PANEL_X + PANEL_W - 16, "limit-1 timeline leaves panel (b)"
    parts = [
        f'<rect x="{PANEL_X}" y="1" width="{PANEL_W}" height="298" rx="12" fill="#FFFFFF" stroke="#CBD5E1"/>',
        '<text x="446" y="28" class="d-title">(b) Overlap preparation with inference</text>',
        '<text x="446" y="46" class="d-sub">one worker · each task: P prepare → I infer → W write · schematic</text>',
        block(76, "in-flight limit 1", c1, g1, "d-tiny", f"end · {t1} units"),
        block(150, "in-flight limit 2", c2, g2, "d-ok", f"end · {t2} units"),
        '<g transform="translate(446 220)">'
        '<rect width="12" height="10" rx="2" class="ln-prep"/><text x="17" y="9" class="d-tiny">prepare (CPU)</text>'
        '<rect x="104" width="12" height="10" rx="2" class="ln-infer"/><text x="121" y="9" class="d-tiny">infer (GPU)</text>'
        '<rect x="200" width="12" height="10" rx="2" class="ln-write"/><text x="217" y="9" class="d-tiny">write (CPU)</text>'
        '<rect x="290" width="12" height="10" rx="2" class="ln-idle"/><text x="307" y="9" class="d-tiny">GPU idle</text></g>',
        '<text x="446" y="254" class="d-note">With two tasks in flight, the next input is prepared while</text>',
        '<text x="446" y="270" class="d-note">the GPU runs; gains follow idle time (CLIP up to 3.43×,</text>',
        '<text x="446" y="286" class="d-note">edge ≤ 1.05×; measured in Figure 7b).</text>',
    ]
    print("\n".join("              " + p for p in parts))


if __name__ == "__main__":
    main()
