/* FACET homepage — opening splash.
   A wall of tiles flows like a sheet of glass. Every tile is one annotation product of a
   released robot episode (depth, surface normals, edges, optical flow, instance tracks,
   DINOv2 and CLIP codes, end-effector traces, subtasks, camera pose) or its source RGB;
   tools/make_intro_tiles.py builds the atlas and assets/intro/tiles.json says which cell
   shows what.

   WebGL draws the whole wall in one call every frame, into a fixed 1280 x 720 buffer that
   the canvas stretches to the display (object-fit: cover):
     * the wall lies on the floor and recedes toward a vanishing point, so tiles near the
       bottom are large and tiles at the top are small,
     * the wall rides slow sine waves; every tile is lifted and tilted by the wave under its
       centre, which is what makes the surface read as flowing glass,
     * every tile is tinted like glass and lit from the slope it lies on, carries a lit bevel
       inside its seam, and sinks into the dark with distance.
   Nothing is created or uploaded while the wall plays, and the page's heavy parts (charts,
   figures, formulas) wait for FACET_WHEN_HOME below, so the splash has the main thread to
   itself.

   The wall is photographic from its first frame and never shows a "still loading" state: a
   soft copy of the atlas travels inside the page (tiles-preview.js, as a data URL) and is
   decoded before anything is drawn. The full atlas is requested in parallel and replaces
   the copy in one step when it has arrived, whichever of the two is decoded first; if both
   are decoded by the first frame, only the atlas is ever uploaded.

   Without WebGL the wall is drawn once with Canvas 2D and holds still.
   The splash plays once per session for 15 s and then fades; the Enter button (or Enter /
   Esc on the keyboard) opens the page immediately. */
