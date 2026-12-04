/* FACET homepage — small page interactions that are not figures:
   the annotation video gallery (Figure 1), the quick-start tabs and the BibTeX copy button. */
(function () {
  "use strict";

  /* ---- Figure 1: synchronized annotation clips, one per dataset ---- */
  function gallery() {
    var fig = document.getElementById("fig-gallery");
    if (!fig || !window.fetch) return;
    var tabs = fig.querySelector(".gallery-tabs"), video = fig.querySelector(".gallery-video");
    var labels = fig.querySelector(".gallery-labels"), meta = fig.querySelector(".gallery-meta");
    var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var clips = [], current = -1, visible = false;

    var SHORT = { "Surface normal": "Normal", "Optical flow": "Flow" };
    function fmt(n) { return Number(n).toLocaleString("en-US"); }
    function place(clip) {
      labels.textContent = "";
      var W = video.videoWidth, H = video.videoHeight;
      if (!W || !H) return;
      clip.tiles.forEach(function (t) {
        var s = document.createElement("span");
        /* tiles are ~110 px wide on phones: use the short modality names there */
        s.textContent = video.clientWidth < 520 ? (SHORT[t.label] || t.label) : t.label;
        s.style.left = (100 * t.x / W) + "%";
        s.style.top = (100 * t.y / H) + "%";
        labels.appendChild(s);
      });
    }
    function show(k) {
      if (k === current) return;
      current = k;
      var clip = clips[k];
      Array.prototype.forEach.call(tabs.children, function (b, j) {
        b.classList.toggle("on", j === k);
        b.setAttribute("aria-selected", j === k ? "true" : "false");
      });
      labels.textContent = "";
      /* manifest paths are relative to the site root (assets/video/…); accept both */
      video.poster = /^assets\//.test(clip.poster) ? clip.poster : "assets/video/" + clip.poster;
      video.src = /^assets\//.test(clip.file) ? clip.file : "assets/video/" + clip.file;
      video.onloadedmetadata = function () { place(clip); };
      var text = "<strong>" + clip.dataset + "</strong> · " + (clip.instruction ? "“" + clip.instruction + "”" : clip.task) +
        " · episode " + fmt(clip.episode_index) + ", " + clip.camera.replace(/_/g, " ") +
        " · source frames " + fmt(clip.source_frame_start) + "–" + fmt(clip.source_frame_end) +
        " · " + (clip.frame_step === 2 ? "every 2nd source frame, " : "") + clip.output_fps + " fps" +
        (clip.flow_display_deadzone_px > 0 ? " · flow below " + clip.flow_display_deadzone_px + " px shown black for display" : "");
      meta.innerHTML = text;
      if (visible && !reduce) video.play().catch(function () {});
    }
    fetch("assets/video/manifest.json").then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    }).then(function (m) {
      clips = Array.isArray(m) ? m : m.clips;
      if (!clips || !clips.length) return;
      clips.forEach(function (c, k) {
        var b = document.createElement("button");
        b.type = "button";
        b.setAttribute("role", "tab");
        b.textContent = c.dataset;
        b.onclick = function () { show(k); };
        tabs.appendChild(b);
      });
      if (reduce) video.controls = true;
      fig.hidden = false;
      show(0);
      if ("IntersectionObserver" in window) {
        new IntersectionObserver(function (es) {
          visible = es[es.length - 1].isIntersecting;
          if (reduce) return;
          if (visible) video.play().catch(function () {}); else video.pause();
        }, { threshold: 0.3 }).observe(fig);
      } else { visible = true; }
      window.addEventListener("resize", function () { if (current >= 0) place(clips[current]); });
    }).catch(function () { /* no clips published: the figure stays hidden */ });
  }

  /* ---- quick-start tabs ---- */
  function tabs() {
    Array.prototype.forEach.call(document.querySelectorAll(".tabs"), function (box) {
      var buttons = box.querySelectorAll(".tab"), panes = box.querySelectorAll(".tab-pane");
      Array.prototype.forEach.call(buttons, function (b, k) {
        b.addEventListener("click", function () {
          Array.prototype.forEach.call(buttons, function (x, j) {
            x.classList.toggle("on", j === k);
            x.setAttribute("aria-selected", j === k ? "true" : "false");
          });
          Array.prototype.forEach.call(panes, function (p, j) { p.hidden = j !== k; });
        });
      });
    });
  }

  /* ---- BibTeX copy ---- */
  function bib() {
    var btn = document.querySelector(".bib-copy"), pre = document.getElementById("bibtex");
    if (!btn || !pre) return;
    btn.addEventListener("click", function () {
      var done = function () { btn.textContent = "Copied"; setTimeout(function () { btn.textContent = "Copy"; }, 1600); };
      if (navigator.clipboard) navigator.clipboard.writeText(pre.textContent).then(done, function () {});
    });
  }

  document.addEventListener("DOMContentLoaded", function () { gallery(); tabs(); bib(); });
})();
