/* FACET homepage — publication-grade Plotly charts.
   Shared grammar: one value axis per panel, thin marks with 4px rounded data ends,
   recessive gridlines, legends above the plot aligned to the plot area, an
   accessible table view under every chart, and no mark that covers an axis line.
   Figure 7a steps one blue hue by processes per task; Figure 7b steps it by
   dataset. Figure 8 keeps the per-modality accents of the annotation figures. */
var FONT = { family: "DM Sans, system-ui, sans-serif", size: 12.5, color: "#334155" };
var CONFIG = { displayModeBar: false, responsive: true };
var NAVY = "#1E2D40", GREY = "#4C6478", GREY2 = "#64748B", RULE = "#CBD5E1", GRID = "#EDF1F6";
var ACCENT = "#245A9E", NAVY_DEEP = "#123A70", SLATE_HATCH = "#94A8BF", MEAN_RED = "#C9503A";

/* One hue per entity, fixed order (validated categorical set, light surface). */
var CAT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"];
/* Sequential blue ramp (Figure 7). */
var BLUE4 = ["#CBE0F5", "#8BBCE6", "#4D8FD0", "#245A9E"];

/* Per-modality accents, identical to the annotation figures and the report. */
var MOD = {
  Depth: "#D8914E", Normal: "#EECE7E", Edge: "#E4C09C",
  "Optical Flow": "#DBC520", Instance: "#7DC8E6",
  DINOv2: "#35AECD", CLIP: "#2D8BC4", Subtask: "#E68086",
  "Camera Pose": "#A38BC9", "EE Trace": "#BC83B8"
};

var PAPER = { paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)" };
var HOVER = { bgcolor: "#FFFFFF", bordercolor: "#CBD5E1", font: { family: FONT.family, size: 12, color: NAVY } };
var BAR_LINE = { color: "rgba(255,255,255,0.9)", width: 1 };

function axisTitle(s) {
  return { text: s, font: { family: FONT.family, size: 12.5, color: NAVY }, standoff: 10 };
}

/* Value axis: grid is recessive, the axis line is drawn above the traces so no
   bar can hide it, and ticks sit outside the plot area. */
function valueAxis(extra) {
  return Object.assign({
    showgrid: true, gridcolor: GRID, griddash: "dot", gridwidth: 1,
    showline: true, linecolor: "#94A3B8", linewidth: 1.2,
    ticks: "outside", ticklen: 4, tickcolor: "#94A3B8",
    tickfont: { family: FONT.family, size: 12, color: GREY },
    zeroline: false, layer: "above traces"
  }, extra || {});
}

function catAxis(extra) {
  return Object.assign({
    showgrid: false, showline: true, linecolor: "#94A3B8", linewidth: 1.2,
    ticks: "", zeroline: false, layer: "above traces"
  }, extra || {});
}

/* Legend chips sit above the plot, left-aligned with the drawing area. */
function chipsLegend(parent, items, left) {
  var old = parent.querySelector(".legend-chips");
  if (old) old.remove();
  var d = document.createElement("div");
  d.className = "legend-chips";
  if (left) d.style.marginLeft = left + "px";
  items.forEach(function (it) {
    var sp = document.createElement("span");
    var sw = document.createElement("i");
    sw.style.backgroundColor = it[1];
    if (it[2]) sw.className = it[2];
    sp.appendChild(sw);
    sp.appendChild(document.createTextNode(it[0]));
    d.appendChild(sp);
  });
  parent.insertBefore(d, parent.querySelector(".plot"));
}

/* Every chart ships a table view of the same numbers (accessibility + print). */
function table(parent, head, rows, caption) {
  var old = parent.querySelector(".chart-table");
  if (old) old.remove();
  var details = document.createElement("details");
  details.className = "chart-table";
  var summary = document.createElement("summary");
  summary.textContent = "Table view";
  details.appendChild(summary);
  var wrap = document.createElement("div");
  wrap.className = "ds-wrap";
  var t = document.createElement("table");
  t.className = "ds-table";
  var thead = document.createElement("thead");
  var tr = document.createElement("tr");
  head.forEach(function (h) {
    var th = document.createElement("th");
    th.scope = "col";
    th.textContent = h;
    tr.appendChild(th);
  });
  thead.appendChild(tr);
  t.appendChild(thead);
  var tb = document.createElement("tbody");
  rows.forEach(function (r) {
    var row = document.createElement("tr");
    r.forEach(function (c, j) {
      var cell = document.createElement(j === 0 ? "th" : "td");
      if (j === 0) cell.scope = "row";
      cell.textContent = c;
      row.appendChild(cell);
    });
    tb.appendChild(row);
  });
  t.appendChild(tb);
  wrap.appendChild(t);
  details.appendChild(wrap);
  if (caption) {
    var cap = document.createElement("p");
    cap.className = "note";
    cap.textContent = caption;
    details.appendChild(cap);
  }
  parent.appendChild(details);
}

