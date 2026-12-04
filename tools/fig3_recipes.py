#!/usr/bin/env python3
"""Generate the inline SVG of homepage Figure 2 ("one dataset, many training recipes").

Entry point:

    /liuyu2/project/envs/cosmos/bin/python \
        /liuyu2/project/annotation_release/repo/FACET_homepage/tools/fig3_recipes.py \
        > /liuyu2/project/annotation_release/work/homepage/fig3.svg

Prints the <svg> element only; it is pasted into homepage/index.html (#fig-index).
Pill widths are measured with the page font (DM Sans 700, cached under
``work/homepage/fonts``) so labels never overflow their pills.
"""

from __future__ import annotations

from pathlib import Path

from PIL import ImageFont

FONT_PATH = Path("/liuyu2/project/annotation_release/work/homepage/fonts/dmsans700.ttf")
PILL_FONT_PX = 10
_FONT = ImageFont.truetype(str(FONT_PATH), PILL_FONT_PX)

# short label, full name (the full name is the hover title); names follow the report
FILTERS = [
    ("Motionless", "Motionless trim"), ("Sudden change", "Sudden change"),
    ("Extreme value", "Extreme value"), ("Trend", "Trend alignment"),
    ("FK", "Forward-kinematics consistency"), ("Human motion", "Human motion trim"),
    ("Similarity", "Episode similarity"), ("Instruction", "Instruction consistency"),
    ("Video quality", "Video quality"), ("Video–state", "Video–state consistency"),
]
PRODUCTS = [  # short label, full name, colour (same accents as the charts)
    ("Depth", "Depth", "#D8914E"), ("Normal", "Surface normal", "#EECE7E"),
    ("Edge", "Edge", "#E4C09C"), ("Flow", "Optical flow", "#DBC520"),
    ("Instance", "Instance masks and tracks", "#7DC8E6"), ("DINOv2", "DINOv2 features", "#35AECD"),
    ("CLIP", "CLIP features", "#2D8BC4"), ("Subtask", "Subtasks and keyframes", "#E68086"),
    ("Camera pose", "Camera pose", "#A38BC9"), ("EE trace", "End-effector trace", "#BC83B8"),
]
RECIPES = [  # name, purpose, kept-by filters, learned products (illustrative)
    ("World model", "dense geometry and motion",
     ["Motionless", "Video quality"], ["Depth", "Normal", "Flow", "Instance"]),
    ("Hierarchical policy", "task structure", ["Similarity", "Instruction"], ["Subtask", "CLIP"]),
    ("Visuomotor policy", "embodiment and semantics",
     ["Motionless", "FK", "Video–state"], ["EE trace", "Camera pose", "DINOv2"]),
]
BLUE, BLUE_FILL, BLUE_INK, BLUE_PILL = "#1F64C8", "#DCEBFF", "#123E7C", "#1F64C8"
YEL, YEL_FILL, YEL_INK = "#D4A000", "#FFF3C4", "#7A5A00"
PH, PAD, GAP = 20, 7, 4  # pill height, horizontal text padding, gap between pills


def luminance(hex_color: str) -> float:
    """Relative luminance of an sRGB hex colour."""
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def pill_width(label: str) -> float:
    """Pill width for a label in the page font."""
    # browsers render 10 px DM Sans at a small optical size, ~8 % wider than the static cut
    return round(1.1 * _FONT.getlength(label) + 2 * PAD, 1)


def pill(x: float, y: float, label: str, name: str, fill: str) -> str:
    """One rounded label pill with a hover title."""
    ink = "#FFFFFF" if luminance(fill) < 0.22 else "#1E2D40"
    w = pill_width(label)
    return (f'<g class="d-tile"><title>{name}</title>'
            f'<rect x="{x}" y="{y}" width="{w}" height="{PH}" rx="10" fill="{fill}"/>'
            f'<text x="{x + w / 2:.1f}" y="{y + 13.8}" text-anchor="middle" fill="{ink}">{label}</text></g>')


