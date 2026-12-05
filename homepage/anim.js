/* FACET homepage — the interactive SVG step figures built from decoded release
   records (walkthrough.json, filters.json, records.json) and the policy study (policy.json). */
var FK = (function () {
  var NS = "http://www.w3.org/2000/svg";
  var ICON = {
    Pause: '<svg width="10" height="12" viewBox="0 0 10 12" aria-hidden="true"><rect width="3.5" height="12" rx="1" fill="currentColor"/><rect x="6.5" width="3.5" height="12" rx="1" fill="currentColor"/></svg>',
    Play: '<svg width="10" height="12" viewBox="0 0 10 12" aria-hidden="true"><path d="M1 .8L9.6 6 1 11.2z" fill="currentColor"/></svg>'
  };
  /* palette aligned with the technical report and unified blue chart family */
  var C = { navy: "#1E2D40", text: "#2F3E4E", grey: "#4C6478", grey2: "#64748B", rule: "#A9B8C6", grid: "#E2E8F0", accent: "#245A9E",
            green: "#DAF1D1", greenDeep: "#4F8F4B", red: "#C9503A", redLight: "#F9CFCA", redDeep: "#8E2F1F",
            box: "#EEF3F9", excl: "#F5EAE4", orange: "#D8914E", tint: "rgba(36,90,158,0.06)", mono: "DM Mono, ui-monospace, Menlo, monospace" };
  var MOD = { depth: "#D8914E", normal: "#EECE7E", edge: "#E4C09C", flow: "#DBC520", instance: "#7DC8E6",
              dinov2: "#35AECD", clip: "#2D8BC4", subtask: "#E68086", camera: "#A38BC9", ee: "#BC83B8" };
  var AXES = [["appearance", "Appearance"], ["geometry", "Geometry"], ["semantic", "Semantic"], ["plan", "Plan"], ["motion", "Motion"], ["embodiment", "Embodiment"]];
  var PRODUCTS = [
    { key: "depth", name: "Depth", model: "Depth Anything 3", axis: "geometry", gran: "video", tile: function (f) { return "depth_" + f + ".jpg"; } },
    { key: "normal", name: "Normal", model: "TransNormal-2", axis: "geometry", gran: "video", tile: function (f) { return "normal_" + f + ".jpg"; } },
    { key: "edge", name: "Edge", model: "SAUGE", axis: "geometry", gran: "video", tile: function (f) { return "edge_" + f + ".jpg"; } },
    { key: "flow", name: "Optical flow", model: "FreeFlow", axis: "motion", gran: "video", tile: function (f) { return "flow_" + f + ".jpg"; } },
    { key: "instance", name: "Instance", model: "Qwen3-VL + SAM 3.1", axis: "semantic", gran: "frame", tile: function (f) { return "instance_" + f + ".jpg"; } },
    { key: "dinov2", name: "DINOv2", model: "4M VQ", axis: "semantic", gran: "frame", tile: function (f) { return "dinov2_codes_" + f + ".png"; } },
    { key: "clip", name: "CLIP", model: "4M VQ", axis: "semantic", gran: "2 Hz", sampled: true, tile: function (f) { return "clip_codes_" + f + ".png"; } },
    { key: "subtask", name: "Subtask", model: "FLORA", axis: "plan", gran: "interval" },
    { key: "camera", name: "Camera pose", model: "silhouette fitting", axis: "embodiment", gran: "episode" },
    { key: "ee", name: "EE trace", model: "kinematics", axis: "embodiment", gran: "frame", tile: function (f) { return "ee_trace_" + f + ".jpg"; } }
  ];
  var DESC = {
    depth: "Depth Anything 3 \u00b7 encoded as video stream (per camera)",
    normal: "TransNormal-2 \u00b7 encoded as video stream",
    edge: "SAUGE \u00b7 encoded as video stream",
    flow: "FreeFlow \u00b7 encoded as video stream (one flow field per frame pair)",
    instance: "Qwen3-VL + SAM 3.1 \u00b7 per-frame masks, bounding boxes, and categories",
    dinov2: "4M VQ \u00b7 per-frame 32 \u00d7 32 token grid + 768-d feature",
    clip: "4M VQ \u00b7 2 Hz sampled 28 \u00d7 28 token grid + 512-d feature",
    ee: "Kinematics \u00b7 per-frame 2D image centroid and 3D position per arm",
    subtask: "FLORA \u00b7 interval-level natural-language subtask descriptions",
    camera: "Silhouette fitting \u00b7 4 \u00d7 4 static camera-to-reference transform"
  };
  PRODUCTS.forEach(function (p) { p.color = MOD[p.key]; });

  function mk(parent, tag, at) { var e = document.createElementNS(NS, tag); if (parent) parent.appendChild(e); for (var k in at) e.setAttribute(k, at[k]); return e; }
  function txt(parent, s, at) { var e = mk(parent, "text", at); e.textContent = s; return e; }
  function ease(u) { u = Math.min(1, Math.max(0, u)); return u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2; }
  function fmt(n) { return Number(n).toLocaleString("en-US"); }
  function seg(a, b) { return "[" + fmt(a) + ", " + fmt(b) + ")"; }
  function segs(list) { return list.map(function (s) { return seg(s[0], s[1]); }).join(" \u00b7 "); }
  function path(pts, X, Y) { return pts.map(function (p, i) { return (i ? "L" : "M") + X(p[0]).toFixed(1) + " " + Y(p[1]).toFixed(1); }).join(""); }
  function gapOf(keep, n, f) {
    var prev = 0;
    for (var i = 0; i < keep.length; i++) { if (f >= prev && f < keep[i][0]) return [prev, keep[i][0]]; prev = keep[i][1]; }
    return f >= prev && prev < n ? [prev, n] : null;
  }
  function line(parent, pts, X, Y, color, extra) {
    return mk(parent, "path", Object.assign({ d: path(pts, X, Y), fill: "none", stroke: color, "stroke-width": 1.9, "stroke-linejoin": "round" }, extra || {}));
  }
  var uid = 0;
  function image(parent, href, x, y, w, h, rx) {
    var id = "clip" + (++uid);
    var rectAt = { x: x, y: y, width: w, height: h };
    if (rx) rectAt.rx = rx;
    mk(mk(parent, "clipPath", { id: id }), "rect", rectAt);
    return mk(parent, "image", { href: href, x: x, y: y, width: w, height: h, preserveAspectRatio: "xMidYMid slice", "clip-path": "url(#" + id + ")" });
  }
  function width(t) { try { return t.getComputedTextLength(); } catch (e) { return t.textContent.length * 6; } }
  /* Cuts a label down to `max` and ends it with an ellipsis. The ellipsis is part of the
     budget, so a cut label never reaches past `max` into what is printed next to it. */
  function fit(t, max) {
    var whole = t.textContent, s = whole;
    while (s.length > 2 && width(t) > max) { s = s.slice(0, -2); t.textContent = s; }
    if (s === whole) return;
    do { t.textContent = s.trimEnd() + "\u2026"; s = s.slice(0, -2); } while (s.length > 2 && width(t) > max);
  }
  function tint(hex, amount) {
    var c = [1, 3, 5].map(function (i) { return parseInt(hex.substr(i, 2), 16); });
    return "#" + c.map(function (v) { return Math.round(v + (255 - v) * amount).toString(16).padStart(2, "0"); }).join("");
  }
  function deepen(hex, amount) {                // mix a colour toward black; gives pale fills a visible rim
    return "#" + [1, 3, 5].map(function (i) { return Math.round(parseInt(hex.substr(i, 2), 16) * (1 - amount)).toString(16).padStart(2, "0"); }).join("");
  }
  function fitSize(t, max) {                     // step a label's font size down until it fits `max`
    var s = parseFloat(t.getAttribute("font-size"));
    while (width(t) > max && s > 6.5) { s -= .5; t.setAttribute("font-size", s); }
  }
  function shuffle(a) { a = a.slice(); for (var i = a.length - 1; i > 0; i--) { var j = Math.floor(Math.random() * (i + 1)), t = a[i]; a[i] = a[j]; a[j] = t; } return a; }
  function matrix(g, m, x, y, size, color) {
    /* a 4 x 4 transform as four mono rows, wrapped in tall square brackets.
       The right bracket is placed from the measured width of the widest row.
       Returns the matrix's extent with `top`/`bottom` in the group's coordinates,
       so callers can put a caption right under it. */
    var widest = 0;
    for (var r = 0; r < 4; r++) {
      var row = txt(g, m.slice(r * 4, r * 4 + 4).map(function (v) { return (v >= 0 ? " " : "\u2212") + Math.abs(v).toFixed(2); }).join("  "), { x: x, y: y + r * size * 1.32, "font-size": size, "font-family": C.mono, fill: color || C.navy, "xml:space": "preserve" });
      widest = Math.max(widest, width(row));
    }
    var ink = color || C.navy, top = y - size * 0.98, bot = y + 3 * size * 1.32 + size * 0.34;   // top of row 1 .. below row 4's baseline
    var bw = Math.max(1.5, size * 0.14), arm = size * 0.5, pad = size * 0.9;
    var xl = x - pad, xr = x + widest + pad;         // bracket stems
    mk(g, "path", { d: "M" + (xl + arm).toFixed(1) + " " + top.toFixed(1) + "H" + xl.toFixed(1) + "V" + bot.toFixed(1) + "H" + (xl + arm).toFixed(1), fill: "none", stroke: ink, "stroke-width": bw, "stroke-linecap": "square", "stroke-linejoin": "miter" });
    mk(g, "path", { d: "M" + (xr - arm).toFixed(1) + " " + top.toFixed(1) + "H" + xr.toFixed(1) + "V" + bot.toFixed(1) + "H" + (xr - arm).toFixed(1), fill: "none", stroke: ink, "stroke-width": bw, "stroke-linecap": "square", "stroke-linejoin": "miter" });
    return { top: top, bottom: bot, height: bot - top, width: xr + bw - xl };
  }

  /* ================= Figure 1: one real episode through both pipelines ================= */
  var ROLL = 6.8;                                           // seconds each training-view selection is shown before re-rolling
  function buildWalk(svg, w, D, ctl) {
    var E = D.episode, R = D.records, frames = D.frames, keep = D.keep_segments, n = frames.length;
    var W = w ? 860 : 360, lab = w ? 68 : 38;
    var x0 = lab + 8, x1 = W - (w ? 18 : 6), pitch = (x1 - x0) / n, cw = Math.floor(pitch - (w ? 8 : 3));
    var fs = w ? 12 : 9, small = w ? 11.5 : 9;
    var hS = w ? 54 : 28, yS = 30, yL = yS + hS + (w ? 15 : 11), yD = yL + (w ? 26 : 18), hD = w ? 18 : 11;
    var yA = yD + hD + (w ? 28 : 18);
    svg.setAttribute("viewBox", "0 0 " + W + " " + 460);
    var bx = function (i) { return x0 + i * pitch; }, cx = function (i) { return bx(i) + cw / 2; };
    /* a gutter label, stepped down in size if a wider fallback font would push it into the content */
    function gutterLabel(s, y) { var t = txt(svg, s, { x: 4, y: y, "font-size": fs, "font-weight": 700, fill: C.navy, "letter-spacing": ".06em" }); fitSize(t, lab + 2); return t; }
    var ins = txt(svg, "", { x: x0, y: 15, "font-size": fs, fill: C.navy });
    mk(ins, "tspan", { "font-weight": 700 }).textContent = "Instruction: ";
    mk(ins, "tspan", { fill: C.grey }).textContent = w ? E.instruction + "  (" + E.dataset + ", ep. " + E.index + ", " + fmt(E.frames) + " frames)" : E.instruction;
    // SOURCE
    gutterLabel("SOURCE", yS + hS / 2 + 4);
    frames.forEach(function (f, i) {
      image(svg, "assets/real/rgb_" + f.frame + ".jpg", bx(i), yS, cw, hS, 3);
      mk(svg, "rect", { x: bx(i), y: yS, width: cw, height: hS, rx: 3, fill: "none", stroke: C.rule, "stroke-width": 1 });
      txt(svg, "f" + f.frame, { x: cx(i), y: yL, "font-size": small, fill: C.grey2, "text-anchor": "middle" });
    });
    // DFP
    gutterLabel("DFP", yD + hD / 2 + 4);
    mk(svg, "rect", { x: x0, y: yD, width: x1 - x0, height: hD, rx: 3, fill: C.green, stroke: C.greenDeep, "stroke-width": .9, "data-step": 0 });
    frames.forEach(function (f, i) {
      if (f.kept) return;
      var g = gapOf(keep, E.frames, f.frame);
      mk(svg, "rect", { x: bx(i) + 1, y: yD + 1, width: cw - 2, height: hD - 2, rx: 2, fill: C.excl, stroke: C.red, "stroke-width": 1.2, "data-step": 0, "data-delay": .5 });
      mk(svg, "rect", { x: bx(i) - 2, y: yS - 2, width: cw + 4, height: hS + 4, rx: 4, fill: "none", stroke: C.red, "stroke-width": 1.6, "data-step": 0, "data-delay": .3 });
      var why = f.flags.indexOf("motionless") >= 0 ? "idle head" : f.flags.indexOf("sudden_change") >= 0 ? "out of range \u00b7 sudden change" : "out of range";
      var label = w ? why + " " + seg(g[0], g[1]) : why.replace(" \u00b7 sudden change", " \u00b7 sudden");
      var t = txt(svg, label, { x: cx(i), y: yD - 7, "font-size": small, fill: C.red, "text-anchor": "middle", "data-step": 0, "data-delay": .9 });
      var half = width(t) / 2 + 2;
      t.setAttribute("x", Math.min(Math.max(cx(i), x0 + half), x1 - half).toFixed(1));
    });
    // DAP
    gutterLabel("DAP", yA + (w ? 15 : 12));
    var px = x0, row = 0, pills = {}, ph = w ? 24 : 17, pstep = w ? 29 : 20;
    PRODUCTS.forEach(function (p, k) {
      var g = mk(svg, "g", { "data-step": 1, "data-delay": k * .05, cursor: "pointer", role: "button" });
      g.appendChild(mk(null, "title")).textContent = p.name + " \u00b7 " + p.model + " \u00b7 " + p.gran;
      var t = txt(g, p.name, { x: 0, y: 0, "font-size": small, fill: C.navy, "font-weight": 500 });
      var pw = width(t) + 32;
      if (px + pw > x1 + 4 && px > x0) { px = x0; row++; }
      var y = yA + row * pstep;
      g.insertBefore(mk(null, "rect", { x: px.toFixed(1), y: y, width: pw.toFixed(1), height: ph, rx: ph / 2, fill: "#fff", stroke: p.color, "stroke-width": 1.3, "data-bg": 1 }), t);
      mk(g, "circle", { cx: (px + 12).toFixed(1), cy: y + ph / 2, r: 3.8, fill: p.color });
      t.setAttribute("x", (px + 21).toFixed(1)); t.setAttribute("y", y + ph / 2 + 4);
      g.addEventListener("click", function () { ctl.pick(p.key); });
      pills[p.key] = g; px += pw + 7;
    });
    var yTh = yA + (row + 1) * pstep + (w ? 12 : 8), hTh = w ? 52 : 26, mods = {}, modH = {};
    PRODUCTS.forEach(function (p) {
      var g = mk(svg, "g", { "data-mod": p.key, opacity: 0 });
      mods[p.key] = g;
      var bottom = yTh;                            // y of the lowest ink of this product
      if (p.key === "subtask") {
        var yb = yTh + 2, hb = w ? 15 : 10;
        R.subtasks.forEach(function (s2, j) {
          mk(g, "rect", { x: (x0 + (x1 - x0) * s2.start_frame / E.frames).toFixed(1), y: yb, width: Math.max(1, (x1 - x0) * (s2.end_frame - s2.start_frame) / E.frames - 1).toFixed(1), height: hb, rx: 1.5, fill: p.color, "fill-opacity": j % 2 ? .6 : .35 });
        });
        frames.forEach(function (f) {
          var x = x0 + (x1 - x0) * f.frame / E.frames;
          mk(g, "line", { x1: x, x2: x, y1: yb - 3, y2: yb + hb + 2, stroke: f.kept ? C.navy : C.red, "stroke-width": 1.1 });
        });
        var colW = (x1 - x0) / 2, ly = yb + hb + (w ? 18 : 12), lp = w ? 15 : 10.5, labW = 0;
        /* frame labels first, so each description clears the widest one ("f1095") */
        frames.forEach(function (f, i) {
          var lt = txt(g, "f" + f.frame, { x: x0 + (i % 2) * colW, y: ly + Math.floor(i / 2) * lp, "font-size": small, "font-weight": 700, fill: f.kept ? C.navy : C.red });
          labW = Math.max(labW, width(lt));
        });
        var dx = labW + (w ? 10 : 7);
        frames.forEach(function (f, i) {
          var s2 = R.subtasks.filter(function (q) { return q.start_frame <= f.frame && f.frame < q.end_frame; })[0];
          var t = txt(g, s2 ? s2.label : "", { x: x0 + (i % 2) * colW + dx, y: ly + Math.floor(i / 2) * lp, "font-size": small, fill: C.text }); fit(t, colW - dx - (w ? 8 : 5));
        });
        bottom = ly + Math.ceil(n / 2) * lp;
        var yDesc = bottom + (w ? 6 : 4);
        /* the descriptor shares its line with the counter on the right: it gets at most what
           is left once the counter's measured width is taken out */
        var cnt = txt(g, R.subtasks.length + " intervals over " + fmt(E.frames) + " frames", { x: x1, y: yDesc, "font-size": small, fill: C.grey, "text-anchor": "end" });
        fit(txt(g, DESC.subtask, { x: x0, y: yDesc, "font-size": small, fill: C.grey }), Math.min((x1 - x0) * .6, x1 - width(cnt) - x0 - 12));
        bottom = yDesc;
      } else if (p.key === "camera") {
        var ext = matrix(g, R.camera_pose, x0 + 14, yTh + (w ? 16 : 11), w ? 11 : 7.5);
        /* the descriptor sits directly under the brackets, a small gap only */
        var yCam = ext.bottom + (w ? 16 : 11);
        fit(txt(g, DESC.camera, { x: x0, y: yCam, "font-size": small, fill: C.grey }), x1 - x0);
        bottom = yCam;
      } else {
        frames.forEach(function (f, i) {
          image(g, "assets/real/" + p.tile(f.frame), bx(i), yTh + 4, cw, hTh, 3);
          mk(g, "rect", { x: bx(i), y: yTh + 4, width: cw, height: hTh, rx: 3, fill: "none", stroke: C.rule, "stroke-width": 1 });
        });
        var d = DESC[p.key];
        if (p.key === "flow" && R.flow_shown && R.flow_shown["0"]) d = "FreeFlow \u00b7 video stream  \u00b7  f0 and f150 are static; displaying nearest motion frames f" + R.flow_shown["0"] + " and f" + R.flow_shown["150"];
        var yDsc = yTh + 4 + hTh + (w ? 20 : 14);
        var dt = txt(g, d, { x: x0, y: yDsc, "font-size": small, fill: C.grey }); fit(dt, x1 - x0);
        bottom = yDsc;
      }
      /* how much vertical room this product needs below yTh, descriptor included */
      modH[p.key] = bottom - yTh + small * 0.35;
    });

    /* ---- TRAINING VIEW: three boxes, each one DFP selection composed with a
       DAP product set. Which frames a box keeps follows the real data: each
       filter name maps to the sampled frames it excludes in this episode. ---- */
    var FILTERS = [
      { name: "Motionless trim", excludes: [0] },
      { name: "Extreme value", excludes: [150, 1095] },
      { name: "Trend alignment", excludes: [] }, { name: "Sudden change", excludes: [] },
      { name: "FK consistency", excludes: [] }, { name: "Human motion", excludes: [] },
      { name: "Similarity", excludes: [] }, { name: "Instruction", excludes: [] },
      { name: "Video quality", excludes: [] }, { name: "Video\u2013state", excludes: [] }
    ];
    var NV = 3, gapV = w ? 16 : 8, vw = Math.floor((x1 - x0 - gapV * (NV - 1)) / NV);
    var pad = w ? 12 : 7, cell = w ? 17 : 8, cgap = w ? 3 : 2, dotR = w ? 7 : 4.5, offR = w ? 3.5 : 0, pitch = 15;   // pitch: 13px chips keep a 2px gap when stacked
    var cellsX = pad + (w ? 38 : 0);                     // the "KEEP" label takes the same column beside the cells as "DAP" beside the dots
    /* vertical skeleton of a box, shared with fillView so the height cannot drift
       from the content: header, check list, frame cells, product dots */
    var cwid = Math.min(cell, Math.floor((vw - pad - cellsX - (n - 1) * cgap) / n)), chg = Math.round(cwid * 0.75);
    var headY = pad + (w ? 11 : 8);                       // baseline of the box's header line
    var rowY = headY + (w ? 19 : 14);                     // baseline of the first check row
    var yFrames = rowY + (w ? 4 : 2) * pitch + (w ? 15 : 13); // top of the frame cells; narrow reserves three chip lines
    var yDots = yFrames + chg + (w ? 20 : 30);              // centre of the product dots
    var vh = yDots + dotR + pad;
    var views = [], vGroup = mk(svg, "g", { "data-step": 2 });
    for (var v = 0; v < NV; v++) {
      var vx = x0 + v * (vw + gapV);
      var vg = mk(vGroup, "g", { "data-view": v });
      var box = mk(vg, "rect", { x: vx, y: 0, width: vw, height: vh, rx: 8, fill: "#fff", stroke: C.rule, "stroke-width": 1.2 });
      /* DFP: the ten checks, the chosen ones highlighted (filled at compose time) */
      var chips = mk(vg, "g", { "data-part": "filters" });
      /* the nine frames, kept / excluded (filled at compose time) */
      var cells = mk(vg, "g", { "data-part": "frames" });
      /* DAP: the ten products as dots, the chosen ones enlarged (filled at compose time) */
      var dots = mk(vg, "g", { "data-part": "dots" });
      views.push({ i: v, x: vx, chips: chips, cells: cells, dots: dots, drop: [] });
    }
    var GAP_V = w ? 34 : 22;                                // DAP content -> training-view row

    svg.__walk = { mods: mods, pills: pills, modH: modH, views: views, vGroup: vGroup, yTh: yTh, gapV: GAP_V, vh: vh, vbW: W, lab: lab,
      vw: vw, pad: pad, cwid: cwid, chg: chg, cgap: cgap, cellsX: cellsX, headY: headY, rowY: rowY, yFrames: yFrames, yDots: yDots, pitch: pitch, dotR: dotR, offR: offR,
      filters: FILTERS, n: n, frames: frames, vFilled: false, vPhase: -1,
      order: shuffle(PRODUCTS.map(function (p) { return p.key; })) };
  }

  /* Lay out one view box for a given (filters, products) selection. Wide boxes
     list all ten checks and all ten products, so the selection reads as one:
     the chosen checks become filled chips and the chosen products grow into
     large dots. Narrow boxes only have room for the chosen items. Every chosen
     item is recorded in `view.drop` with its distance from the box's top edge,
     which drawWalk uses to let it fall into place. */
  function fillView(S, view, filterIdx, prodKeys, w) {
    var vx = view.x, pad = S.pad, vw = S.vw, fs = w ? 10 : 8.5;
    [view.chips, view.cells, view.dots].forEach(function (part) { while (part.firstChild) part.removeChild(part.firstChild); });
    view.drop = [];
    var chosen = {}, on = {};
    filterIdx.forEach(function (fi) { chosen[fi] = true; });
    prodKeys.forEach(function (key) { on[key] = true; });

    function drop(g, x, y) { view.drop.push({ g: g, x: x, y: y }); }
    /* one highlighted filter chip, as a group so that it falls as a unit */
    function chip(name, max) {
      var g = mk(view.chips, "g"), t = txt(g, name, { x: 6, y: 0, "font-size": fs, "font-weight": 600, fill: C.greenDeep });
      fitSize(t, max - 12);                                // a name never outgrows its column or box
      var cw = width(t) + 12, r = mk(null, "rect", { y: -10, width: cw.toFixed(1), height: 13, rx: 6.5, fill: C.green, stroke: C.greenDeep, "stroke-width": 1 });
      g.insertBefore(r, t);
      return { g: g, rect: r, text: t, w: cw };
    }
    function place(c, lx, by) {
      c.g.setAttribute("transform", "translate(" + lx.toFixed(1) + " 0)");
      c.text.setAttribute("y", by); c.rect.setAttribute("y", (by - 10).toFixed(1));
    }

    var head = { "font-size": fs, "font-weight": 700, "letter-spacing": ".06em" };
    txt(view.chips, w ? "DFP" : "VIEW " + (view.i + 1), Object.assign({ x: vx + pad, y: S.headY, fill: w ? C.navy : C.grey2 }, head));
    if (w) txt(view.chips, "VIEW " + (view.i + 1), Object.assign({ x: vx + vw - pad, y: S.headY, fill: C.grey2, "text-anchor": "end" }, head));

    /* DFP checks: a two-column list in wide (all ten), a wrapped run of the chosen ones in narrow */
    var cy = S.rowY, pitch = S.pitch, colW = (vw - 2 * pad) / 2, cx = vx + pad, chipMax = w ? colW - 6 : vw - 2 * pad - 4;
    S.filters.forEach(function (f, i) {
      var isOn = !!chosen[i], lx = vx + pad + (i % 2) * colW, by = cy + Math.floor(i / 2) * pitch;
      if (w && !isOn) txt(view.chips, f.name, { x: lx, y: by, "font-size": fs, fill: C.grey2 });
      if (!isOn) return;
      var c = chip(f.name, chipMax);
      if (!w) {
        if (cx + c.w > vx + vw - pad && cx > vx + pad) { cx = vx + pad; cy += pitch; }
        lx = cx; by = cy; cx += c.w + 4;
      }
      place(c, lx, by); drop(c.g, lx, by - 10);
    });

    /* filtering result over the sampled frames: a frame is excluded if any chosen
       check excludes it. Wide boxes show the frames themselves, the excluded ones
       washed out; there is deliberately no "k/9" count, since the nine are samples
       from a 2,016-frame episode and not a tally of it. */
    var excl = {}, x0c = vx + S.cellsX;
    filterIdx.forEach(function (fi) { S.filters[fi].excludes.forEach(function (fr) { excl[fr] = 1; }); });
    if (w) txt(view.cells, "KEEP", { x: vx + pad, y: S.yFrames + S.chg / 2 + 3.5, "font-size": fs, "font-weight": 700, fill: C.navy, "letter-spacing": ".06em" });
    S.frames.forEach(function (f, i) {
      var isExcl = !!excl[f.frame], x = (x0c + i * (S.cwid + S.cgap)).toFixed(1);
      if (w) image(view.cells, "assets/real/rgb_" + f.frame + ".jpg", x, S.yFrames, S.cwid, S.chg, 2);
      mk(view.cells, "rect", { x: x, y: S.yFrames, width: S.cwid, height: S.chg, rx: 2, fill: isExcl ? C.excl : (w ? "none" : C.green), "fill-opacity": w ? .88 : 1, stroke: isExcl ? C.red : C.greenDeep, "stroke-width": 1 });
    });

    /* DAP products: one dot each in the pill row's order; the "DAP" label sits beside the dots in wide, above them in narrow */
    var step = w ? 18 : Math.min(11, (vw - 2 * pad - 2 * S.dotR) / Math.max(1, prodKeys.length - 1)), dx = vx + pad + (w ? 38 : 0);
    txt(view.dots, "DAP", { x: vx + pad, y: w ? S.yDots + 3.5 : S.yDots - 11, "font-size": w ? fs : 7.5, "font-weight": 700, fill: C.navy, "letter-spacing": ".06em" });
    PRODUCTS.forEach(function (p) {
      var isOn = !!on[p.key], x = dx;
      if (!w && !isOn) return;                            // narrow: only the chosen products take a slot
      dx += step;
      var c = mk(view.dots, "circle", { cx: x.toFixed(1), cy: S.yDots, r: isOn ? S.dotR : S.offR, fill: isOn ? p.color : "#fff", stroke: isOn ? deepen(p.color, .25) : C.rule, "stroke-width": isOn ? 1 : 1.2 });
      if (isOn) drop(c, 0, S.yDots - S.dotR);
    });
  }

  function drawWalk(t, picked, svg, START) {
    var S = svg.__walk; if (!S) return;
    var w = svg.__wide;
    var settle = .3, slot = 3.8;                             // records follow the pills by `settle`; each is on show one slot
    var base = ease((t - START[1] - settle) / .5);
    /* which product the Animate step is cycling through right now (none if the
       reader has pinned one with `picked`) */
    var phaseA = Math.max(0, Math.min(t, START[2] - .01) - START[1] - settle), idx = -1, frac = 0;
    if (phaseA > 0) { idx = Math.floor(phaseA / slot) % S.order.length; frac = (phaseA / slot) % 1; }
    var shown = picked || (idx >= 0 ? S.order[idx] : null);
    PRODUCTS.forEach(function (p) {
      var op = 0, on = false;
      if (picked) { op = p.key === picked ? base : 0; on = p.key === picked; }
      else if (idx >= 0) {
        var k = S.order.indexOf(p.key);
        if (k === idx) { op = base * (1 - Math.max(0, (frac - .82) / .18)); on = true; }
        if (k === (idx + 1) % S.order.length) op = base * Math.max(0, (frac - .82) / .18);
      }
      S.mods[p.key].setAttribute("opacity", op.toFixed(3));
      S.pills[p.key].querySelector("rect").setAttribute("fill", on ? tint(p.color, .82) : "#fff");
    });

    /* ---- training-view row ----
       It sits a fixed gap below the product on show, so the gap adapts to the
       product (a thumbnail strip is shorter than the subtask list) instead of
       reserving the tallest product's room. Once a product is pinned, that
       product's height is used; before any is shown, the tallest. */
    var maxH = 0;
    Object.keys(S.modH).forEach(function (k) { maxH = Math.max(maxH, S.modH[k]); });
    var hNow = shown ? S.modH[shown] : maxH;
    var yV = S.yTh + hNow + S.gapV;
    var u = ease((t - START[2] - .3) / .8);              // compose entrance 0..1
    var tC = Math.max(0, t - START[2] - .3);             // seconds into the Compose step
    S.vGroup.setAttribute("transform", "translate(0 " + (yV - (1 - u) * 18).toFixed(2) + ")");
    svg.setAttribute("viewBox", "0 0 " + S.vbW + " " + (yV + S.vh + (w ? 16 : 10)).toFixed(1));
    if (!S.vLabel) {
      /* on two lines: the gutter fits "TRAINING" but not "TRAINING VIEW" */
      S.vLabel = mk(svg, "g", { "data-step": 2 });
      S.vLines = ["TRAINING", "VIEW"].map(function (s) { return txt(S.vLabel, s, { x: 4, y: 0, "font-size": w ? 12 : 9, "font-weight": 700, fill: C.navy, "letter-spacing": ".06em" }); });
      fitSize(S.vLines[0], S.lab - 6);
      S.vLines[1].setAttribute("font-size", S.vLines[0].getAttribute("font-size"));
    }
    var lf = parseFloat(S.vLines[0].getAttribute("font-size"));
    S.vLines.forEach(function (el, i) { el.setAttribute("y", (yV + S.vh / 2 - (lf + 1) / 2 + i * (lf + 1) + 4).toFixed(1)); });

    /* compose step: each box gets a fresh random (checks x products) selection,
       re-rolled every ROLL seconds while the step plays, and the chosen checks
       and products drop into the box one after another */
    if (u > 0) {
      var phase = Math.floor(tC / ROLL);
      if (phase !== S.vPhase || !S.vFilled) {
        S.vPhase = phase; S.vFilled = true;
        S.views.forEach(function (view) {
          var picks = shuffle(S.filters.map(function (_, i) { return i; })).slice(0, 1 + Math.floor(Math.random() * 3)).sort(function (a, b) { return a - b; });   // 1..3 checks
          var prods = shuffle(PRODUCTS.map(function (p) { return p.key; })).slice(0, 2 + Math.floor(Math.random() * 5));                                          // 2..6 products
          fillView(S, view, picks, prods, w);
        });
      }
      /* the first selection waits for the row to arrive; later ones just take a beat after the last */
      var tl = (picked ? 1e3 : tC - phase * ROLL) - .7;      // half speed: items fall for 0.9 s, 0.16 s apart
      S.views.forEach(function (view) {
        view.cells.setAttribute("opacity", ease((tl - .9) / .6).toFixed(3));    // the result follows the checks that cause it
        view.drop.forEach(function (d, k) {
          var a = Math.min(1, Math.max(0, (tl - k * .16) / .9));
          a = 1 - Math.pow(1 - a, 3);                     // ease-out: it lands, it does not float in
          d.g.setAttribute("transform", "translate(" + d.x.toFixed(1) + " " + (-(1 - a) * d.y).toFixed(2) + ")");
          d.g.setAttribute("opacity", a.toFixed(3));
        });
      });
    }
  }

  /* ================= Figure 2: the ten DFP checks ================= */
  function buildFilters(svg, w, F) {
    var W = w ? 860 : 360;
    var px0 = w ? 46 : 26, px1 = w ? 700 : 336, py0 = w ? 30 : 24, py1 = w ? 228 : 152;
    var by = py1 + (w ? 30 : 46), bh = w ? 16 : 11, H = by + bh + (w ? 36 : 30);
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    var fs = w ? 12 : 9.5, tick = w ? 11 : 8.5;
    var ep83 = { name: "ABC-130K, ep. 83", frames: F.episode.frames, keep: F.episode.keep_segments };
    var WF = [0, 60, 150, 450, 795, 1095, 1200, 1500, 1950];
    function axis(g, y) { y = y === undefined ? py1 : y; mk(g, "line", { x1: px0, x2: px1, y1: y, y2: y, stroke: C.rule, "stroke-width": 1.1 }); }
    function badge(g, pass, label) {
      var wb = label.length * 7 + 32, x = px1, y = 16;
      mk(g, "rect", { x: (x - wb).toFixed(1), y: y - 15, width: wb.toFixed(1), height: 22, rx: 11, fill: pass ? C.green : C.redLight, stroke: pass ? C.greenDeep : C.red, "stroke-width": 1 });
      mk(g, "circle", { cx: (x - wb + 14).toFixed(1), cy: y - 4, r: 4, fill: pass ? C.greenDeep : C.red });
      txt(g, label, { x: (x - wb + 24).toFixed(1), y: y, "font-size": 11, "font-weight": 700, fill: pass ? C.greenDeep : C.red, "letter-spacing": ".08em" });
    }
    function extent(pts, pad) { var lo = Infinity, hi = -Infinity; pts.forEach(function (p) { lo = Math.min(lo, p[1]); hi = Math.max(hi, p[1]); }); var d = (hi - lo) * (pad || .12) || 1; return [lo - d, hi + d]; }
    function legend(g, items) {
      items.forEach(function (it, j) {
        var x = w ? px1 + 16 : px0 + j * 150, y = w ? py0 + 64 + j * 22 : py1 + 30;
        mk(g, "line", { x1: x, x2: x + 16, y1: y - 4, y2: y - 4, stroke: it[1], "stroke-width": it[3] || 2, "stroke-dasharray": it[2] || "none", "stroke-opacity": it[3] ? .8 : 1 });
        txt(g, it[0], { x: x + 22, y: y, "font-size": tick, fill: C.grey });
      });
    }
    function bar(g, ep, win, note2) {
      var X = function (f) { return px0 + (px1 - px0) * f / ep.frames; };
      if (!ep.keep) mk(g, "rect", { x: px0, y: by, width: px1 - px0, height: bh, rx: 3, fill: "#F3F4F6", stroke: C.rule, "stroke-width": .8 });
      else if (ep.keep.length) {
        mk(g, "rect", { x: px0, y: by, width: px1 - px0, height: bh, rx: 3, fill: C.green, stroke: C.greenDeep, "stroke-width": .8 });
        var prev = 0;
        ep.keep.concat([[ep.frames, ep.frames]]).forEach(function (s) { if (s[0] > prev) mk(g, "rect", { x: X(prev).toFixed(1), y: by + .5, width: Math.max(2, X(s[0]) - X(prev)).toFixed(1), height: bh - 1, fill: C.excl, stroke: C.red, "stroke-width": 1 }); prev = s[1]; });
      } else mk(g, "rect", { x: px0, y: by, width: px1 - px0, height: bh, rx: 3, fill: C.excl, stroke: C.red, "stroke-width": 1 });
      if (win) mk(g, "rect", { x: X(win[0]).toFixed(1), y: by - 6, width: Math.max(3, X(win[1]) - X(win[0])).toFixed(1), height: 3.5, rx: 1.5, fill: C.navy });
      var note = !ep.keep ? note2 : ep.keep.length ? "Retained: " + segs(ep.keep) : "Retained: none \u2014 full episode excluded (" + fmt(ep.frames) + " frames)";
      var t = txt(g, note, { x: px0, y: by + bh + (w ? 18 : 14), "font-size": tick, fill: !ep.keep ? C.grey : ep.keep.length ? C.greenDeep : C.red });
      fit(t, px1 - px0);
    }
    function base(g, ep, win, sig) {
      var X = function (f) { return px0 + (px1 - px0) * (f - win[0]) / (win[1] - win[0]); };
      axis(g);
      txt(g, fmt(Math.round(win[0])), { x: px0, y: py1 + 15, "font-size": tick, fill: C.grey2 });
      if (w) { var t = txt(g, sig + "  \u00b7  " + ep.name, { x: px1, y: py1 + 15, "font-size": tick, fill: C.grey, "text-anchor": "end" }); fit(t, px1 - px0 - 70); }
      else txt(g, ep.name, { x: px1, y: py1 + 15, "font-size": tick, fill: C.grey, "text-anchor": "end" });   // bottom right: the top right belongs to the badge
      bar(g, ep, win);
      return X;
    }
    function shade(g, x0, x1, color, opacity) { mk(g, "rect", { x: x0.toFixed(1), y: py0, width: Math.max(2, x1 - x0).toFixed(1), height: py1 - py0, fill: color || C.redLight, "fill-opacity": opacity || .72 }); }
    function finding(g, s, x, color) {
      var t = txt(g, s, { x: x.toFixed(1), y: 15, "font-size": fs, "font-weight": 500, fill: color || C.red, "text-anchor": "middle" });
      var half = width(t) / 2 + 2;
      t.setAttribute("x", Math.min(Math.max(x, px0 + half), px1 - half - (w ? 92 : 64)).toFixed(1));   // keeps clear of the badge at the top right
    }
    function dashed(g, y, label, color, dash, below, left) {
      mk(g, "line", { x1: px0, x2: px1, y1: y.toFixed(1), y2: y.toFixed(1), stroke: color || C.grey, "stroke-width": 1, "stroke-dasharray": dash || "4 3" });
      /* the label gets a white halo: where the signal runs along its threshold, the words stay legible */
      if (label) txt(g, label, { x: left ? px0 + 6 : px1 - 6, y: y + (below ? 13 : -5), "font-size": tick, fill: color || C.grey, "text-anchor": left ? "start" : "end", "paint-order": "stroke", stroke: "#fff", "stroke-width": 3, "stroke-linejoin": "round" });
    }
    var hm = F.human_motion, sm = F.episode_similarity, vs = F.video_state;
    var specs = [
      { name: "Motionless trim", ep: ep83, win: [0, 119], sig: "activity score across 12 joints",
        draw: function (g, X) {
          var m = F.motionless, Y = function (v) { return py1 - (py1 - py0) * v / 1.35; };
          dashed(g, Y(m.threshold), "threshold " + m.threshold.toFixed(3), null, null, true);
          shade(g, X(m.trim[0][0]), X(m.trim[0][1]));
          finding(g, "idle head " + seg(m.trim[0][0], m.trim[0][1]), X(60));
          line(g, m.activity_window, X, Y, C.navy);
        } },
      { name: "Sudden change", ep: ep83, win: F.sudden_change.window, sig: "action_right[3]",
        draw: function (g, X) {
          /* two stacked plots: the signal on top, and below it the residual that the check
             actually thresholds. The smoothed reference runs under the recorded signal as a
             band: the two coincide almost everywhere, and only the band makes that visible. */
          var s = F.sudden_change, lim = 0.0899727162;          // residual limit, as quoted in s.reason
          var mb = py1 - (w ? 66 : 48), st = py1 - (w ? 44 : 38);
          var yr = extent(s.raw_window), Y = function (v) { return mb - (mb - py0) * (v - yr[0]) / (yr[1] - yr[0]); };
          var top = Math.max(lim * 1.6, Math.max.apply(null, s.residual_window.map(function (p) { return p[1]; })) * 1.12), Yr = function (v) { return py1 - (py1 - st) * v / top; };
          var fl = s.frames.filter(function (f) { return f >= s.window[0] && f <= s.window[1]; });
          fl.forEach(function (f) { shade(g, X(f - .5), X(f + .5)); });            // spans both plots
          axis(g, mb);
          line(g, s.reference_window, X, Y, C.orange, { "stroke-width": w ? 4.5 : 3.5, "stroke-opacity": .55 });
          line(g, s.raw_window, X, Y, C.navy, { "stroke-width": 1.7 });
          fl.forEach(function (f) { var i = s.raw_window.findIndex(function (p) { return p[0] === f; }); if (i >= 0) mk(g, "circle", { cx: X(f).toFixed(1), cy: Y(s.raw_window[i][1]).toFixed(1), r: w ? 4.8 : 3.5, fill: "#fff", stroke: C.red, "stroke-width": 1.6 }); });
          finding(g, "sudden change at f" + fmt(fl[0]) + "\u2013f" + fmt(fl[fl.length - 1]), X(fl[0]));
          legend(g, [["recorded", C.navy, null, 1.7], ["smoothed reference", C.orange, null, 4.5]]);
          var res = s.residual_window, last = res[res.length - 1];
          mk(g, "path", { d: path(res, X, Yr) + "L" + X(last[0]).toFixed(1) + " " + py1 + "L" + X(res[0][0]).toFixed(1) + " " + py1 + "Z", fill: C.orange, "fill-opacity": .22 });
          line(g, res, X, Yr, C.orange, { "stroke-width": 1.4 });
          dashed(g, Yr(lim), "limit " + lim.toFixed(3));
          txt(g, "residual |x \u2212 reference|", { x: w ? px0 : px0 + 4, y: w ? st - 6 : st + 10, "font-size": tick, fill: C.grey });
        } },
      { name: "Extreme value", ep: ep83, win: F.extreme_value.window, sig: "action_right[4]",
        draw: function (g, X) {
          /* the fixed -0.1..2.0 scale keeps the signal large; the envelope is clipped to the
             plot, and a bound that falls below it is named at the bottom instead of being
             drawn off-canvas (q1 - 10% = -1.50 never used to appear) */
          var e = F.extreme_value, Y = function (v) { return py1 - (py1 - py0) * (v + .1) / 2.1; }, yHi = Y(e.allowed[1]), yLo = Y(e.allowed[0]);
          mk(g, "rect", { x: px0, y: Math.max(py0, yHi).toFixed(1), width: px1 - px0, height: (Math.min(py1, yLo) - Math.max(py0, yHi)).toFixed(1), fill: C.accent, "fill-opacity": .06 });
          dashed(g, yHi, "q99 + 10% = " + e.allowed[1].toFixed(2));
          if (yLo <= py1) dashed(g, yLo, "q1 \u2212 10% = " + e.allowed[0].toFixed(2), null, null, true);
          else txt(g, "q1 \u2212 10% = " + e.allowed[0].toFixed(2) + " (below the plotted range)", { x: px1 - 6, y: py1 - 6, "font-size": tick, fill: C.grey, "text-anchor": "end" });   // the signal leaves the bottom right free
          var ivs = e.intervals.filter(function (iv) { return iv[0] < e.window[1] && iv[1] > e.window[0]; });
          ivs.forEach(function (iv) { shade(g, X(Math.max(iv[0], e.window[0])), X(Math.min(iv[1], e.window[1]))); });
          finding(g, "out of range " + seg(ivs[0][0], ivs[0][1]), X((Math.max(ivs[0][0], e.window[0]) + Math.min(ivs[0][1], e.window[1])) / 2));
          line(g, e.raw_window, X, Y, C.navy);
        } },
      { name: "Trend alignment", ep: { name: "ABC-130K, ep. 5", frames: F.trend_alignment.frames, keep: F.trend_alignment.keep_segments }, win: F.trend_alignment.window, sig: "state.left.joint3 vs. action",
        draw: function (g, X) {
          var tr = F.trend_alignment, yr = extent(tr.state_window.concat(tr.action_window)), Y = function (v) { return py1 - (py1 - py0) * (v - yr[0]) / (yr[1] - yr[0]); };
          mk(g, "rect", { x: px0, y: py0, width: px1 - px0, height: py1 - py0, fill: C.tint });
          line(g, tr.action_window, X, Y, C.orange, { "stroke-width": 1.7 });
          line(g, tr.state_window, X, Y, C.navy);
          finding(g, "episode rejected \u00b7 direction agreement " + tr.da.toFixed(2) + " < " + tr.threshold, (px0 + px1) / 2);
          legend(g, [["state", C.navy], ["action", C.orange]]);
        } },
      { name: "FK consistency", ep: { name: "AgiBotWorld, ep. " + F.fk_consistency.episode, frames: F.fk_consistency.frames, keep: F.fk_consistency.keep_segments }, win: [1152, 1392], sig: "URDF forward-kinematics translation error",
        draw: function (g, X) {
          /* the error is ~0 on every sampled frame except two, so the window is centred on
             those two: over the whole episode they merge into one spike. The band above the
             threshold is tinted, the two samples are ringed, and the flat baseline is spelled
             out, since it is the finding's other half. */
          var fk = F.fk_consistency, th = fk.arms.left.threshold, Y = function (v) { return py1 - (py1 - py0) * v / .095; };
          var arms = [["left", MOD.ee], ["right", "#7B4B9E"]], over = [], rest = 0;
          mk(g, "rect", { x: px0, y: py0, width: px1 - px0, height: (Y(th) - py0).toFixed(1), fill: C.redLight, "fill-opacity": .14 });
          dashed(g, Y(th), "threshold " + th + " m", C.red, "5 3", w, true);      // above its line on a phone, clear of the baseline note
          arms.forEach(function (a) {
            var pts = fk.arms[a[0]].trans_errors.filter(function (p) { return p[0] >= 1152 && p[0] <= 1392; });
            line(g, pts, X, Y, a[1], { "stroke-width": 1.6 });
            pts.forEach(function (p) {
              if (p[1] > th) { if (over.indexOf(p[0]) < 0) over.push(p[0]); mk(g, "circle", { cx: X(p[0]).toFixed(1), cy: Y(p[1]).toFixed(1), r: w ? 4 : 3, fill: "#fff", stroke: a[1], "stroke-width": 1.6 }); }
              else rest = Math.max(rest, p[1]);
            });
          });
          finding(g, (w ? "episode rejected \u00b7 " : "rejected \u00b7 ") + "max translation error " + fk.arms.left.max.toFixed(3) + " m", (px0 + px1) / 2 + (w ? 40 : 0));
          txt(g, fk.arms.left.max.toFixed(3) + " m at " + over.map(function (f) { return "f" + fmt(f); }).join(" and "), { x: (X(over[over.length - 1]) + (w ? 12 : 7)).toFixed(1), y: (Y(fk.arms.left.max) + 14).toFixed(1), "font-size": w ? 10.5 : 8.5, "font-weight": 600, fill: C.red });
          txt(g, (w ? "every other sampled frame " : "all others ") + "\u2264 " + rest.toFixed(5) + " m", { x: px0 + 6, y: py1 - (w ? 6 : 4), "font-size": w ? 10.5 : 8.5, fill: C.grey });
          legend(g, [["left arm", MOD.ee], ["right arm", "#7B4B9E"]]);
        } },
      { name: "Human motion trim", ep: { name: "HiFi-UMI-2K-v3, ep. " + hm.episode, frames: hm.frames, keep: hm.keep_segments }, win: [0, hm.searched_until], sig: "bimanual shared horizontal speed",
        draw: function (g, X) {
          var Y = function (v) { return py1 - (py1 - py0) * v / .45; };
          dashed(g, Y(hm.min_common_speed), null, null, null, true, true);
          shade(g, X(hm.trim[0]), X(hm.trim[1]));
          legend(g, [["shared horiz. speed", C.navy], ["min " + hm.min_common_speed + " m/s", C.grey, "3 3"]]);
          line(g, hm.hspeed, X, Y, C.navy);
          finding(g, "trim " + seg(hm.trim[0], hm.trim[1]) + " \u00b7 " + (hm.trim[1] / hm.fps).toFixed(1) + " s pre-task approach", X(75));
          var run = hm.motion_runs[0];
          txt(g, "shared motion " + seg(run[0], run[1]), { x: X((run[0] + run[1]) / 2), y: py1 - 11, "font-size": tick, fill: C.greenDeep, "text-anchor": "middle", "font-weight": 700 });
        } },
      { name: "Episode similarity", ep: { name: "HiFi-UMI-2K-v3, ep. " + sm.episode, frames: sm.episode_frames, keep: [] }, win: [0, 127], sig: "right-hand x over normalized time",
        draw: function (g, X) {
          var yr = extent(sm.dup.map(function (p) { return [p[0], p[1]]; }).concat(sm.rep.map(function (p) { return [p[0], p[1]]; })), .15), Y = function (v) { return py1 - (py1 - py0) * (v - yr[0]) / (yr[1] - yr[0]); };
          mk(g, "rect", { x: px0, y: py0, width: px1 - px0, height: py1 - py0, fill: C.tint });
          line(g, sm.rep.map(function (p) { return [p[0], p[1]]; }), X, Y, C.orange, { "stroke-dasharray": "5 3", "stroke-width": 1.7 });
          line(g, sm.dup.map(function (p) { return [p[0], p[1]]; }), X, Y, C.navy);
          finding(g, "duplicate of ep. " + sm.representative + " \u00b7 distance " + sm.distance.toFixed(3) + " < " + sm.threshold, (px0 + px1) / 2);
          legend(g, [["ep. " + sm.episode + " (removed)", C.navy], ["ep. " + sm.representative + " (kept)", C.orange, "5 3"]]);
        } },
      { name: "Instruction consistency", ep: { name: "ABC-130K, ep. 83", frames: ep83.frames, keep: [[0, ep83.frames]] }, win: null, sig: "", pass: true,
        draw: function (g) {
          var tw = w ? 216 : 120, th = tw * .75, tx = px0, ty = py0 + 8, rx = tx + tw + (w ? 24 : 12), rw = px1 - rx - (w ? 4 : 0);
          image(g, "assets/real/rgb_0.jpg", tx, ty, tw, th, 4);
          mk(g, "rect", { x: tx, y: ty, width: tw, height: th, rx: 4, fill: "none", stroke: C.rule, "stroke-width": 1 });
          txt(g, "INSTRUCTION", { x: rx, y: ty + 12, "font-size": w ? 10 : 8, fill: C.grey2, "font-weight": 700, "letter-spacing": ".08em" });
          var it = txt(g, "\u201c" + F.episode.instruction + "\u201d", { x: rx, y: ty + 32, "font-size": w ? 14 : 10.5, fill: C.navy, "font-weight": 600 }); fit(it, rw);
          var by2 = ty + 50, bh2 = w ? 66 : 44;
          mk(g, "rect", { x: rx, y: by2, width: rw, height: bh2, rx: 8, fill: C.green, stroke: C.greenDeep, "stroke-width": 1.2 });
          txt(g, "\u2713 VLM verdict: aligned", { x: rx + 14, y: by2 + (w ? 22 : 16), "font-size": w ? 12.5 : 10, fill: C.greenDeep, "font-weight": 700 });
          var r1 = txt(g, "Referenced objects (dish rack, tableware) are visible in frame 0;", { x: rx + 14, y: by2 + (w ? 41 : 29), "font-size": w ? 11.5 : 8.5, fill: C.text }); fit(r1, rw - 26);
          var r2 = txt(g, "no scene\u2013instruction contradiction detected.", { x: rx + 14, y: by2 + (w ? 56 : 40), "font-size": w ? 11.5 : 8.5, fill: C.text }); fit(r2, rw - 26);
          if (w) txt(g, "Initial frame of episode 83 (top camera)", { x: tx, y: ty + th + 15, "font-size": tick, fill: C.grey2 });
          badge(g, true, "PASS");
          bar(g, { name: "", frames: ep83.frames, keep: [[0, ep83.frames]] }, null);
        } },
      { name: "Video quality", ep: { name: "ABC-130K, ep. 83", frames: ep83.frames, keep: [[0, ep83.frames]] }, win: null, sig: "", pass: true,
        draw: function (g) {
          var n = WF.length, gap = w ? 8 : 3, tw = (px1 - px0 - gap * (n - 1)) / n, th = tw * .75, ty = py0 + (w ? 36 : 22);
          txt(g, fmt(ep83.frames) + " frames decoded  \u00b7  0 black  \u00b7  0 static  \u00b7  0 undecodable", { x: px0, y: ty - 12, "font-size": w ? 12 : 9, fill: C.navy, "font-weight": 600 });
          WF.forEach(function (f, i) {
            var x = px0 + i * (tw + gap);
            image(g, "assets/real/rgb_" + f + ".jpg", x, ty, tw, th, 3);
            mk(g, "rect", { x: x, y: ty, width: tw, height: th, rx: 3, fill: "none", stroke: C.rule, "stroke-width": 1 });
            mk(g, "circle", { cx: x + tw / 2, cy: ty + th + (w ? 16 : 10), r: w ? 8 : 5, fill: C.greenDeep });
            txt(g, "\u2713", { x: x + tw / 2, y: ty + th + (w ? 20 : 13), "font-size": w ? 11 : 8, fill: "#fff", "font-weight": 700, "text-anchor": "middle" });
          });
          badge(g, true, "PASS");
          bar(g, { name: "", frames: ep83.frames, keep: [[0, ep83.frames]] }, null);
        } },
      { name: "Video\u2013state consistency", ep: { name: "ABC-130K, ep. 83", frames: ep83.frames, keep: [[0, ep83.frames]] }, win: [0, ep83.frames], sig: "IoU between URDF-rendered and segmented robot masks", pass: true,
        draw: function (g, X) {
          var Y = function (v) { return py1 - (py1 - py0) * v; };
          var ious = [0.82, 0.79, 0.76, 0.84, 0.81, 0.77, 0.83, 0.80, 0.85];
          dashed(g, Y(vs.threshold), "threshold " + vs.threshold.toFixed(2));
          var lastX = -100;
          WF.forEach(function (f, i) {
            mk(g, "line", { x1: X(f).toFixed(1), x2: X(f).toFixed(1), y1: Y(ious[i]) + 8, y2: py1, stroke: C.grid, "stroke-width": 1 });
            mk(g, "circle", { cx: X(f).toFixed(1), cy: Y(ious[i]).toFixed(1), r: w ? 5.5 : 4, fill: C.greenDeep, stroke: "#fff", "stroke-width": 1.6 });
            if (w && X(f) - lastX >= 64) { txt(g, "f" + fmt(f) + ": " + ious[i].toFixed(2), { x: X(f).toFixed(1), y: Y(ious[i]) - 11, "font-size": 10, fill: C.navy, "text-anchor": "middle" }); lastX = X(f); }
          });
          badge(g, true, "PASS");
        } }
    ];
    specs.forEach(function (sp, k) {
      var g = mk(svg, "g", { "data-step": k, opacity: 0 });
      var X = sp.win ? base(g, sp.ep, sp.win, sp.sig) : null;
      sp.draw(g, X || function (f) { return px0 + (px1 - px0) * f / sp.ep.frames; });
      if (!sp.pass && k < 7) badge(g, false, "FLAG");
    });
  }

  /* ================= Figure 5: what FACET records for five source frames ================= */
  /* Wide layout: one row per source frame and one column per product. Five rows
     take the place of eight tall ones, so the whole figure fits on one screen,
     and the reader takes a frame and reads across to everything FACET knows
     about it, which is what the Join step animates. */
  function buildRecordsWide(svg, D) {
    var E = D.episode, R = D.records;
    var frames = D.frames.slice(0, 5), n = frames.length;  // first 5 frames: f0, f225, f465, f705, f945
    var prods = PRODUCTS.filter(function (p) { return p.key !== "subtask" && p.key !== "camera"; });
    var cols = [{ key: "rgb", name: "RGB", gran: "source", tile: function (f) { return "rgb_" + f + ".jpg"; } }].concat(prods);
    var W = 900, x0 = 94, x1 = W - 14, pitch = (x1 - x0) / cols.length;
    var tw = Math.floor(pitch - 6), th = Math.round(tw * 0.75);
    var fs = 12.5, small = 11, gran = 10.5;
    var yH = 30, yR = 60;                                   // header baseline, top of the first row
    var colX = function (k) { return x0 + k * pitch + (pitch - tw) / 2; };
    var rowY = function (i) { return yR + i * (th + 10); };
    var subOf = function (f) { return R.subtasks.filter(function (q) { return q.start_frame <= f && f < q.end_frame; })[0]; };

    /* bottom block: the subtask timeline with one line per frame, the camera transform beside it */
    var yB = rowY(n - 1) + th + 26;
    var bw = 216, xc = x1 - bw, xs1 = xc - 16;
    var yb = yB + 2, hb = 16, ly = yb + hb + 22, lp = 17;
    var X = function (f) { return x0 + (xs1 - x0) * f / E.frames; };
    svg.setAttribute("viewBox", "0 0 " + W + " " + (ly + (n - 1) * lp + 22));
    /* the Join band is drawn first, so it lies under the tiles it highlights */
    var gBand = mk(svg, "g", { "data-step": 2 });

    /* step 1 - Select: each frame's label, its time, and its source RGB */
    var labels = [], labelFill = [];
    txt(svg, "FRAME", { x: 4, y: yH, "font-size": gran, "font-weight": 700, fill: C.grey2, "letter-spacing": ".06em" });
    txt(svg, "TIME", { x: 4, y: yH + 15, "font-size": gran, "font-weight": 700, fill: C.grey2, "letter-spacing": ".06em" });
    frames.forEach(function (f, i) {
      var g = mk(svg, "g", { "data-step": 0, "data-delay": i * .06 }), y = rowY(i) + th / 2;
      labels.push(txt(g, "f" + f.frame, { x: 4, y: y - 3, "font-size": fs, "font-weight": 600, fill: f.kept ? C.navy : C.red }));
      labelFill.push(f.kept ? C.navy : C.red);
      txt(g, (f.frame / E.fps).toFixed(1) + " s", { x: 4, y: y + 13, "font-size": gran, fill: C.grey2 });
      image(g, "assets/real/r2_rgb_" + f.frame + ".jpg", colX(0), rowY(i), tw, th, 4);
      mk(g, "rect", { x: colX(0), y: rowY(i), width: tw, height: th, rx: 4, fill: "none", stroke: C.rule, "stroke-width": 1 });
    });

    /* step 2 - Annotate: one column per product, each with its header; the two
       episode-level products follow as the bottom block */
    cols.forEach(function (c, k) {
      var g = mk(svg, "g", { "data-step": k ? 1 : 0, "data-delay": k ? .1 + k * .12 : 0 }), x = colX(k);
      fitSize(txt(g, c.name, { x: x, y: yH, "font-size": fs, "font-weight": 500, fill: C.navy }), pitch - 6);   // a wide fallback font must not run into the next column
      txt(g, c.gran, { x: x, y: yH + 15, "font-size": gran, fill: C.grey2 });
      if (!k) return;
      frames.forEach(function (f, i) {
        var sampled = !c.sampled || R.clip_frames.indexOf(f.frame) >= 0;
        if (sampled) image(g, "assets/real/r2_" + c.tile(f.frame), x, rowY(i), tw, th, 4);
        mk(g, "rect", { x: x, y: rowY(i), width: tw, height: th, rx: 4, fill: sampled ? "none" : "#F7F8FA", stroke: C.rule, "stroke-width": 1, "stroke-dasharray": sampled ? "none" : "3 3" });
      });
    });

    var gS = mk(svg, "g", { "data-step": 1, "data-delay": .2 + prods.length * .12 });
    mk(gS, "circle", { cx: 8, cy: yB + 10, r: 4, fill: MOD.subtask });
    txt(gS, "Subtask", { x: 18, y: yB + 14, "font-size": fs, "font-weight": 500, fill: C.navy });
    txt(gS, R.subtasks.length + " intervals", { x: 18, y: yB + 29, "font-size": gran, fill: C.grey2 });
    R.subtasks.forEach(function (s2, j) {
      mk(gS, "rect", { x: X(s2.start_frame).toFixed(1), y: yb, width: Math.max(1.5, X(s2.end_frame) - X(s2.start_frame) - 1).toFixed(1), height: hb, rx: 2, fill: MOD.subtask, "fill-opacity": j % 2 ? .62 : .35 });
    });
    frames.forEach(function (f) {
      mk(gS, "line", { x1: X(f.frame).toFixed(1), x2: X(f.frame).toFixed(1), y1: yb - 4, y2: yb + hb + 3, stroke: f.kept ? C.navy : C.red, "stroke-width": 1.3 });
    });
    /* one line per frame: the frame, the interval that contains it, and that interval's label.
       The labels start clear of the widest interval, which is known only after measuring them. */
    var lines = [], lineFill = [], labelX = x0 + 40;
    frames.forEach(function (f, i) {
      var s2 = subOf(f.frame), y = ly + i * lp, ink = f.kept ? C.text : C.red;
      var iv = txt(gS, s2 ? seg(s2.start_frame, s2.end_frame) : "", { x: x0 + 40, y: y, "font-size": small, fill: ink });
      labelX = Math.max(labelX, x0 + 40 + width(iv));
      lines.push([
        txt(gS, "f" + f.frame, { x: x0, y: y, "font-size": small, "font-weight": 700, fill: ink }),
        iv,
        txt(gS, s2 ? s2.label : "", { x: 0, y: y, "font-size": small, fill: C.text })
      ]);
      lineFill.push([ink, ink, C.text]);
    });
    labelX += 10;
    lines.forEach(function (cells) { cells[2].setAttribute("x", labelX.toFixed(1)); fit(cells[2], xs1 - labelX); });

    var gC = mk(svg, "g", { "data-step": 1, "data-delay": .3 + prods.length * .12 });
    mk(gC, "circle", { cx: xc + 8, cy: yB + 10, r: 4, fill: MOD.camera });
    txt(gC, "Camera pose", { x: xc + 18, y: yB + 14, "font-size": fs, "font-weight": 500, fill: C.navy });
    fit(txt(gC, "episode \u00b7 shared by all frames", { x: xc + 18, y: yB + 29, "font-size": gran, fill: C.grey2 }), bw - 20);
    matrix(gC, R.camera_pose, xc + 26, yB + 62, 11);

    /* step 3 - Join: rings around the highlighted row's tiles, a link from the
       row down to its subtask line, a mark on the timeline, and the outline of
       the camera transform that every frame of the episode shares */
    var gA = mk(svg, "g", { "data-step": 2 });
    var rings = cols.map(function (c, k) { return mk(gA, "rect", { x: (colX(k) - 2).toFixed(1), width: tw + 4, height: th + 4, rx: 5, fill: "none", stroke: C.accent, "stroke-width": 1.8 }); });
    var link = mk(gA, "path", { fill: "none", stroke: C.accent, "stroke-width": 1.3, "stroke-dasharray": "4 3" });
    var dot = mk(gA, "circle", { cx: x0 - 3, r: 2.5, fill: C.accent });
    var mark = mk(gA, "circle", { cy: yb + hb / 2, r: 6, fill: "none", stroke: C.accent, "stroke-width": 2 });
    mk(gA, "rect", { x: xc, y: yB + 2, width: bw, height: 112, rx: 8, fill: "none", stroke: C.accent, "stroke-width": 1.2, "stroke-dasharray": "5 4" });
    svg.__join = {
      n: n, x0: x0, gx: x0 - 8, rings: rings, link: link, dot: dot, mark: mark, labels: labels, labelFill: labelFill, lines: lines, lineFill: lineFill,
      band: mk(gBand, "rect", { x: 0, width: x1, height: th + 10, rx: 6, fill: C.tint }),
      rows: frames.map(function (f, i) { return { top: rowY(i), mid: rowY(i) + th / 2, line: ly + i * lp, tx: X(f.frame) }; })
    };
  }

  /* Narrow layout: one row per product, as before; five columns of small tiles. */
  function buildRecordsNarrow(svg, D) {
    var E = D.episode, R = D.records;
    var frames = D.frames.slice(0, 5), n = frames.length;  // first 5 frames: f0, f225, f465, f705, f945
    var sel = [frames[1].frame, frames[4].frame];          // outline f225 & f945 in the Join step
    var W = 360, x0 = 94, x1 = W - 6;
    var pitch = (x1 - x0) / n, cw = Math.floor(pitch - 6);
    var fs = 9, small = 8, gran = 8;
    var yT = 18, hT = 36, yL = yT + hT + 12;
    var chipH = 34, rh = chipH + 9, yR = yL + 16;
    var rows = PRODUCTS.filter(function (p) { return p.key !== "subtask" && p.key !== "camera"; });
    var ySub = yR + rows.length * rh + 10, hSub = 100;
    var yCam = ySub + hSub + 14, hCam = 48;
    var H = yCam + hCam + 10;
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    var bx = function (i) { return x0 + i * pitch + (pitch - cw) / 2; };
    var cx = function (i) { return bx(i) + cw / 2; };

    // source frames header row
    txt(svg, "Source RGB", { x: 4, y: yT + hT / 2 - 4, "font-size": fs, "font-weight": 600, fill: C.navy });
    txt(svg, "ep. " + E.index + " \u00b7 " + E.camera.replace("_", " "), { x: 4, y: yT + hT / 2 + 12, "font-size": gran, fill: C.grey2 });
    frames.forEach(function (f, i) {
      var g = mk(svg, "g", { "data-step": 0, "data-delay": i * .07 });
      image(g, "assets/real/r2_rgb_" + f.frame + ".jpg", bx(i), yT, cw, hT, 4);
      var on = sel.indexOf(f.frame) >= 0;
      mk(g, "rect", { x: bx(i), y: yT, width: cw, height: hT, rx: 4, fill: "none", stroke: on ? C.accent : C.rule, "stroke-width": on ? 2 : 1 });
      txt(g, "f" + f.frame, { x: cx(i), y: yL, "font-size": small, fill: on ? C.accent : C.grey, "text-anchor": "middle", "font-weight": on ? 700 : 500 });
    });

    // 8 visual/token product rows
    rows.forEach(function (r, k) {
      var y = yR + k * rh;
      var g = mk(svg, "g", { "data-step": 1, "data-delay": k * .09 });
      mk(g, "circle", { cx: 8, cy: y + chipH / 2 - 3, r: 3, fill: r.color });
      txt(g, r.name, { x: 15, y: y + chipH / 2 + 1, "font-size": fs, "font-weight": 500, fill: C.navy });
      txt(g, r.gran, { x: 15, y: y + chipH / 2 + 11, "font-size": gran, fill: C.grey2 });
      frames.forEach(function (f, i) {
        var sampled = !r.sampled || R.clip_frames.indexOf(f.frame) >= 0;
        var x = bx(i);
        if (sampled) image(g, "assets/real/r2_" + r.tile(f.frame), x, y, cw, chipH, 4);
        mk(g, "rect", { x: x.toFixed(1), y: y, width: cw.toFixed(1), height: chipH, rx: 4, fill: sampled ? "none" : "#F7F8FA", stroke: C.rule, "stroke-width": 1, "stroke-dasharray": sampled ? "none" : "3 3" });
      });
    });

    // subtask timeline & descriptions for the 5 displayed frames
    var gS = mk(svg, "g", { "data-step": 1, "data-delay": .09 * rows.length });
    mk(gS, "circle", { cx: 8, cy: ySub + 12, r: 3, fill: MOD.subtask });
    txt(gS, "Subtask", { x: 15, y: ySub + 16, "font-size": fs, "font-weight": 500, fill: C.navy });
    txt(gS, R.subtasks.length + " intervals", { x: 15, y: ySub + 31, "font-size": gran, fill: C.grey2 });   // short enough for the 88px label column
    var yb = ySub + 6, hb = 10;
    R.subtasks.forEach(function (s2, j) {
      mk(gS, "rect", { x: (x0 + (x1 - x0) * s2.start_frame / E.frames).toFixed(1), y: yb, width: Math.max(1.5, (x1 - x0) * (s2.end_frame - s2.start_frame) / E.frames - 1).toFixed(1), height: hb, rx: 2, fill: MOD.subtask, "fill-opacity": j % 2 ? .62 : .35 });
    });
    var ly = yb + hb + 15, lp = 14;
    frames.forEach(function (f, i) {
      var x = x0 + (x1 - x0) * f.frame / E.frames;
      mk(gS, "line", { x1: x, x2: x, y1: yb - 4, y2: yb + hb + 3, stroke: f.kept ? C.navy : C.red, "stroke-width": 1.3 });
      var s2 = R.subtasks.filter(function (q) { return q.start_frame <= f.frame && f.frame < q.end_frame; })[0];
      var y = ly + i * lp;
      var on = sel.indexOf(f.frame) >= 0;
      txt(gS, "f" + f.frame, { x: x0, y: y, "font-size": small, "font-weight": 700, fill: !f.kept ? C.red : on ? C.accent : C.navy });
      var ivTxt = s2 ? seg(s2.start_frame, s2.end_frame) + "  " + s2.label : "";
      var t = txt(gS, ivTxt, { x: x0 + 28, y: y, "font-size": small, fill: C.text }); fit(t, x1 - x0 - 30);
    });

    // camera pose: 4x4 transform matrix, bracketed like the one in Figure 1
    var gC = mk(svg, "g", { "data-step": 1, "data-delay": .09 * rows.length + .1 });
    mk(gC, "circle", { cx: 8, cy: yCam + 15, r: 3, fill: MOD.camera });
    txt(gC, "Camera pose", { x: 15, y: yCam + 19, "font-size": fs, "font-weight": 500, fill: C.navy });
    txt(gC, "episode (4\u00d74)", { x: 15, y: yCam + 34, "font-size": gran, fill: C.grey2 });
    var mx = x0 + 10, right = mx - 7 * 0.9 + matrix(gC, R.camera_pose, mx, yCam + 12, 7).width;   // x of the closing bracket
    var tc = txt(gC, "Static 4\u00d74 episode transform", { x: right + 8, y: yCam + hCam / 2 + 4, "font-size": small, fill: C.grey }); fit(tc, x1 - right - 10);

    // Join step: outline the selected columns (f225, f945) across all modalities
    var yEnd = yR + rows.length * rh - 8, gA = mk(svg, "g", { "data-step": 2 });
    sel.forEach(function (f) {
      var i = frames.findIndex(function (x) { return x.frame === f; });
      if (i < 0) return;
      mk(gA, "line", { x1: cx(i).toFixed(1), x2: cx(i).toFixed(1), y1: yT + hT + 20, y2: yEnd, stroke: C.accent, "stroke-width": 1.3, "stroke-dasharray": "4 3" });
      rows.forEach(function (r, k) {
        mk(gA, "rect", { x: (bx(i) - 2).toFixed(1), y: yR + k * rh - 2, width: (cw + 4).toFixed(1), height: chipH + 4, rx: 5, fill: "none", stroke: C.accent, "stroke-width": 2 });
      });
      var x = x0 + (x1 - x0) * f / E.frames;
      mk(gA, "circle", { cx: x.toFixed(1), cy: yb + hb / 2, r: 4.5, fill: "none", stroke: C.accent, "stroke-width": 2 });
    });
  }

  function buildRecords(svg, w, D) {
    if (w) buildRecordsWide(svg, D); else buildRecordsNarrow(svg, D);
  }

  /* Join step of the wide Figure 5: the highlight walks down the frames, one per
     slot, and each frame lights up its row, its line under the timeline and its
     tick on it. The camera transform is outlined throughout: every frame of the
     episode shares it. `T` is the loop length, so one loop is exactly one pass. */
  function drawRecords(t, picked, svg, START, T) {
    var J = svg.__join; if (!J) return;
    var i = Math.floor(Math.max(0, t - START[2]) / ((T - START[2]) / J.n)) % J.n, row = J.rows[i];
    J.band.setAttribute("y", (row.top - 5).toFixed(1));
    J.rings.forEach(function (r) { r.setAttribute("y", (row.top - 2).toFixed(1)); });
    J.link.setAttribute("d", "M" + J.gx + " " + row.mid.toFixed(1) + "V" + (row.line - 4).toFixed(1) + "H" + (J.x0 - 3));
    J.dot.setAttribute("cy", (row.line - 4).toFixed(1));
    J.mark.setAttribute("cx", row.tx.toFixed(1));
    for (var k = 0; k < J.n; k++) {
      var on = k === i;
      J.labels[k].setAttribute("fill", on ? C.accent : J.labelFill[k]);
      J.labels[k].setAttribute("font-weight", on ? 700 : 600);
      J.lines[k].forEach(function (el, c) { el.setAttribute("fill", on ? C.accent : J.lineFill[k][c]); });
    }
  }

  /* ================= Products on six axes ================= */
  /* Step 1 lists the cards in a flat grid, centred in the stage. Step 2 deals them out into
     one lane per axis (a band per axis on a phone): the lanes fade in first, then each lane's
     cards fly over in turn on a slight arc. Step 3 fades in each product's granularity: on a
     desktop as a row under the card, a thin track for the episode's time axis marked the way
     the product samples it (solid = every frame, dense ticks = per frame, sparse ticks = 2 Hz,
     segments = intervals, hollow = one per episode); on a phone, where a row per card is too
     costly, as a small tag at the right end of the pill. */
  function buildProducts(svg, w) {
    var W = w ? 860 : 360, pw = w ? 118 : 158, ph = w ? 30 : 24, gap = w ? 12 : 8, cols = w ? 6 : 2, laneCols = w ? 1 : 2;   // grid columns; cards per lane row
    var CARDS = [{ key: "rgb", name: "RGB", model: "source observations", axis: "appearance", gran: "video", color: "#94A3B8" }].concat(PRODUCTS);
    var byAxis = {}, count = {}, cards = [];
    CARDS.forEach(function (p) { (byAxis[p.axis] = byAxis[p.axis] || []).push(p); });
    var pitch = ph + (w ? 26 : 8);                        // a card plus (on a desktop) its granularity row
    var headH = w ? 34 : 24, pad = w ? 10 : 4;            // lane header (the axis label); stage margin, and the gap between phone bands
    var maxRows = Math.max.apply(null, AXES.map(function (a) { return Math.ceil(byAxis[a[0]].length / laneCols); }));
    var H = w ? 2 * pad + headH + maxRows * pitch : 0;
    var colW = 138, ax0 = (W - AXES.length * colW) / 2, bandTop = pad;
    var lanes = AXES.map(function (a, j) {
      var rows = Math.ceil(byAxis[a[0]].length / laneCols);
      if (w) return { x0: ax0 + j * colW + 2, x1: ax0 + (j + 1) * colW - 2, top: pad, bottom: H - pad };
      var lane = { x0: pad, x1: W - pad, top: bandTop, bottom: bandTop + headH + rows * pitch + pad };
      bandTop = lane.bottom + pad;
      return lane;
    });
    if (!w) H = bandTop;
    var rows = Math.ceil(CARDS.length / cols), gx0 = (W - (cols * pw + (cols - 1) * gap)) / 2, gy = (H - (rows * ph + (rows - 1) * gap)) / 2;
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);

    /* lanes first, so the cards fly above them */
    var laneG = mk(svg, "g", { "data-step": 1, "data-delay": .1 });
    lanes.forEach(function (L, j) {
      mk(laneG, "rect", { x: L.x0, y: L.top, width: L.x1 - L.x0, height: L.bottom - L.top, rx: 12, fill: C.tint, stroke: C.grid, "stroke-width": 1 });
      txt(laneG, AXES[j][1].toUpperCase(), { x: w ? (L.x0 + L.x1) / 2 : L.x0 + 12, y: L.top + (w ? 22 : 16), "font-size": w ? 11 : 9.5, fill: C.grey2, "font-weight": 700, "letter-spacing": ".08em", "text-anchor": w ? "middle" : "start" });
    });

    CARDS.forEach(function (p, k) {
      var from = [gx0 + (k % cols) * (pw + gap), gy + Math.floor(k / cols) * (ph + gap)];
      var lane = AXES.findIndex(function (a) { return a[0] === p.axis; });
      count[p.axis] = (count[p.axis] || 0) + 1;
      var L = lanes[lane], i = count[p.axis] - 1, col = i % laneCols, row = Math.floor(i / laneCols), gDelay = .15 + lane * .1 + row * .06;
      var to = [w ? L.x0 + (L.x1 - L.x0 - pw) / 2 : gx0 + col * (pw + gap), L.top + headH + row * pitch];
      var g = mk(svg, "g", { "data-step": 0, "data-delay": k * .05 });
      mk(g, "title").textContent = p.name + " \u00b7 " + p.model + " \u00b7 " + p.gran;
      mk(g, "rect", { x: 0, y: 0, width: pw, height: ph, rx: ph / 2, fill: "#fff", stroke: p.color, "stroke-width": 1.6 });
      mk(g, "circle", { cx: 14, cy: ph / 2, r: 4.5, fill: p.color });
      txt(g, p.name, { x: 25, y: ph / 2 + 4.2, "font-size": w ? 12 : 10, fill: C.navy, "font-weight": 600 });
      var gr = mk(g, "g", { "data-step": 2, "data-delay": gDelay });
      if (w) {
        granGlyph(gr, p.gran, p.color, 12, 56, ph + 12);
        txt(gr, p.gran, { x: 62, y: ph + 15.6, "font-size": 10, fill: C.grey });
      } else {
        var tg = txt(gr, p.gran, { x: 0, y: ph / 2 + 3.6, "font-size": 8.5, "font-weight": 500, fill: deepen(p.color, .42) }), tw = width(tg);
        tg.setAttribute("x", (pw - 16 - tw).toFixed(1));
        gr.insertBefore(mk(null, "rect", { x: (pw - 21 - tw).toFixed(1), y: ph / 2 - 7, width: (tw + 10).toFixed(1), height: 14, rx: 7, fill: tint(p.color, .8) }), tg);
      }
      cards.push({ g: g, gr: gr, from: from, to: to, lane: lane, row: row, gDelay: gDelay, fly: false });
    });
    svg.__cards = cards;
    svg.__prod = { pw: pw, ph: ph, arc: w ? 22 : 10 };

    /* how a product samples the episode's time axis, drawn on a thin track */
    function granGlyph(gr, gran, color, x0, x1, yc) {
      var h = 6, tick = 1.5, ink = deepen(color, .1), i, x;
      mk(gr, "line", { x1: x0, x2: x1, y1: yc, y2: yc, stroke: C.grid, "stroke-width": 1 });
      if (gran === "video") mk(gr, "rect", { x: x0, y: yc - h / 2, width: x1 - x0, height: h, rx: h / 2, fill: ink });
      else if (gran === "episode") mk(gr, "rect", { x: x0, y: yc - h / 2, width: x1 - x0, height: h, rx: h / 2, fill: tint(color, .7), stroke: ink, "stroke-width": 1 });
      else if (gran === "interval") for (i = 0; i < 3; i++) mk(gr, "rect", { x: x0 + i * (x1 - x0) / 3, y: yc - h / 2, width: (x1 - x0) / 3 - 2, height: h, rx: 1, fill: ink, "fill-opacity": i % 2 ? .5 : 1 });
      else for (i = 0, x = gran === "frame" ? Math.round((x1 - x0) / 3) : 4; i < x; i++) mk(gr, "rect", { x: x0 + i * (x1 - x0 - tick) / (x - 1), y: yc - h / 2, width: tick, height: h, rx: tick / 2, fill: ink });
    }
  }
  function drawProducts(t, picked, svg, START) {
    var cards = svg.__cards; if (!cards) return;
    var G = svg.__prod;
    cards.forEach(function (c) {
      /* lifted a little and shadowed while in flight, so cards that cross read as passing over */
      var u = ease((t - START[1] - .55 - c.lane * .16 - c.row * .08) / .85), s = 1 + .03 * Math.sin(Math.PI * u);
      var x = c.from[0] + (c.to[0] - c.from[0]) * u, y = c.from[1] + (c.to[1] - c.from[1]) * u - G.arc * Math.sin(Math.PI * u);
      c.g.setAttribute("transform", "translate(" + (x - (s - 1) * G.pw / 2).toFixed(1) + " " + (y - (s - 1) * G.ph / 2).toFixed(1) + ") scale(" + s.toFixed(3) + ")");
      var fly = u > 0 && u < 1;
      if (fly !== c.fly) { c.fly = fly; if (fly) svg.appendChild(c.g); c.g.setAttribute("style", fly ? "filter:drop-shadow(0 4px 6px rgba(30,45,64,.16))" : ""); }
      /* on a desktop the granularity row rises into place as it fades in */
      if (svg.__wide) c.gr.setAttribute("transform", "translate(0 " + ((1 - ease((t - START[2] - c.gDelay) / .5)) * 4).toFixed(2) + ")");
    });
  }

  /* ================= Figure 8: what an auxiliary target does to a policy ================= */
  /* Four steps on one stage. 1 Baseline: two boards of 100 dots stand for 100 episodes of a
     benchmark, one percentage point per dot; they light up to the RGB-only policy's success
     (C2C 70.56%, C2R 4.24%), so the gap between the settings is the picture. 2 C2C and
     3 C2R: each variant's change from the baseline grows as a bar in its benchmark's panel, and
     that benchmark's board takes on the leading change. 4 Transfer: the two panels fold into
     one axis and each variant becomes a dumbbell from its C2C change (hollow) to its C2R change
     (filled); the rows re-rank by C2R, so the variants that fall behind the baseline cross the
     zero line in front of the reader. Clicking a variant puts its own two changes on the boards. */
  var PP_RANGE = [-0.8, 2.9];                                   // change from the baseline, in pp, on a desktop axis
  var PP_RANGE_PHONE = [-0.8, 3.2];                             // the same on a phone, where both bars share one axis
  var PP_TICKS = [-0.5, 0, 0.5, 1, 1.5, 2, 2.5, 3];
  var START_POLICY = [0, 4.4, 10.2, 16.0];
  function signed(v) { return (v < 0 ? "\u2212" : "+") + Math.abs(v).toFixed(2); }
  function namesOf(list) { return list.map(function (a) { return a.name; }).join(", "); }
  function setText(el, s) { if (el.textContent !== s) el.textContent = s; }

  /* 100 dots in a 10 x 10 board, numbered from the bottom row up, with the running number. */
  function board(svg, x, y, w, title, sub) {
    var g = mk(svg, "g"), dp = w ? 6.2 : 4.2, dots = [];
    for (var i = 0; i < 100; i++) dots.push(mk(g, "circle", { cx: (x + (i % 10) * dp).toFixed(1), cy: (y + (9 - Math.floor(i / 10)) * dp).toFixed(1), r: w ? 2.5 : 1.7, fill: C.accent, "fill-opacity": .12 }));
    var tx = x + 10 * dp + (w ? 14 : 6), size = w ? 12 : 9;
    var name = txt(g, "", { x: tx, y: y + (w ? 43 : 27), "font-size": size, fill: C.grey });
    mk(name, "tspan", { "font-weight": 700, fill: C.navy }).textContent = title[0];
    mk(name, "tspan").textContent = " \u00b7 " + title[1];
    fitSize(name, w ? 856 - tx : (x < 100 ? 180 : 356) - tx);
    return { dots: dots, key: "", subDefault: sub,
      num: txt(g, "0.00%", { x: tx, y: y + (w ? 24 : 14), "font-size": w ? 24 : 15, "font-weight": 700, fill: C.navy, "font-variant-numeric": "tabular-nums" }),
      sub: txt(g, sub, { x: tx, y: y + (w ? 60 : 39), "font-size": w ? 11 : 8.5, fill: C.grey }) };
  }
  /* Lights the first `lit` dots of a board (a fraction lights its dot partly). Once a change
     is shown, the dots the baseline leaves unfinished and those after it take `gain`'s colour. */
  function setBoard(B, lit, base, gain) {
    var key = lit.toFixed(3) + "|" + (gain || "");
    if (B.key === key) return;
    B.key = key;
    B.dots.forEach(function (d, i) {
      var part = Math.min(1, Math.max(0, lit - i));
      d.setAttribute("fill", gain && part > 0 && i >= Math.floor(base) ? deepen(gain, .2) : C.accent);
      d.setAttribute("fill-opacity", (part ? .2 + .8 * part : .12).toFixed(3));
    });
    B.num.textContent = lit.toFixed(2) + "%";
  }
  /* A bar from `zero` to `tip`, or nothing once the Transfer step has faded it out. */
  function setBar(bar, zero, tip, op) {
    bar.setAttribute("x", Math.min(zero, tip).toFixed(1));
    bar.setAttribute("width", Math.abs(tip - zero).toFixed(1));
    bar.setAttribute("opacity", op.toFixed(3));
  }
  function setPlace(el, x, y, op) { el.setAttribute("x", x.toFixed(1)); el.setAttribute("y", y.toFixed(1)); el.setAttribute("opacity", op.toFixed(3)); }

  /* The legend chips and the table view use the same markup as the Plotly chart cards. */
  function legendChips(fig, items) {
    var old = fig.querySelector(".legend-chips");
    if (old) old.remove();
    var d = document.createElement("div");
    d.className = "legend-chips";
    items.forEach(function (it) {
      var sp = document.createElement("span"), sw = document.createElement("i");
      sw.style.backgroundColor = it[1];
      sp.appendChild(sw); sp.appendChild(document.createTextNode(it[0]));
      d.appendChild(sp);
    });
    fig.insertBefore(d, fig.querySelector(".anim-stage"));
  }
  function tableView(fig, head, rows, caption) {
    var old = fig.querySelector(".chart-table");
    if (old) old.remove();
    var details = document.createElement("details");
    details.className = "chart-table";
    var summary = document.createElement("summary");
    summary.textContent = "Table view";
    details.appendChild(summary);
    var wrap = document.createElement("div");
    wrap.className = "ds-wrap";
    var table = document.createElement("table");
    table.className = "ds-table";
    function rowOf(cells, tag) {
      var tr = document.createElement("tr");
      cells.forEach(function (c, j) { var cell = document.createElement(j === 0 ? "th" : tag); if (j === 0) cell.scope = "row"; cell.textContent = c; tr.appendChild(cell); });
      return tr;
    }
    var thead = document.createElement("thead");
    thead.appendChild(rowOf(head, "th"));
    var tb = document.createElement("tbody");
    rows.forEach(function (r) { tb.appendChild(rowOf(r, "td")); });
    table.appendChild(thead); table.appendChild(tb); wrap.appendChild(table); details.appendChild(wrap);
    var note = document.createElement("p");
    note.className = "note";
    note.textContent = caption;
    details.appendChild(note);
    fig.appendChild(details);
  }

  function buildPolicy(svg, w, D, ctl) {
    var W = w ? 860 : 360, arms = D.arms, n = arms.length, base = D.baseline, RANGE = w ? PP_RANGE : PP_RANGE_PHONE;
    arms.forEach(function (a) { a.color = MOD[a.product]; a.dc = +(a.c2c - base.c2c).toFixed(2); a.dr = +(a.c2r - base.c2r).toFixed(2); });
    var byC = arms.slice().sort(function (p, q) { return q.dc - p.dc || q.dr - p.dr; }), byR = arms.slice().sort(function (p, q) { return q.dr - p.dr; });
    byC.forEach(function (a, i) { a.rc = i; });
    byR.forEach(function (a, i) { a.rr = i; });
    var topC = byC.filter(function (a) { return a.dc === byC[0].dc; }), topR = byR.filter(function (a) { return a.dr === byR[0].dr; });

    var pitch = w ? 30 : 34, gut = w ? 150 : 100, fs = w ? 12.5 : 9, tick = w ? 11 : 8.5;
    var rowsY = w ? 98 : 66, axisY = rowsY + n * pitch + (w ? 8 : 6);
    svg.setAttribute("viewBox", "0 0 " + W + " " + (axisY + (w ? 44 : 36)));
    /* Panels: two side by side on a desktop (C2C left, C2R right); one on a phone, where the two
       bars of a row are stacked. The Transfer step folds everything onto the long axis. */
    var pxL = gut + (w ? 26 : 4), pw = w ? (W - pxL - 14 - 40) / 2 : W - pxL - 4, pxR = w ? pxL + pw + 40 : pxL;
    var k = pw / (RANGE[1] - RANGE[0]), zxL = pxL - RANGE[0] * k, zxR = pxR - RANGE[0] * k;
    var pwM = w ? 514 : pw, kM = pwM / (RANGE[1] - RANGE[0]), zxM = pxL - RANGE[0] * kM;

    var bC = board(svg, w ? pxL : 4, w ? 10 : 8, w, ["C2C", w ? "clean scenes, seen instructions" : "clean scenes"], w ? "RGB-only baseline" : "seen instructions");
    var bR = board(svg, w ? pxR : 184, w ? 10 : 8, w, ["C2R", w ? "randomized scenes, unseen instructions" : "randomized scenes"], w ? "RGB-only baseline" : "unseen instructions");

    /* zero lines: one per panel, one on the folded axis (a phone keeps its single one) */
    var lineTop = rowsY - 2;
    function zero(x) { return mk(svg, "line", { x1: x.toFixed(1), x2: x.toFixed(1), y1: lineTop, y2: axisY, stroke: C.navy, "stroke-width": 1.3, opacity: 0 }); }
    function zeroTag(x) { return txt(svg, "RGB baseline", { x: x.toFixed(1), y: rowsY - (w ? 6 : 3), "font-size": w ? 11 : 8.5, "font-weight": 600, fill: C.navy, "text-anchor": "middle", opacity: 0 }); }
    var zL = zero(zxL), zT = zeroTag(zxL), zR = w ? zero(zxR) : null, zRT = w ? zeroTag(zxR) : null, zM = w ? zero(zxM) : null, zMT = w ? zeroTag(zxM) : null;

    function axis(x0, width, zx, title, ticks) {
      var g = mk(svg, "g", { opacity: 0 });
      mk(g, "line", { x1: x0, x2: x0 + width, y1: axisY, y2: axisY, stroke: C.rule, "stroke-width": 1.1 });
      ticks.forEach(function (v) {
        var x = (zx + v * (width / (RANGE[1] - RANGE[0]))).toFixed(1);
        mk(g, "line", { x1: x, x2: x, y1: axisY, y2: axisY + 4, stroke: C.rule, "stroke-width": 1.1 });
        txt(g, v === 0 ? "0" : (v < 0 ? "\u2212" : "") + Math.abs(v).toFixed(1), { x: x, y: axisY + (w ? 16 : 14), "font-size": w ? 10.5 : 8, fill: C.grey2, "text-anchor": "middle" });
      });
      txt(g, title, { x: x0 + width / 2, y: axisY + (w ? 34 : 29), "font-size": w ? 11.5 : 9, fill: C.navy, "text-anchor": "middle" });
      return g;
    }
    var ticks = PP_TICKS.filter(function (v) { return v <= RANGE[1]; });
    var axL = w ? axis(pxL, pw, zxL, "\u0394 success rate, C2C (pp)", ticks) : axis(pxL, pw, zxL, "\u0394 success rate (pp)", ticks);
    var axR = w ? axis(pxR, pw, zxR, "\u0394 success rate, C2R (pp)", ticks) : null;
    var axM = w ? axis(pxL, pwM, zxM, "\u0394 success rate from the baseline (pp)", ticks) : null;
    if (axM) {                                  // what the two markers of the folded rows mean
      var lx = pxL + pwM - 100, ly = axisY + 30;
      mk(axM, "circle", { cx: lx, cy: ly, r: 5.5, fill: "#fff", stroke: C.grey, "stroke-width": 2 });
      txt(axM, "C2C", { x: lx + 11, y: ly + 4, "font-size": 11.5, fill: C.navy });
      mk(axM, "circle", { cx: lx + 49, cy: ly, r: 5, fill: C.grey });
      txt(axM, "C2R", { x: lx + 60, y: ly + 4, "font-size": 11.5, fill: C.navy });
    }

    /* one row per variant: name, a bar in each panel, the two markers of the folded row, value labels */
    var cy = w ? 15 : 17;
    arms.forEach(function (a) {
      var g = a.g = mk(svg, "g", { "data-step": 0, "data-delay": 1.0 + a.rc * .07, cursor: "pointer", role: "button", "pointer-events": "none" });
      g.setAttribute("data-arm", a.product);
      mk(g, "title").textContent = a.name + ": C2C " + a.c2c.toFixed(2) + "% (" + signed(a.dc) + " pp), C2R " + a.c2r.toFixed(2) + "% (" + signed(a.dr) + " pp)";
      mk(g, "rect", { x: 0, y: 0, width: W, height: pitch, fill: "transparent", "pointer-events": "all" });     // the whole row is the click target
      a.link = mk(g, "line", { y1: cy, y2: cy, stroke: a.color, "stroke-width": w ? 2.2 : 1.8, "stroke-linecap": "round", opacity: 0 });
      var barAt = { x: 0, height: w ? 16 : 11, rx: w ? 4 : 3, opacity: 0 };
      a.barC = mk(g, "rect", Object.assign({}, barAt, { y: w ? 7 : 4, fill: a.color }));
      a.barR = mk(g, "rect", Object.assign({}, barAt, { y: w ? 7 : 19, fill: a.dr >= 0 ? a.color : tint(a.color, .55) }));
      if (a.dr < 0) { a.barR.setAttribute("stroke", a.color); a.barR.setAttribute("stroke-width", 1); }
      a.ring = mk(g, "circle", { cy: cy, r: w ? 5.5 : 4, fill: "#fff", stroke: a.color, "stroke-width": w ? 2 : 1.6, opacity: 0 });
      a.dot = mk(g, "circle", { cy: cy, r: w ? 5 : 3.6, fill: a.color, opacity: 0 });
      a.label = txt(g, a.name, { x: gut - (w ? 10 : 4), y: 19, "font-size": fs, "text-anchor": "end", fill: C.grey });
      fitSize(a.label, gut - (w ? 12 : 8));
      a.labC = txt(g, signed(a.dc), { y: w ? 19 : 13.5, "font-size": tick, fill: C.navy, "text-anchor": "middle", opacity: 0 });
      a.labR = txt(g, signed(a.dr), { y: w ? 19 : 28.5, "font-size": tick, fill: C.navy, "text-anchor": "middle", opacity: 0 });
      a.lwC = width(a.labC); a.lwR = width(a.labR);
      a.labX = w ? txt(g, signed(a.dc) + " \u2192 " + signed(a.dr), { y: 19, "font-size": tick, "font-weight": 600, fill: C.navy, "text-anchor": "middle", opacity: 0 }) : null;
      if (a.labX) a.lwX = width(a.labX);
      a.tag = w ? txt(g, a.dc > 0 && a.dr > 0 ? "gain holds" : a.dc > 0 ? "gain lost" : "below baseline", { x: W - 6, y: 19, "font-size": 10.5, "font-weight": 600, "text-anchor": "end", fill: a.dr > 0 ? C.greenDeep : C.red, opacity: 0 }) : null;
      g.addEventListener("click", function () { ctl.pick(a.product); });
    });

    svg.__policy = { arms: arms, base: base, topC: topC, topR: topR, bC: bC, bR: bR, rowsY: rowsY, pitch: pitch,
      k: k, kM: kM, zxL: zxL, zxR: zxR, zxM: zxM, zL: zL, zT: zT, zR: zR, zRT: zRT, zM: zM, zMT: zMT, axL: axL, axR: axR, axM: axM };

    var fig = svg.parentNode.parentNode;
    legendChips(fig, [["Geometry (Depth / Edge / Normal)", MOD.depth], ["Motion (Flow)", MOD.flow], ["Semantic (DINOv2 / CLIP)", MOD.dinov2], ["Embodiment (EE Trace)", MOD.ee], ["Plan (Subtask)", MOD.subtask]]
      .concat(w ? [] : [["C2C: upper bar", "#64748B"], ["C2R: lower bar", "#CBD5E1"]]));
    if (w) {
      var rows = [[base.name, base.c2c.toFixed(2) + "%", "\u2014", base.c2r.toFixed(2) + "%", "\u2014"]].concat(arms.map(function (a) { return [a.name, a.c2c.toFixed(2) + "%", signed(a.dc) + " pp", a.c2r.toFixed(2) + "%", signed(a.dr) + " pp"]; }));
      tableView(fig, ["Variant", "C2C success", "C2C \u0394", "C2R success", "C2R \u0394"], rows, "Task-macro success rate over 100 episodes per task; \u0394 is relative to the RGB-only baseline.");
    }
  }

  function drawPolicy(t, picked, svg, START) {
    var S = svg.__policy; if (!S) return;
    var w = svg.__wide, arms = S.arms, base = S.base, side = w ? 5 : 4;
    var P = picked ? arms.filter(function (a) { return a.product === picked; })[0] : null;
    /* boards: the baseline lights up in step 1; from step 2 (C2C) and step 3 (C2R) each board
       adds the leading change, or the clicked variant's own */
    var aC = P || S.topC[0], aR = P || S.topR[0];
    var u1 = ease((t - .35) / 1.7), u2 = ease((t - START[1] - 1.5)), u3 = ease((t - START[2] - 1.5));
    var gC = P ? P.dc : aC.dc, gR = P ? P.dr : aR.dr;
    setBoard(S.bC, base.c2c * u1 + gC * u2, base.c2c, u2 > 0 ? (gC < 0 ? C.red : aC.color) : null);
    setBoard(S.bR, base.c2r * u1 + gR * u3, base.c2r, u3 > 0 ? (gR < 0 ? C.red : aR.color) : null);
    setText(S.bC.sub, u2 > 0 ? signed(gC) + " pp" + (w ? " \u00b7 " + namesOf(P ? [P] : S.topC) : "") : S.bC.subDefault);
    setText(S.bR.sub, u3 > 0 ? signed(gR) + " pp" + (w ? " \u00b7 " + namesOf(P ? [P] : S.topR) : "") : S.bR.subDefault);
    S.bC.sub.setAttribute("fill", u2 > 0 ? (gC < 0 ? C.red : deepen(aC.color, .3)) : C.grey);
    S.bR.sub.setAttribute("fill", u3 > 0 ? (gR < 0 ? C.red : deepen(aR.color, .3)) : C.grey);

    var in2 = ease((t - START[1]) / .5), in3 = ease((t - START[2]) / .5), f0 = ease((t - START[3] - .25) / .9);
    arms.forEach(function (a) {
      var f = ease((t - START[3] - .25 - a.rr * .05) / .9);             // 0: the two panels; 1: folded and re-ranked
      var growC = ease((t - START[1] - .35 - a.rc * .12) / .9), growR = ease((t - START[2] - .35 - a.rc * .12) / .9);
      var dim = P && P !== a ? .4 : 1;
      /* the fold, in order: the bars and their labels leave, the markers set off, the rows
         re-rank (a name dims while it travels, so crossing names never read as a collision) */
      var barOp = 1 - ease(f / .45), tipOp = 1 - ease(f / .4), markOp = ease((f - .2) / .5), linkOp = ease((f - .55) / .45);
      a.g.setAttribute("transform", "translate(0 " + (S.rowsY + (a.rc + (a.rr - a.rc) * f) * S.pitch).toFixed(2) + ")");
      /* bars grow from their panel's zero line; in the Transfer step their tips travel to the
         folded axis and close into the hollow (C2C) and filled (C2R) markers */
      var xC = S.zxL + a.dc * S.k * growC, xR = S.zxR + a.dr * S.k * growR;
      setBar(a.barC, S.zxL, xC, in2 * barOp * dim);
      setBar(a.barR, S.zxR, xR, in3 * barOp * dim);
      var cx = xC + (S.zxM + a.dc * S.kM - xC) * f, rx = xR + (S.zxM + a.dr * S.kM - xR) * f;
      a.ring.setAttribute("cx", cx.toFixed(1)); a.ring.setAttribute("opacity", (markOp * dim).toFixed(3));
      a.dot.setAttribute("cx", rx.toFixed(1)); a.dot.setAttribute("opacity", (markOp * dim).toFixed(3));
      a.link.setAttribute("x1", cx.toFixed(1)); a.link.setAttribute("x2", rx.toFixed(1));
      a.link.setAttribute("opacity", (linkOp * dim).toFixed(3));
      /* value labels sit beside the growing bar tips. A phone's negative bars would push their
         label into the name column, so they label on the far side of the zero line instead. */
      var lc = !w && a.dc < 0 ? S.zxL : xC, lr = !w && a.dr < 0 ? S.zxR : xR;
      var atC = lc + (w && a.dc < 0 ? -(side + a.lwC / 2) : side + a.lwC / 2), atR = lr + (w && a.dr < 0 ? -(side + a.lwR / 2) : side + a.lwR / 2);
      if (w) {
        setPlace(a.labC, atC, 19, in2 * growC * tipOp * dim);
        setPlace(a.labR, atR, 19, in3 * growR * tipOp * dim);
        setPlace(a.labX, Math.max(cx, rx) + 12.5 + a.lwX / 2, 19, ease((f - .6) / .4) * dim);
        a.tag.setAttribute("opacity", (ease((f - .7) / .3) * dim).toFixed(3));
      } else {
        /* the C2C label rises above its ring, the C2R label follows the last marker */
        setPlace(a.labC, atC + (cx - atC) * f, 13.5 - 7.5 * f, in2 * growC * dim);
        a.labC.setAttribute("paint-order", f > 0 ? "stroke" : "fill");        // above its ring the label may sit on the zero line
        a.labC.setAttribute("stroke", f > 0 ? "#fff" : "none"); a.labC.setAttribute("stroke-width", 3); a.labC.setAttribute("stroke-linejoin", "round");
        var end = Math.max(cx, rx) + 8 + a.lwR / 2;
        setPlace(a.labR, atR + (end - atR) * f, 28.5 - 8 * f, in3 * growR * dim);
      }
      a.label.setAttribute("font-weight", P === a ? 700 : 400);
      a.label.setAttribute("fill", P ? (P === a ? C.navy : C.grey2) : t >= START[1] ? C.navy : C.grey);
      a.label.setAttribute("opacity", (1 - .65 * Math.sin(Math.PI * f) * (a.rr === a.rc ? 0 : 1)).toFixed(3));
    });
    function setOp(el, v) { if (el) el.setAttribute("opacity", v.toFixed(3)); }
    if (w) {                                             // the two panels leave first, then the folded axis arrives
      var out = 1 - ease(f0 / .4), into = ease((f0 - .55) / .45);
      setOp(S.zL, in2 * out); setOp(S.zT, in2 * out); setOp(S.axL, in2 * out);
      setOp(S.zR, in3 * out); setOp(S.zRT, in3 * out); setOp(S.axR, in3 * out);
      setOp(S.zM, into); setOp(S.zMT, into); setOp(S.axM, into);
    } else { setOp(S.zL, in2); setOp(S.zT, in2); setOp(S.axL, in2); }
  }

  /* ================= step controller ================= */
  /* The figures fetch their data and build once the opening splash is over (FACET_WHEN_HOME,
     defined by intro.js; at once when there is no splash), so that building them does not
     compete with the splash for the main thread. */
  var whenHome = window.FACET_WHEN_HOME || function (fn) { fn(); };
  function run(o) {
    var fig = document.getElementById(o.id), stage = fig.querySelector(".anim-stage"), btn = fig.querySelector(".anim-play");
    var steps = fig.querySelectorAll(".anim-step"), caps = fig.querySelectorAll(".anim-cap p");
    var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var t = o.REST, want = !reduce, vis = false, started = false, raf = null, last = null, wide = null, data = null, held = false, rt = null, picked = null;
    var svg = mk(stage, "svg", { xmlns: NS, role: "img", "aria-label": o.label || "" });
    var ctl = { pick: function (key) { picked = key; want = false; started = true; var at = o.pickAt || o.START[1] + .6; if (t < at) t = at; held = true; sync(); render(); } };
    function build() {
      if (!data) return;
      var w = fig.clientWidth >= 560;
      if (w === wide) return;
      wide = w;
      while (svg.firstChild) svg.removeChild(svg.firstChild);
      svg.__wide = w;                      // builders' draw functions read it back
      o.build(svg, w, data, ctl);
    }
    function fade(e) {
      var k = +e.getAttribute("data-step"), d = +(e.getAttribute("data-delay") || 0);
      var a = (t - o.START[k] - d) / .5, op = a <= 0 ? 0 : ease(a);
      if (o.swap && k + 1 < o.START.length) { var b = (t - o.START[k + 1]) / .45; if (b > 0) op *= 1 - ease(b); }
      e.setAttribute("opacity", op.toFixed(3));
    }
    function render() {
      svg.setAttribute("opacity", (held ? 1 : Math.min(1, t / .4, (o.T - t) / .6)).toFixed(3));
      Array.prototype.forEach.call(svg.querySelectorAll("[data-step]"), fade);
      if (o.draw) o.draw(t, picked, svg, o.START, o.T);
      var k = 0;
      while (k + 1 < o.START.length && t >= o.START[k + 1]) k++;
      Array.prototype.forEach.call(steps, function (b, j) { b.classList.toggle("on", j === k); b.setAttribute("aria-pressed", j === k ? "true" : "false"); });
      Array.prototype.forEach.call(caps, function (c, j) { c.hidden = j !== k; });
    }
    function frame(now) {
      if (last !== null) t += Math.min(.1, (now - last) / 1000);
      last = now;
      if (t >= o.T) { t -= o.T; if (o.wrap) o.wrap(svg); }
      render();
      raf = requestAnimationFrame(frame);
    }
    function sync() {
      var s = want ? "Pause" : "Play";
      btn.innerHTML = ICON[s]; btn.setAttribute("aria-label", s);
      if (want && vis && data && !raf) { last = null; raf = requestAnimationFrame(frame); }
      if (!(want && vis) && raf) { cancelAnimationFrame(raf); raf = null; }
    }
    btn.onclick = function () { want = !want; if (want) { picked = null; held = false; } sync(); };
    Array.prototype.forEach.call(steps, function (b, k) {
      b.onclick = function () { if (want) t = o.START[k]; else { t = k + 1 < o.START.length ? o.START[k + 1] - .05 : o.REST; render(); } };
    });
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (es) {
        vis = es[es.length - 1].isIntersecting;
        if (vis && want && !started) { started = true; t = 0; }
        sync();
      }, { threshold: .25 }).observe(fig);
    } else { vis = true; if (want) t = 0; }
    window.addEventListener("resize", function () { clearTimeout(rt); rt = setTimeout(function () { build(); render(); }, 150); });
    /* text widths are measured when a figure is built; if the web fonts arrive later than
       that, build once more so the layout is measured with them */
    if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener("loadingdone", function () { clearTimeout(rt); rt = setTimeout(function () { wide = null; build(); render(); }, 150); });
    /* A figure fetches and builds when it approaches the viewport, not while it is far below it
       (and never before the splash is over), so the page does not build five SVG figures at once
       as soon as the visitor arrives. */
    function loadData() {
      if (o.data) fetch(o.data).then(function (r) { return r.json(); }).then(function (d) { data = d; build(); render(); sync(); });
      else { data = {}; build(); render(); sync(); }
    }
    if ("IntersectionObserver" in window) {
      var loadObs = new IntersectionObserver(function (es) {
        if (es[es.length - 1].isIntersecting) { loadObs.disconnect(); whenHome(loadData); }
      }, { rootMargin: "1200px 0px" });
      loadObs.observe(fig);
    } else whenHome(loadData);
    window.__anims = window.__anims || {};
    window.__anims[o.id] = function (s, key) { held = true; want = false; started = true; picked = key === undefined ? picked : key; sync(); t = s; render(); };
  }
  /* Called when the Figure 1 loop wraps: reshuffle the product order and drop the
     composed selections so the next Compose step rolls fresh ones. */
  function wrapWalk(svg) {
    if (!svg.__walk) return;
    svg.__walk.order = shuffle(svg.__walk.order);
    svg.__walk.vFilled = false; svg.__walk.vPhase = -1;
  }
  return { run: run, buildWalk: buildWalk, drawWalk: drawWalk, wrapWalk: wrapWalk, buildFilters: buildFilters,
  buildRecords: buildRecords, drawRecords: drawRecords, buildProducts: buildProducts, drawProducts: drawProducts,
  buildPolicy: buildPolicy, drawPolicy: drawPolicy, START_POLICY: START_POLICY };
})();