/* ---- Frames flagged per trajectory check (chart removed from the page; kept for reuse) ---- */
var COVERAGE = [  // dataset, hours, frames (M), motionless, sudden, extreme, trend, FK, total, runtime
  ["ABC-130K", 3586, 387.33, 0.732, 0.029, 5.682, 17.118, 0.00, 22.463, "2h 59m"],
  ["AgiBotWorld", 2622, 283.15, 8.04, 0.003, 4.31, 0.00, 1.75, 13.65, "3h 12m"],
  ["RoboTwin", 112, 6.08, 8.41, 0.014, 2.47, 0.00, null, 10.62, "11m"],
  ["ABC-Sim", 413, 44.55, 5.978, 0.053, 4.713, 0.368, 0.00, 11.039, "1h 37m"]
];

function coverage() {
  var el = document.getElementById("plot-coverage");
  if (!el) return;
  var names = ["Motionless trim", "Sudden change", "Extreme value", "Trend alignment", "FK consistency"];
  var colors = CAT.slice(0, 5);
  /* Small per-check values are drawn as thin bars; each bar is labelled so the
     sub-percent checks do not depend on bar height to be readable. */
  var traces = names.map(function (nm, j) {
    return {
      type: "bar",
      name: nm,
      x: COVERAGE.map(function (r) { return r[0]; }),
      y: COVERAGE.map(function (r) { return r[j + 3] === null ? 0 : r[j + 3]; }),
      marker: { color: colors[j], line: BAR_LINE },
      text: COVERAGE.map(function (r) {
        if (r[j + 3] === null || r[j + 3] < 0.1) return "";
        return r[j + 3].toFixed(1);
      }),
      textposition: "outside",
      textfont: { family: FONT.family, size: 10, color: GREY },
      cliponaxis: false,
      customdata: COVERAGE.map(function (r) { return r[j + 3] === null ? "Not evaluated on this dataset" : r[j + 3].toFixed(3) + "% of frames"; }),
      hovertemplate: "<b>%{x}</b> \u00b7 " + nm + "<br>%{customdata}<extra></extra>"
    };
  });
  traces.push({
    type: "bar",
    name: "Any check",
    x: COVERAGE.map(function (r) { return r[0]; }),
    y: COVERAGE.map(function (r) { return r[8]; }),
    marker: { color: "#1E2D40", line: BAR_LINE },
    text: COVERAGE.map(function (r) { return r[8].toFixed(1); }),
    textposition: "outside",
    textfont: { family: FONT.family, size: 11.5, color: NAVY },
    cliponaxis: false,
    hovertemplate: "<b>%{x}</b> \u00b7 any check<br>%{y:.2f}% of frames (deduplicated)<extra></extra>"
  });
  chipsLegend(el.parentNode, names.map(function (nm, j) { return [nm, colors[j]]; }).concat([["Any check (deduplicated)", "#1E2D40"]]), 56);
  Plotly.newPlot(el, traces, Object.assign({
    barmode: "group", barcornerradius: 3,
    bargap: 0.3, bargroupgap: 0.06,
    margin: { l: 56, r: 18, t: 26, b: 50 },
    font: FONT, hoverlabel: HOVER, showlegend: false,
    xaxis: catAxis({ title: axisTitle("Dataset"), type: "category", tickfont: { family: FONT.family, size: 12.5, color: NAVY } }),
    yaxis: valueAxis({ title: axisTitle("Frames flagged (%)"), range: [0, 29], dtick: 5 })
  }, PAPER), CONFIG);
  table(el.parentNode, ["Dataset", "Motionless trim", "Sudden change", "Extreme value", "Trend alignment", "FK consistency", "Any check", "Wall-clock"],
    COVERAGE.map(function (r) {
      return [r[0], r[3].toFixed(3) + "%", r[4].toFixed(3) + "%", r[5].toFixed(3) + "%", r[6].toFixed(3) + "%",
        r[7] === null ? "not evaluated" : r[7].toFixed(2) + "%", r[8].toFixed(2) + "%", r[9]];
    }), "Shares of all source frames; \u201cAny check\u201d is deduplicated across the five checks.");
}