(function () {
  var root = document.getElementById("intro");
  var btn = root && root.querySelector(".intro-enter");
  var canvas = root && root.querySelector(".intro-canvas");
  if (!root || !btn || !canvas) return;

  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var seen = false;
  try { seen = sessionStorage.getItem("facet-intro-seen") === "1"; } catch (e) { /* storage blocked: always play */ }

  /* ---------- parameters (kept in one place so the look can be tuned) ---------- */
  /* the atlas and its layout: the numbers tools/make_intro_tiles.py writes */
  var ATLAS = { src: "assets/intro/tiles.jpg", cols: 42, cells: 39, cellW: 96, cellH: 72, width: 4096, height: 2048, pad: .5 };
  /* the in-page copy of the atlas (tiles-preview.js): a data URL that brings its own layout.
     null when that file is missing, and then the wall waits for the atlas alone */
  var PREVIEW = window.FACET_INTRO_PREVIEW || null;
  /* `near` rows lie between the camera and y = 0. Without them the screen's bottom edge is
     bare whenever the wave lifts the nearest row. */
  var WALL = { cols: 72, rows: 50, near: 2, tileW: 0.5, tileH: 0.39 };
  var CAM = { dist: 1.2, height: 2.6, pitch: 0.62, focal: 700 };
  var OUT_W = 1280, OUT_H = 720;            // the buffer the wall is drawn into, whatever the display is
  var PLAY_MS = 15000;                      // the wall flows this long, then the page opens by itself
  var TINT = [0.47, 0.67, 0.94];            // the glass tint, as rgb in 0..1

  /* ---------- the surface ---------- */
  var SX = 0, SY = 0;                       // set by slope(): the wave's gradient where it was asked for
  function wave(x, y, t) {
    return Math.sin(x * 0.55 + t * 0.55) * 0.55
         + Math.sin(y * 0.42 - t * 0.38 + 1.7) * 0.45
         + Math.sin((x + y) * 0.30 + t * 0.27 + 0.6) * 0.65
         + Math.sin(x * 1.7 - y * 1.1 + t * 0.9) * 0.07;           // a fine ripple for tiles this small
  }
  function slope(x, y, t) {                 // the analytic derivative of wave()
    var fine = Math.cos(x * 1.7 - y * 1.1 + t * 0.9) * 0.07;
    SX = Math.cos(x * 0.55 + t * 0.55) * 0.55 * 0.55 + Math.cos((x + y) * 0.30 + t * 0.27 + 0.6) * 0.65 * 0.30 + fine * 1.7;
    SY = Math.cos(y * 0.42 - t * 0.38 + 1.7) * 0.45 * 0.42 + Math.cos((x + y) * 0.30 + t * 0.27 + 0.6) * 0.65 * 0.30 - fine * 1.1;
  }
  function smoothstep(a, b, x) { var u = Math.max(0, Math.min(1, (x - a) / (b - a))); return u * u * (3 - 2 * u); }

  /* ---------- the tiles ---------- */
  var TILES = WALL.cols * WALL.rows, FLOATS = 8;          // per vertex: x, y, u, v, light, width, edge x, edge y
  var verts = new Float32Array(TILES * 4 * FLOATS);
  var indices = new Uint16Array(TILES * 6);
  var cellOf = new Uint16Array(TILES), tiltX = new Float32Array(TILES), tiltY = new Float32Array(TILES);
  var CORNER_X = [0, 1, 1, 0], CORNER_Y = [1, 1, 0, 0];   // corners near-left, near-right, far-right, far-left
  var TRIANGLE = [0, 1, 2, 0, 2, 3];
  var PX = [0, 0, 0, 0], PY = [0, 0, 0, 0];               // scratch: one tile's projected corners
  (function layoutTiles() {
    /* which atlas cell a tile shows, and a slight tilt of its own: both from a hash of its
       place on the wall, so the pattern is the same in every frame and every session */
    for (var r = 0, k = 0; r < WALL.rows; r++) {
      for (var c = 0; c < WALL.cols; c++, k++) {
        var h = (c * 73856093 ^ r * 19349663 ^ c * r * 83492791) >>> 0;
        cellOf[k] = h % ATLAS.cells;
        tiltX[k] = ((h & 1023) / 1023 - .5) * .07;
        tiltY[k] = (((h >>> 10) & 1023) / 1023 - .5) * .07;
        for (var i = 0; i < 6; i++) indices[k * 6 + i] = k * 4 + TRIANGLE[i];
      }
    }
  })();

  var COS_P = Math.cos(CAM.pitch), SIN_P = Math.sin(CAM.pitch);
  /* Projection is inlined in buildWall's hot loop. In words: camera space has y forward
     and z up; looking down by PITCH rotates the world UP about x, so
       forward = py*cos - pz*sin        up = py*sin + pz*cos
     and screen = camera-space * focal / forward. */
  var lastTiles = 0;
  function buildWall(t) {
    var cols = WALL.cols, rows = WALL.rows, tw = WALL.tileW, th = WALL.tileH, half = cols / 2;
    var a = current, f = verts, n = 0;
    for (var r = rows - 1; r >= 0; r--) {                  // far rows first: the painter's order, no sort needed
      var cy = (r - WALL.near) * th + th / 2;
      for (var c = 0; c < cols; c++) {
        var k = c + r * cols, cx = (c - half + 0.5) * tw;
        var lift = wave(cx, cy, t) * 0.55 - CAM.height;
        slope(cx, cy, t);
        var gx = SX * 0.55 + tiltX[k], gy = SY * 0.55 + tiltY[k];
        var depth = 0, minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9, inView = true;
        for (var i = 0; i < 4; i++) {
          var dx = (CORNER_X[i] - .5) * 0.92 * tw, dy = (CORNER_Y[i] - .5) * 0.92 * th;   // the seam: 4 % of the tile on each side
          var wy = cy + dy + CAM.dist, pz = lift + gx * dx + gy * dy;
          var forward = wy * COS_P - pz * SIN_P;
          if (forward <= 0.2 || forward > 40) { inView = false; break; }
          var scale = CAM.focal / forward, sx = OUT_W / 2 + (cx + dx) * scale, sy = OUT_H / 2 - (wy * SIN_P + pz * COS_P) * scale;
          PX[i] = sx; PY[i] = sy; depth += forward;
          if (sx < minX) minX = sx;
          if (sx > maxX) maxX = sx;
          if (sy < minY) minY = sy;
          if (sy > maxY) maxY = sy;
        }
        if (!inView || maxX < -40 || minX > OUT_W + 40 || maxY < -40 || minY > OUT_H + 40) continue;

        /* lighting from the slope at the tile centre, a slow band of light travelling
           across the wall, and the dark that comes with distance */
        var nz = 1 / Math.sqrt(gx * gx + gy * gy + 1), dim = 1 - nz;
        var band = smoothstep(0.1, 1.0, Math.sin((minX + maxX) / 440 - t * 0.8));
        var fog = Math.max(0, 1 - (depth * 0.25 - 12) / 28);
        var light = (0.60 + 0.30 * nz + dim * Math.sqrt(dim) + band * 0.28) * (0.22 + 0.78 * fog);
        var tileWidth = (Math.abs(PX[1] - PX[0]) + Math.abs(PX[2] - PX[3])) / 2;

        var cell = cellOf[k], column = cell % a.cols, row = (cell - column) / a.cols;
        var u0 = (column * a.cellW + a.pad) / a.width, u1 = ((column + 1) * a.cellW - a.pad) / a.width;
        var v0 = (row * a.cellH + a.pad) / a.height, v1 = ((row + 1) * a.cellH - a.pad) / a.height;
        for (i = 0; i < 4; i++) {
          var o = (n * 4 + i) * FLOATS;
          f[o] = PX[i]; f[o + 1] = PY[i];
          f[o + 2] = CORNER_X[i] ? u1 : u0;
          f[o + 3] = CORNER_Y[i] ? v1 : v0;                // the near edge of a tile shows the bottom of its picture
          f[o + 4] = light; f[o + 5] = tileWidth; f[o + 6] = CORNER_X[i]; f[o + 7] = CORNER_Y[i];
        }
        n++;
      }
    }
    lastTiles = n;
    return n;
  }

  /* ---------- WebGL: the wall in one call per frame ---------- */
  var gl = null, uniform = {}, vertexBuffer = null, indexBuffer = null, texture = null;
  var VERTEX_SHADER = [
    "attribute vec2 a_pos;",
    "attribute vec2 a_uv;",
    "attribute vec2 a_light;",        // x: brightness of the tile; y: its width in pixels
    "attribute vec2 a_edge;",         // position across the tile, 0 .. 1
    "uniform vec2 u_out;",
    "varying vec2 v_uv;",
    "varying vec2 v_light;",
    "varying vec2 v_edge;",
    "void main() {",
    "  v_uv = a_uv; v_light = a_light; v_edge = a_edge;",
    "  gl_Position = vec4(a_pos / u_out * 2.0 - 1.0, 0.0, 1.0) * vec4(1.0, -1.0, 1.0, 1.0);",   // buffer pixels: y down
    "}"].join("\n");
  var FRAGMENT_SHADER = [
    "precision mediump float;",
    "uniform sampler2D u_tex;",
    "uniform vec3 u_tint;",
    "varying vec2 v_uv;",
    "varying vec2 v_light;",
    "varying vec2 v_edge;",
    "void main() {",
    "  vec3 color = mix(texture2D(u_tex, v_uv).rgb, u_tint, 0.16) * min(v_light.x, 1.0);",
    "  float edge = min(min(v_edge.x, 1.0 - v_edge.x), min(v_edge.y, 1.0 - v_edge.y));",
    "  float bevel = (1.0 - smoothstep(0.03, 0.05, edge)) * (1.0 - smoothstep(0.0, 0.014, edge));",   // a thin ring inside the seam
    "  float legible = smoothstep(9.0, 24.0, v_light.y);",                                          // only where the tile is big enough to show it
    "  color += bevel * legible * 0.22 * vec3(0.59, 0.75, 0.92) * min(v_light.x * 1.3, 1.0);",
    "  gl_FragColor = vec4(color, 1.0);",
    "}"].join("\n");

  function compile(type, source) {
    var shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
    return shader;
  }
  function setupGL() {
    var attributes = { antialias: true, alpha: false, depth: false, stencil: false, preserveDrawingBuffer: false, powerPreference: "high-performance" };
    gl = canvas.getContext("webgl2", attributes) || canvas.getContext("webgl", attributes) || canvas.getContext("experimental-webgl", attributes);
    if (!gl) return false;
    var program = gl.createProgram();
    gl.attachShader(program, compile(gl.VERTEX_SHADER, VERTEX_SHADER));
    gl.attachShader(program, compile(gl.FRAGMENT_SHADER, FRAGMENT_SHADER));
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    ["u_out", "u_tex", "u_tint"].forEach(function (name) { uniform[name] = gl.getUniformLocation(program, name); });
    gl.uniform2f(uniform.u_out, OUT_W, OUT_H);
    gl.uniform3f(uniform.u_tint, TINT[0], TINT[1], TINT[2]);
    gl.uniform1i(uniform.u_tex, 0);
    vertexBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vertexBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, verts.byteLength, gl.DYNAMIC_DRAW);
    indexBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, indexBuffer);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
    var stride = FLOATS * 4;
    [["a_pos", 0], ["a_uv", 2], ["a_light", 4], ["a_edge", 6]].forEach(function (pair) {
      var at = gl.getAttribLocation(program, pair[0]);
      gl.enableVertexAttribArray(at);
      gl.vertexAttribPointer(at, 2, gl.FLOAT, false, stride, pair[1] * 4);
    });
    texture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);   // mipmaps keep the small far tiles from shimmering
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.viewport(0, 0, OUT_W, OUT_H);
    gl.clearColor(11 / 255, 15 / 255, 20 / 255, 1);
    return true;
  }
  function upload(image) {
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
    gl.generateMipmap(gl.TEXTURE_2D);
  }
  function frame(now) {
    if (!running) return;
    raf = requestAnimationFrame(frame);                    // asked for first, so a failing frame cannot stop the wall
    applyReady();
    if (!current) return;                                  // nothing photographic to draw yet
    var n = buildWall((now - t0) / 1000);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.bindBuffer(gl.ARRAY_BUFFER, vertexBuffer);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, verts.subarray(0, n * 4 * FLOATS));
    gl.drawElements(gl.TRIANGLES, n * 6, gl.UNSIGNED_SHORT, 0);
    drawn++;
  }

  /* ---------- Canvas 2D: the same wall, drawn once per image and held still ---------- */
  function drawStill() {
    var g = canvas.getContext("2d");
    if (!g) return;
    var n = buildWall(0), f = verts, a = current;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.fillStyle = "rgb(11,15,20)";
    g.fillRect(0, 0, OUT_W, OUT_H);
    for (var i = 0; i < n; i++) {
      var o = i * 4 * FLOATS, x0 = f[o], y0 = f[o + 1];                 // the near-left corner
      var ux = (f[o + FLOATS] - x0) / a.cellW, uy = (f[o + FLOATS + 1] - y0) / a.cellW;              // along the near edge
      var vx = -(f[o + 3 * FLOATS] - x0) / a.cellH, vy = -(f[o + 3 * FLOATS + 1] - y0) / a.cellH;    // from the far edge down to the near one
      g.setTransform(ux, uy, vx, vy, x0, y0);
      g.drawImage(a.image, f[o + 2] * a.width, f[o + 3 * FLOATS + 3] * a.height, (f[o + FLOATS + 2] - f[o + 2]) * a.width, (f[o + 3] - f[o + 3 * FLOATS + 3]) * a.height, 0, 0, a.cellW, a.cellH);
      g.fillStyle = "rgba(120,170,240,0.16)";
      g.fillRect(0, 0, a.cellW, a.cellH);
      g.fillStyle = "rgba(0,0,0," + Math.max(0, 1 - Math.min(f[o + 4], 1)).toFixed(3) + ")";
      g.fillRect(0, 0, a.cellW, a.cellH);
    }
    g.setTransform(1, 0, 0, 1, 0, 0);
    lastTiles = n;
    drawn++;
  }

  /* ---------- images ---------- */
  /* ready: the decoded images by rank, [1] the in-page preview and [2] the atlas. current and
     applied: what is on the wall. A rank is only ever applied over a lower one, so whichever
     is decoded first is right; and nothing is applied before a frame needs it, so when both
     are decoded by then (a fast connection) the wall uploads the atlas alone. */
  var ready = [null, null, null], current = null, applied = 0;
  function applyReady() {
    var rank = ready[2] ? 2 : ready[1] ? 1 : 0;
    if (rank <= applied) return;
    var layout = rank === 2 ? ATLAS : PREVIEW;
    applied = rank;
    current = { image: ready[rank], cols: layout.cols, cellW: layout.cellW, cellH: layout.cellH, width: layout.width, height: layout.height, pad: rank === 2 ? .5 : .25 };
    if (gl) upload(current.image); else drawStill();
  }
  function decoded(image, rank) { ready[rank] = image; if (!gl) applyReady(); }
  function decode(src, rank) {
    var img = new Image();
    if (img.decode) {
      /* decode() decodes off the main thread, so the wall does not stutter when an image arrives */
      img.src = src;
      img.decode().then(function () { decoded(img, rank); }, function () { console.warn("FACET intro: a tile image did not load (" + src.slice(0, 24) + "…)."); });
    } else {
      img.onload = function () { decoded(img, rank); };
      img.onerror = function () { console.warn("FACET intro: a tile image did not load (" + src.slice(0, 24) + "…)."); };
      img.src = src;
    }
  }

  /* ---------- lifecycle ---------- */
  var raf = null, running = false, t0 = 0, drawn = 0, autoLeave = null, held = 0;
  function start() {
    canvas.width = OUT_W;
    canvas.height = OUT_H;
    var live = true;
    try { live = setupGL(); }
    catch (e) {
      /* no usable WebGL (a blocked driver, a shader the driver rejects): hold the wall still
         instead, on a fresh canvas, since this one is bound to the failed context */
      console.warn("FACET intro: the wall will hold still (" + e.message + ").");
      gl = null;
      var fresh = canvas.cloneNode(false);
      canvas.parentNode.replaceChild(fresh, canvas);
      canvas = fresh;
      canvas.width = OUT_W; canvas.height = OUT_H;
      live = false;
    }
    t0 = performance.now();
    running = true;
    if (gl) {
      raf = requestAnimationFrame(frame);
      canvas.addEventListener("webglcontextlost", function (event) { event.preventDefault(); held = performance.now() - t0; running = false; });
      canvas.addEventListener("webglcontextrestored", function () { setupGL(); if (current) upload(current.image); t0 = performance.now() - held; running = true; raf = requestAnimationFrame(frame); });
    }
    autoLeave = window.setTimeout(leave, PLAY_MS);
    if (PREVIEW) decode(PREVIEW.src, 1);
    decode(ATLAS.src, 2);
    window.__intro = function () {           // for checks: how the wall is being drawn and from what
      return { renderer: gl ? "webgl" : "still", image: applied, frames: drawn, tiles: lastTiles, version: gl ? gl.getParameter(gl.VERSION) : null };
    };
  }
  var left = false;
  function leave() {
    if (left || !root.classList.contains("is-on")) return;
    left = true;
    if (autoLeave) { window.clearTimeout(autoLeave); autoLeave = null; }
    stop();
    home();                                 // the page may start its heavy work while the splash fades
    try { sessionStorage.setItem("facet-intro-seen", "1"); } catch (e) { /* storage blocked */ }
    root.classList.add("is-leaving");
    root.setAttribute("aria-hidden", "true");
    document.documentElement.style.overflow = "";
    window.removeEventListener("keydown", onKey);
    window.setTimeout(function () { root.classList.remove("is-on", "is-leaving"); root.style.display = "none"; }, 750);
  }
  function stop() {
    running = false;
    if (raf) { cancelAnimationFrame(raf); raf = null; }
  }
  function onKey(e) {
    /* Keyboard users get the same affordance as the button: Enter leaves.
       Esc is kept as the universal "dismiss" key. */
    if (e.key === "Enter" || e.key === "Escape") { e.preventDefault(); leave(); }
  }

  /* The page keeps its heavy work (charts, figures, formulas) off the main thread while the
     splash plays: FACET_WHEN_HOME runs a function at once when the splash is not playing,
     and otherwise as the splash leaves. */
  var pending = [];
  function home() { var list = pending; pending = []; for (var i = 0; i < list.length; i++) list[i](); }

  /* Entering is deliberate: only the Enter button (or Enter / Esc on the
     keyboard) leaves the splash. Clicking elsewhere, scrolling or swiping does
     not, so the wall is never dismissed by accident. */
  btn.addEventListener("click", leave);
  window.addEventListener("keydown", onKey);

  if (seen || reduceMotion) {
    root.remove();
    window.FACET_WHEN_HOME = function (fn) { fn(); };
    return;
  }
  root.classList.add("is-on");
  root.removeAttribute("aria-hidden");       // the markup hides it; while it is shown, its Enter button must be reachable
  document.documentElement.style.overflow = "hidden";
  window.FACET_WHEN_HOME = function (fn) { pending.push(fn); };
  start();
})();