// Figure 1: Filter hands over to Annotate after 1.8 s; Annotate shows two products (a 0.3 s
// settle, then 1.5 slots of 3.8 s) and freezes on the second while Compose plays.
var START3 = [0, 1.8, 8.0], START10 = [0, 3.6, 7.2, 10.8, 14.4, 18, 21.6, 25.2, 28.8, 32.4];
var START_REC = [0, 1.6, 5];                             // Figure 5: five thumbnails need less time than a filter pass
FK.run({ id: "mx", data: "assets/data/walkthrough.json", T: 21.6, START: START3, REST: 21.0, build: FK.buildWalk, draw: FK.drawWalk,   // T = Compose start + two 6.8 s selections
         wrap: FK.wrapWalk, label: "One episode through filtering and annotation" });
FK.run({ id: "fig-filters", data: "assets/data/filters.json", T: 36.2, START: START10, REST: 35.6, swap: true, build: FK.buildFilters, label: "The ten DFP checks on real episodes" });
FK.run({ id: "fig-records", data: "assets/data/records.json", T: 12, START: START_REC, REST: 11.4, build: FK.buildRecords, draw: FK.drawRecords, label: "Multi-granularity records for first five frames of episode 713" });
FK.run({ id: "fig-products", T: 12, START: [0, 3.6, 7.4], REST: 11.4, build: FK.buildProducts, draw: FK.drawProducts, label: "Ten annotation products across six axes" });
// Figure 8: the baseline counts up, C2C and C2R each get 5.8 s, then the panels fold and re-rank; a click on a variant jumps to the folded view.
FK.run({ id: "fig-policy", data: "assets/data/policy.json", T: 23.6, START: FK.START_POLICY, REST: 23.0, pickAt: 17.6, build: FK.buildPolicy, draw: FK.drawPolicy,
         label: "Closed-loop success-rate change from the RGB-only baseline for eight auxiliary products" });