/* ---- Figure 7a: DFP scaling on 6,400 ABC-130K episodes, grouped by task count ---- */
var SWEEP_T = { 1: [1948.8, 1254.7, 873.9, 712.0], 2: [979.4, 620.0, 453.1, 357.0], 4: [498.1, 309.7, 224.4, 188.4], 8: [249.5, 160.2, 115.9, 131.2] };
var SWEEP_C = { 1: [3.11, 5.07, 7.75, 10.80], 2: [6.22, 10.22, 15.31, 21.72], 4: [12.37, 20.45, 30.77, 44.57], 8: [24.70, 40.34, 60.96, 72.59] };

function scaling() {
  var el = document.getElementById("plot-scaling");
  if (!el) return;
  var tasks = [1, 2, 4, 8], procs = [1, 2, 4, 8];
  var group = tasks.map(function (tk) { return tk + (tk > 1 ? " tasks" : " task"); });
  var procColors = ["#CBE0F5", "#8BBCE6", "#4D8FD0", "#245A9E"];
  var traces = procs.map(function (pk, j) {
    return {
      type: "bar",
      name: pk + (pk > 1 ? " processes" : " process"),
      x: group,
      y: tasks.map(function (tk) { return SWEEP_T[tk][j]; }),
      marker: {
        color: tasks.map(function (tk) { return tk * pk === 32 ? NAVY_DEEP : procColors[j]; }),
        line: { color: tasks.map(function (tk) { return tk * pk === 32 ? "#0D2952" : "rgba(255,255,255,0.9)"; }),
                width: tasks.map(function (tk) { return tk * pk === 32 ? 1.5 : 1; }) },
        pattern: {
          shape: tasks.map(function (tk) { return tk * pk > 32 ? "/" : ""; }),
          fgcolor: "#FFFFFF", fgopacity: 0.55, size: 7, solidity: 0.35
        }
      },
      /* bar-top values only where bars are wide enough to read them (table view has all) */
      text: tasks.map(function (tk) {
        if (el.clientWidth < 420) return "";
        var t = SWEEP_T[tk][j];
        return t >= 1000 ? (t / 1000).toFixed(1) + "k" : Math.round(t);
      }),
      textposition: "outside",
      textfont: { family: FONT.family, size: 9.5, color: NAVY },
      cliponaxis: false,
      customdata: tasks.map(function (tk) { return [tk, SWEEP_C[tk][j], 1948.8 / SWEEP_T[tk][j]]; }),
      hovertemplate: "<b>%{customdata[0]} task(s) \u00b7 " + pk + " process(es)</b><br>Runtime: %{y:.1f} s (%{customdata[2]:.1f}\u00d7)<br>CPU utilization: %{customdata[1]}% of 32 cores<extra></extra>",
      legendgroup: "procs"
    };
  });
  chipsLegend(el.parentNode, procs.map(function (pk, j) { return [pk + (pk > 1 ? " procs" : " proc"), procColors[j]]; })
    .concat([["Fastest (8 \u00d7 4)", NAVY_DEEP], ["> 32 cores", SLATE_HATCH, "swatch-hatch"]]), 56);
  Plotly.newPlot(el, traces, Object.assign({
    barmode: "group", barcornerradius: { tl: 3, tr: 3 }, constraintext: "none",
    bargap: 0.18, bargroupgap: 0.04,
    margin: { l: 56, r: 8, t: 22, b: 50 },
    font: FONT, hoverlabel: HOVER, showlegend: false,
    xaxis: catAxis({ title: axisTitle("Concurrent tasks"), type: "category", tickfont: { family: FONT.family, size: 12.5, color: NAVY } }),
    yaxis: valueAxis({ title: axisTitle("Wall-clock runtime (s)"), range: [0, 2250], dtick: 500 })
  }, PAPER), CONFIG).then(function () { grow(el, false); });
  el.removeAllListeners && el.removeAllListeners("plotly_click");
  el.on("plotly_click", function (ev) {
    var pt = ev.points[0];
    if (pt && DFP_RACE) DFP_RACE.set(dfpSelection(tasks[pt.pointNumber], procs[pt.curveNumber]));
  });
  var rows = [];
  tasks.forEach(function (tk) { procs.forEach(function (pk, j) {
    rows.push([tk + " \u00d7 " + pk, SWEEP_T[tk][j].toFixed(1), (1948.8 / SWEEP_T[tk][j]).toFixed(1) + "\u00d7",
      SWEEP_C[tk][j] + "%" + (tk * pk > 32 ? " (oversubscribed)" : "")]);
  }); });
  table(el.parentNode, ["tasks \u00d7 processes", "Runtime (s)", "Speedup vs 1\u00d71", "CPU utilization (% of 32 cores)"], rows,
    "6,400 ABC-130K episodes from 32 tasks. Runtime excludes data preparation, queueing and S3 upload.");
}