def flow_pills(x0: float, y0: float, width: float, items: list[tuple[str, str, str]]) -> tuple[str, float]:
    """Wrap pills into rows inside ``width``; return markup and the y below the last row."""
    out, x, y = [], x0, y0
    for label, name, fill in items:
        w = pill_width(label)
        if x > x0 and x + w > x0 + width:
            x, y = x0, y + PH + GAP
        out.append(pill(x, y, label, name, fill))
        x += w + GAP
    return "".join(out), y + PH


def main() -> None:
    fmap = {label: (label, name, BLUE_PILL) for label, name in FILTERS}
    pmap = {label: (label, name, color) for label, name, color in PRODUCTS}
    s: list[str] = []

    # ---- column 2: the two pipelines (sized first; everything else aligns to them) ----
    bx, bw, inner = 206, 318, 290
    dfp_y = 44
    dfp_pills, dfp_end = flow_pills(bx + 14, dfp_y + 50, inner, list(fmap.values()))
    dfp_h = dfp_end - dfp_y + 14
    dap_y = dfp_y + dfp_h + 26
    dap_pills, dap_end = flow_pills(bx + 14, dap_y + 50, inner, list(pmap.values()))
    dap_h = dap_end - dap_y + 14
    bottom = dap_y + dap_h
    height = bottom + 4
    dfp_mid, dap_mid = dfp_y + dfp_h / 2, dap_y + dap_h / 2

    s.append(f'<svg viewBox="0 0 860 {height:.0f}" role="img" aria-labelledby="fig-index-t fig-index-d">')
    s.append('<title id="fig-index-t">Source recordings, two independent pipelines, one training view per model</title>')
    s.append('<desc id="fig-index-d">DFP and DAP both read the unchanged source recordings. DFP decides which '
             'samples a model may use and DAP generates its supervision; each model composes its own training '
             'view from both outputs by source index.</desc>')
    s.append('<defs>'
             f'<marker id="ahb" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{BLUE}"/></marker>'
             '<marker id="ahy" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#C99400"/></marker>'
             '<marker id="ahg" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#3E8E5A"/></marker>'
             '</defs>')

    # column titles share one baseline
    s.append('<text x="4" y="22" class="d-title">Source data</text>')
    s.append(f'<text x="{bx}" y="22" class="d-title">Pipelines</text>')

    for y, h, title, sub, fill, stroke, ink, markup in (
        (dfp_y, dfp_h, "DFP · which samples", "10 filters → exclusion intervals",
         BLUE_FILL, BLUE, BLUE_INK, dfp_pills),
        (dap_y, dap_h, "DAP · what supervision", "10 annotation types",
         YEL_FILL, YEL, YEL_INK, dap_pills),
    ):
        s.append(f'<rect x="{bx}" y="{y}" width="{bw}" height="{h:.0f}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="1.3"/>')
        s.append(f'<text x="{bx + 14}" y="{y + 22}" class="d-strong" fill="{ink}">{title}</text>')
        s.append(f'<text x="{bx + 14}" y="{y + 39}" class="d-small">{sub}</text>')
        s.append(markup)
    s.append(f'<text x="{bx + bw / 2}" y="{dfp_y + dfp_h + 17:.0f}" text-anchor="middle" class="d-tiny">run independently</text>')

    # ---- column 1: one store spanning both pipelines, so both inputs are straight arrows ----
    cx, rx_c, ry_c = 90, 72, 12
    top, bot = dfp_y + ry_c, bottom - ry_c
    s.append(f'<path d="M{cx - rx_c} {top}V{bot}A{rx_c} {ry_c} 0 0 0 {cx + rx_c} {bot}V{top}" fill="#EEF2F7" stroke="#64748B" stroke-width="1.2"/>'
             f'<ellipse cx="{cx}" cy="{top}" rx="{rx_c}" ry="{ry_c}" fill="#F8FAFC" stroke="#64748B" stroke-width="1.2"/>')
    s.append(f'<text x="{cx}" y="{top + 38}" text-anchor="middle" class="d-strong">Source recordings</text>'
             f'<text x="{cx}" y="{top + 56}" text-anchor="middle" class="d-note">LeRobot v3 · unchanged</text>')
    names = ("ABC-130K", "AgiBotWorld", "RoboTwin", "ABC-Sim")
    pill_w, step = 112, 28
    y0 = ((top + 70) + (bot - 26)) / 2 - (len(names) * step - 8) / 2  # centred between subtitle and footer
    for k, label in enumerate(names):
        y = y0 + k * step
        s.append(f'<rect x="{cx - pill_w / 2}" y="{y:.0f}" width="{pill_w}" height="20" rx="10" fill="#FFFFFF" stroke="#CBD5E1"/>'
                 f'<text x="{cx}" y="{y + 14:.0f}" text-anchor="middle" class="d-tiny">{label}</text>')
    s.append(f'<text x="{cx}" y="{bot - 6}" text-anchor="middle" class="d-note">episode · camera · frame</text>')
    for y_mid, color, mark in ((dfp_mid, BLUE, "ahb"), (dap_mid, "#C99400", "ahy")):
        s.append(f'<path d="M{cx + rx_c} {y_mid:.0f}H{bx - 3}" fill="none" stroke="{color}" stroke-width="1.6" marker-end="url(#{mark})"/>')

    # ---- column 3: per-model training views ----
    rx, rw = 584, 276
    s.append(f'<text x="{rx}" y="22" class="d-title">Training view per model</text>')
    node, r = (540, (dfp_mid + dap_mid) / 2), 7
    for y_from, color, sign in ((dfp_mid, BLUE, -1), (dap_mid, "#C99400", 1)):
        bend = y_from - sign * 8
        s.append(f'<path d="M{bx + bw} {y_from:.0f}H{node[0] - 8}Q{node[0]} {y_from:.0f} {node[0]} {bend:.0f}'
                 f'V{node[1] + sign * r:.0f}" fill="none" stroke="{color}" stroke-width="1.4"/>')
    s.append(f'<circle cx="{node[0]}" cy="{node[1]:.0f}" r="{r}" fill="#ECFDF3" stroke="#3E8E5A" stroke-width="1.4"/>'
             f'<text x="{node[0]}" y="{node[1] + 3.5:.0f}" text-anchor="middle" class="d-tiny" fill="#1F5F36">⋈</text>')
    card_h = 84
    gap = (bottom - dfp_y - 3 * card_h) / 2
    centres = [dfp_y + k * (card_h + gap) + card_h / 2 for k in range(3)]
    bus = rx - 22
    s.append(f'<path d="M{node[0] + r} {node[1]:.0f}H{bus}M{bus} {centres[0]:.0f}V{centres[-1]:.0f}" '
             f'fill="none" stroke="#3E8E5A" stroke-width="1.4" stroke-linecap="round"/>')
    for k, (name, _purpose, fkeys, pkeys) in enumerate(RECIPES):
        y = dfp_y + k * (card_h + gap)
        s.append(f'<path d="M{bus} {centres[k]:.0f}H{rx - 3}" fill="none" stroke="#3E8E5A" stroke-width="1.4" marker-end="url(#ahg)"/>')
        s.append(f'<rect x="{rx}" y="{y:.0f}" width="{rw}" height="{card_h}" rx="9" fill="#FFFFFF" stroke="#CBD5E1"/>')
        s.append(f'<text x="{rx + 12}" y="{y + 21:.0f}" class="d-strong">{name}</text>')
        for row, (verb, keys, table) in enumerate((("keep", fkeys, fmap), ("learn", pkeys, pmap))):
            ry = y + 32 + row * (PH + 6)
            s.append(f'<text x="{rx + 12}" y="{ry + 14:.0f}" class="d-tiny">{verb}</text>')
            markup, end = flow_pills(rx + 48, ry, rw - 60, [table[key] for key in keys])
            assert end == ry + PH, f"{name}: {verb} pills wrap past the card width"
            s.append(markup)
    s.append('</svg>')
    print("\n".join(s))


if __name__ == "__main__":
    main()