/* ---- Figure 7b: per-node DAP speedup from overlapped execution ---- */
var SPEEDUP = [  // node, ABC-130K, AgiBotWorld, RoboTwin, ABC-Sim, mean, GPU utilization at limit 1
  ["CLIP", 2.66, 3.43, 1.33, 2.41, 2.46, "3–18"],
  ["Optical Flow", 2.24, 2.35, 1.58, 1.67, 1.96, "35–48"],
  ["DINOv2", 1.22, 1.33, 1.21, 1.78, 1.38, "29–73"],
  ["Subtask", 1.29, 1.46, 1.24, 1.32, 1.33, "15–29"],
  ["Depth", 1.43, 1.51, 1.17, 1.13, 1.31, "56–75"],
  ["Instance", 1.01, 1.04, 1.18, 1.08, 1.07, "69–77"],
  ["Normal", 1.09, 1.07, 1.05, 1.07, 1.07, "64–86"],
  ["Edge", 1.01, 1.03, 1.04, 1.05, 1.03, "85–96"]
];
var DATASETS = ["ABC-130K", "AgiBotWorld", "RoboTwin", "ABC-Sim"];
var DATASET_COLORS = ["#8BBCE6", "#4D8FD0", "#245A9E", "#123A70"];

function speedup() {
  var el = document.getElementById("plot-speedup");
  if (!el) return;
  var nodes = SPEEDUP.map(function (r) { return r[0]; });
  /* Bars start at 1.0 (no gain), so a gain is the visible length and the 1.0
     reference line is never covered by a mark. */
  var traces = DATASETS.map(function (nm, j) {
    return {
      type: "bar", orientation: "h", name: nm,
      y: nodes,
      x: SPEEDUP.map(function (r) { return +(r[1 + j] - 1).toFixed(2); }),
      base: 1,
      marker: { color: DATASET_COLORS[j], line: BAR_LINE },
      hovertemplate: "<b>%{y}</b> · " + nm + "<br>Speedup: %{customdata:.2f}×<extra></extra>",
      customdata: SPEEDUP.map(function (r) { return r[1 + j]; }),
      cliponaxis: false
    };
  });
  traces.push({
    type: "scatter", mode: "markers", name: "Mean",
    y: nodes, x: SPEEDUP.map(function (r) { return r[5]; }),
    marker: { symbol: "diamond", size: 11, color: MEAN_RED, line: { color: "#FFFFFF", width: 1.8 } },
    customdata: SPEEDUP.map(function (r) { return [r[6]]; }),
    hovertemplate: "<b>%{y}</b> · mean<br>Speedup: %{x:.2f}×<br>GPU utilization at limit 1: %{customdata[0]}%<extra></extra>"
  });

  chipsLegend(el.parentNode,
    DATASETS.map(function (nm, j) { return [nm, DATASET_COLORS[j]]; }).concat([["Mean", MEAN_RED, "swatch-diamond"]]), 96);

  var meanNotes = SPEEDUP.map(function (r) {
    return {
      x: 1.02, y: r[0], xref: "paper", yref: "y", xanchor: "left",
      text: "<b>" + r[5].toFixed(2) + "×</b>",
      showarrow: false, font: { family: FONT.family, size: 11.5, color: NAVY }
    };
  });
  meanNotes.push({
    x: 1.02, y: 1.03, xref: "paper", yref: "paper", xanchor: "left",
    text: "mean", showarrow: false, font: { family: FONT.family, size: 11.5, color: GREY2 }
  });

  Plotly.newPlot(el, traces, Object.assign({
    barmode: "group", barcornerradius: { tr: 4, br: 4 },
    bargap: 0.2, bargroupgap: 0.04,
    margin: { l: 96, r: 46, t: 22, b: 50 },
    font: FONT, hoverlabel: HOVER, showlegend: false,
    xaxis: valueAxis({
      title: axisTitle("Speedup over in-flight limit 1"),
      tickvals: el.clientWidth < 420 ? [1, 2, 3] : [1, 1.5, 2, 2.5, 3, 3.5],
      ticktext: el.clientWidth < 420 ? ["1×", "2×", "3×"] : ["1.0×", "1.5×", "2.0×", "2.5×", "3.0×", "3.5×"], tickangle: 0
    }),
    yaxis: catAxis({ autorange: "reversed", automargin: false, ticksuffix: "  ", tickfont: { family: FONT.family, size: 12.5, color: NAVY } }),
    /* the 1.0x reference is drawn above the bars that start on it */
    shapes: [{ type: "line", layer: "above", x0: 1, x1: 1, y0: 0, y1: 1, xref: "x", yref: "paper", line: { color: "#475569", width: 1.3 } }],
    annotations: meanNotes
  }, PAPER), CONFIG).then(function () { grow(el, true); });
  el.removeAllListeners && el.removeAllListeners("plotly_click");
  el.on("plotly_click", function (ev) {
    var pt = ev.points[0];
    if (pt && pt.curveNumber < DATASETS.length && DAP_RACE && DAP_RUNTIME) DAP_RACE.set(dapSelection(SPEEDUP[pt.pointNumber][0], pt.curveNumber));
  });
  table(el.parentNode, ["Node", "ABC-130K", "AgiBotWorld", "RoboTwin", "ABC-Sim", "Mean", "GPU utilization at limit 1"],
    SPEEDUP.map(function (r) { return [r[0], r[1].toFixed(2) + "×", r[2].toFixed(2) + "×", r[3].toFixed(2) + "×", r[4].toFixed(2) + "×", r[5].toFixed(2) + "×", r[6] + "%"]; }),
    "Runtime at in-flight limit 1 divided by the fastest runtime across limits 2–8; outputs are identical across limits.");
}

/* ---- Figure 7: bars grow when the chart first scrolls into view ---- */
var REDUCED = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
function grow(el, horizontal) {
  if (el.__grown || REDUCED || !("IntersectionObserver" in window) || !el.animate) return;
  el.classList.add("pre");
  if (el.__growObs) return;
  el.__growObs = new IntersectionObserver(function (entries) {
    if (!entries[entries.length - 1].isIntersecting) return;
    el.__growObs.disconnect();
    el.__grown = true;
    el.classList.remove("pre");
    var ease = "cubic-bezier(.2,.75,.25,1)";
    el.querySelectorAll(".trace.bars").forEach(function (tr, j) {
      tr.querySelectorAll(".point path").forEach(function (path, i) {
        path.style.transformBox = "fill-box";
        path.style.transformOrigin = horizontal ? "left center" : "center bottom";
        path.animate([{ transform: horizontal ? "scaleX(0)" : "scaleY(0)" }, { transform: "none" }],
          { duration: 750, delay: i * 70 + j * 35, easing: ease, fill: "backwards" });
      });
    });
    el.querySelectorAll(".trace.bars .textpoint, .scatterlayer .point, .annotation").forEach(function (n) {
      n.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 350, delay: 750, fill: "backwards" });
    });
  }, { threshold: 0.35 });
  el.__growObs.observe(el);
}

/* ---- Figure 7: a race between the baseline and a faster configuration ----
   Both lanes run at their measured pace, replayed so the slower one takes RACE_S
   seconds; it restarts whenever it scrolls into view or another bar is clicked.
   A click on the lanes jumps to the end. The result line is always visible. */
var RACE_S = 3.2;
function race(host) {
  host.innerHTML = '<p class="race-head"><b></b><span>click a bar below to race it</span></p>' +
    ["slow", "fast"].map(function (k) {
      return '<div class="race-lane ' + k + '"><span class="race-name"></span><div class="race-track"><i></i></div><b class="race-clock"></b></div>';
    }).join("") + '<p class="race-result"><b></b><span></span></p>';
  var lanes = Array.prototype.map.call(host.querySelectorAll(".race-lane"), function (l) {
    return { el: l, name: l.querySelector(".race-name"), bar: l.querySelector("i"), clock: l.querySelector(".race-clock") };
  });
  var head = host.querySelector(".race-head b"), result = host.querySelector(".race-result");
  var cur = null, t = 0, speed = 1, raf = 0, last = 0, visible = false, stopped = false;
  function paint() {
    lanes.forEach(function (l, k) {
      var p = Math.min(1, t / cur.totals[k]);
      l.bar.style.transform = "scaleX(" + p + ")";
      l.clock.textContent = cur.fmt(cur.totals[k] * p);
      l.el.classList.toggle("done", p >= 1);
    });
  }
  function tick(now) {
    t += Math.min(0.1, (now - last) / 1000) * speed; last = now;
    if (t >= cur.totals[0]) t = cur.totals[0];
    paint();
    raf = t < cur.totals[0] ? requestAnimationFrame(tick) : 0;
  }
  function run() {
    if (REDUCED || stopped) { t = cur.totals[0]; paint(); return; }
    t = 0; paint();
    if (!raf) { last = performance.now(); raf = requestAnimationFrame(tick); }
  }
  host.addEventListener("click", function (e) {
    if (!e.target.closest(".race-lane")) return;
    stopped = true; t = cur.totals[0]; paint();
  });
  new IntersectionObserver(function (entries) {
    var now = entries[entries.length - 1].isIntersecting;
    if (now && !visible && cur) run();
    visible = now;
  }, { threshold: 0.6 }).observe(host);
  return {
    set: function (sel) {
      cur = sel;
      speed = sel.totals[0] / RACE_S;
      head.textContent = sel.head;
      lanes.forEach(function (l, k) { l.name.innerHTML = sel.names[k]; });
      result.firstChild.textContent = sel.ratio + "× faster";
      result.lastChild.textContent = sel.note + " · replayed " + Math.round(speed * sel.unitS).toLocaleString("en-US") + "× faster than measured";
      if (visible) { stopped = false; run(); } else { t = sel.totals[0]; paint(); }
    }
  };
}

function seconds(v) { return v.toFixed(1) + " s"; }
function minutes(v) { return v.toFixed(1) + " min"; }
var DFP_RACE = null, DAP_RACE = null, DAP_RUNTIME = null;
function plural(n, w) { return n + " " + w + (n > 1 ? "es" : ""); }
function dfpSelection(tk, pk) {
  var v = SWEEP_T[tk][[1, 2, 4, 8].indexOf(pk)];
  return {
    head: "DFP · 6,400 ABC-130K episodes", fmt: seconds, unitS: 1, totals: [1948.8, v],
    names: ["1 task × 1 process", tk + (tk > 1 ? " tasks" : " task") + " × " + plural(pk, "process")],
    ratio: (1948.8 / v).toFixed(1), note: "identical filtering results"
  };
}
function dapSelection(node, j) {
  var ds = DATASETS[j], rt = DAP_RUNTIME.runtime[ds][node], best = 1;
  for (var k = 2; k < rt.length; k++) if (rt[k] < rt[best]) best = k;
  var row = SPEEDUP.filter(function (r) { return r[0] === node; })[0];
  return {
    head: "DAP · " + node + " on " + ds, fmt: minutes, unitS: 60, totals: [rt[0], rt[best]],
    names: ["in-flight limit 1", "in-flight limit " + DAP_RUNTIME.limits[best]],
    ratio: row[1 + j].toFixed(2), note: "identical annotations"
  };
}
function races() {
  var a = document.querySelector('[data-race="dfp"]'), b = document.querySelector('[data-race="dap"]');
  if (a) { DFP_RACE = race(a); DFP_RACE.set(dfpSelection(8, 4)); }
  if (b) {
    fetch("assets/data/dap_overlap.json").then(function (r) { if (!r.ok) throw Error(r.status); return r.json(); })
      .then(function (d) { DAP_RUNTIME = d; DAP_RACE = race(b); DAP_RACE.set(dapSelection("CLIP", 1)); })
      .catch(function () { b.hidden = true; });
  }
}

function init() {
  if (!window.Plotly) return;
  races();
  coverage();
  scaling();
  speedup();
}
/* the page loads this script once Plotly is there, which may be well after the document is parsed */
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
else init();

var __rt = null;
window.addEventListener("resize", function () {
  clearTimeout(__rt);
  __rt = setTimeout(function () { if (window.Plotly) { scaling(); speedup(); } }, 200);
});
