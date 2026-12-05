/* FACET homepage — opening splash.
   A wall of tiles flows like a sheet of glass. Every tile is one annotation product of a
   released robot episode (depth, surface normals, edges, optical flow, instance tracks,
   DINOv2 and CLIP codes, the end-effector trace) or its source RGB, and no two of them show
   the same picture: tools/make_intro_tiles.py builds the atlas with one cell for every tile
   of the wall, as large as that tile is on screen, and assets/intro/tiles.json says which
   cell shows what.

   WebGL draws the whole wall in one call every frame, into a buffer of 1280 x 720 px (1920 x
   1080 where the display is wide enough to tell) that the canvas stretches to the display
   (object-fit: cover):
     * the wall lies on the floor and recedes toward a vanishing point, so tiles near the
       bottom are large and tiles at the top are small; it is the part of a wider grid that
       can come into view, since every tile carries a picture of its own,
     * a picture has about as many pixels as its tile has on the screen the wall is drawn for,
     so that the tiles near the camera, 250 px wide, are as sharp as the far ones,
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

   The splash is the first scene of the page, as the teaser scene of sagevla-a2 is, and is not
   played once and discarded. Its stage is sticky over a track 155 svh tall. The scroll dissolves
   the wall into the page: it blurs and grows a little, the page's white comes over it, and then
   the stage leaves with the end of its track as the page arrives under it. Scrolled back up, the
   wall is there again and flows on. One push of a wheel, a trackpad or a finger carries the
   visitor through the whole dissolve into the page, and a pull down at the top of the page glides
   back into the scene (the Enter button, Enter/Esc, PageDown/PageUp and arrow keys do the same);
   a visitor who stays on the wall is carried into the page after PLAY_MS. The page's heavy parts
   wait behind FACET_WHEN_HOME until the page has arrived, and then load when the part of the page
   that needs them approaches (see the loader in index.html). */
(function () {
  var root = document.getElementById("intro");
  var btn = root && root.querySelector(".intro-enter");
  var canvas = root && root.querySelector(".intro-canvas");
  var paper = root && root.querySelector(".intro-paper"), copy = root && root.querySelector(".intro-copy");
  if (!root || !btn || !canvas || !paper || !copy) return;

  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------- parameters (kept in one place so the look can be tuned) ---------- */
  /* The atlas and its layout: the numbers tools/make_intro_tiles.py writes. The atlas is laid out
     like the wall, a row of cells for a row of tiles, and a cell is as large as its tiles are on
     screen when the wall is drawn at its largest (MAX_SCALE): `rows` says, for every row of the
     grid, how many cells it has and how large they are, as "12:240x208"; 0 for a row the wall
     does not have. */
  var ATLAS = { src: "assets/intro/tiles.jpg?v=20261204-1138", width: 2880, height: 1388, rows: "12:16x8 12:240x208 14:192x144 14:176x112 16:160x96 16:144x80 18:128x64 20:128x56 20:112x48 22:112x44 22:96x40 24:96x36 26:80x28 26:80x28 28:80x24 28:80x24 30:64x20 30:64x20 32:64x20 34:56x16 34:56x16 36:52x16 36:52x12 38:48x12 40:48x12 40:44x12 42:36x8 42:36x8 44:32x8 44:32x8 46:32x8 48:32x8 48:28x8 50:28x8 50:28x8 52:28x8 52:28x8 54:28x8 56:28x8 56:24x8 58:24x8 58:24x8 60:24x8 62:24x8 62:24x8 64:24x8 64:24x8 66:24x8 66:20x8 68:20x8" };
  /* the in-page copy of the atlas (tiles-preview.js): a data URL that brings its own layout.
     null when that file is missing, and then the wall waits for the atlas alone */
  var PREVIEW = window.FACET_INTRO_PREVIEW || null;
  /* `near` rows lie between the camera and y = 0. Without them the screen's bottom edge is
     bare whenever the wave lifts the nearest row. */
  var WALL = { cols: 72, rows: 50, near: 2, tileW: 0.5, tileH: 0.39 };
  var LIFT = 1.1;                            // how far the wave can raise or lower a tile's corner, in world units
  var CAM = { dist: 1.2, height: 2.6, pitch: 0.62, focal: 700 };
  /* The wall is drawn into a buffer of 1280 x 720 px at scale 1, and the canvas stretches it to
     the display. A display 2000 px wide enlarges that 1.56 times, which shows; so where the
     display is wide enough to tell, the buffer goes up to 1920 x 1080 (MAX_SCALE), and should
     the wall then not keep up, it falls back to scale 1 (frame). */
  var BASE_W = 1280, BASE_H = 720, MAX_SCALE = 1.5;
  var SCALE = bufferScale();
  var OUT_W = Math.round(BASE_W * SCALE), OUT_H = Math.round(BASE_H * SCALE), FOCAL = CAM.focal * SCALE;
  function bufferScale() {
    /* From the display's width in device pixels, in steps of a quarter. A portrait display (a
       phone) shows a narrow strip of the buffer and keeps scale 1. */
    var shown = Math.max(window.innerWidth || BASE_W, BASE_W) * (window.devicePixelRatio || 1);
    return Math.max(1, Math.min(MAX_SCALE, Math.round(shown / BASE_W * 4) / 4));
  }
  var PLAY_MS = 15000;                      // a visitor who stays on the wall is carried into the page after this long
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
  function powerOfTwo(n) { return n > 0 && (n & (n - 1)) === 0; }

  /* ---------- the tiles ---------- */
  /* The grid is wider than the view, and the wall is only the part of it that can be seen: a tile
     that no wave can bring into the buffer never exists (a display shows a part of the buffer,
     never more), and every tile that does exist has a picture of its own. Which tiles those are
     follows from the geometry alone and is worked out here once, row by row. */
  function wallRows() {
    /* For one row, the first and the last column that can come into view. A tile is at its
       smallest on screen, and at its highest and its lowest, at an end of the range of lifts the
       wave can give it, so the two ends are all that need looking at. */
    var rows = [], count = 0;
    for (var r = 0; r < WALL.rows; r++) {
      var cy = (r - WALL.near) * WALL.tileH + WALL.tileH / 2;
      var smallest = Infinity, top = Infinity, bottom = -Infinity, seen = false;
      for (var end = -1; end <= 1; end += 2) {
        var pz = end * LIFT - CAM.height;
        for (var i = 0; i < 4; i += 3) {                     // the tile's two edges that lie in depth
          var wy = cy + (CORNER_Y[i] - .5) * 0.92 * WALL.tileH + CAM.dist, forward = wy * COS_P - pz * SIN_P;
          if (forward <= 0.2 || forward > 40) continue;     // as in buildWall: such a corner is never drawn
          seen = true;
          smallest = Math.min(smallest, FOCAL / forward);
          var sy = OUT_H / 2 - (wy * SIN_P + pz * COS_P) * FOCAL / forward;
          top = Math.min(top, sy);
          bottom = Math.max(bottom, sy);
        }
      }
      if (!seen || bottom < 0 || top > OUT_H) { rows.push(null); continue; }
      var span = OUT_W / 2 / smallest / WALL.tileW + 0.46;  // how far from the centre, in columns, a tile can be seen
      var middle = WALL.cols / 2 - 0.5;
      var first = Math.max(0, Math.ceil(middle - span)), last = Math.min(WALL.cols - 1, Math.floor(middle + span));
      rows.push({ first: first, last: last, k: count });
      count += last - first + 1;
    }
    return { rows: rows, count: count };
  }
  var COS_P = Math.cos(CAM.pitch), SIN_P = Math.sin(CAM.pitch);
  var CORNER_X = [0, 1, 1, 0], CORNER_Y = [1, 1, 0, 0];   // corners far-left, far-right, near-right, near-left
  var TRIANGLE = [0, 1, 2, 0, 2, 3];
  var PX = [0, 0, 0, 0], PY = [0, 0, 0, 0];               // scratch: one tile's projected corners
  var WALL_ROWS = wallRows(), TILES = WALL_ROWS.count, FLOATS = 8;   // per vertex: x, y, u, v, light, width, edge x, edge y
  /* ATLAS.rows read in: for every row of the grid, its cells' number, size and place in the atlas */
  var ATLAS_ROWS = (function () {
    var rows = [], y = 0;
    ATLAS.rows.split(" ").forEach(function (item) {
      var head = item.split(":"), size = (head[1] || "0x0").split("x");
      rows.push({ count: +head[0], w: +size[0], h: +size[1], y: y });
      y += +size[1];
    });
    return rows;
  })();
  (function checkAtlas() {
    /* A cell is found by its tile's place in its row, so the atlas has to have the wall's rows */
    for (var r = 0; r < WALL.rows; r++) {
      var range = WALL_ROWS.rows[r], cell = ATLAS_ROWS[r];
      if ((range ? range.last - range.first + 1 : 0) !== (cell ? cell.count : 0)) {
        console.warn("FACET intro: the atlas was not built for this wall (row " + r + " differs); rebuild tools/make_intro_tiles.py.");
        return;
      }
    }
  })();
  var verts = new Float32Array(TILES * 4 * FLOATS);
  var indices = new Uint16Array(TILES * 6);
  var tiltX = new Float32Array(TILES), tiltY = new Float32Array(TILES), drawnCell = new Uint32Array(TILES), drawnTile = new Uint32Array(TILES);
  (function layoutTiles() {
    /* a slight tilt of every tile, fixed by its place on the wall, so the pattern is the same in
       every frame and every session */
    for (var r = 0; r < WALL.rows; r++) {
      var range = WALL_ROWS.rows[r];
      if (!range) continue;
      for (var c = range.first; c <= range.last; c++) {
        var k = range.k + c - range.first;
        var h = (c * 73856093 ^ r * 19349663 ^ c * r * 83492791) >>> 0;
        tiltX[k] = ((h & 1023) / 1023 - .5) * .07;
        tiltY[k] = (((h >>> 10) & 1023) / 1023 - .5) * .07;
        for (var i = 0; i < 6; i++) indices[k * 6 + i] = k * 4 + TRIANGLE[i];
      }
    }
  })();

  /* Projection is inlined in buildWall's hot loop. In words: camera space has y forward
     and z up; looking down by PITCH rotates the world UP about x, so
       forward = py*cos - pz*sin        up = py*sin + pz*cos
     and screen = camera-space * focal / forward. */
  var lastTiles = 0;
  function buildWall(t) {
    var tw = WALL.tileW, th = WALL.tileH, half = WALL.cols / 2, margin = 40 * SCALE;
    var f = verts, n = 0;
    for (var r = WALL.rows - 1; r >= 0; r--) {                  // far rows first: the painter's order, no sort needed
      var range = WALL_ROWS.rows[r];
      if (!range) continue;
      var cy = (r - WALL.near) * th + th / 2;
      for (var c = range.first; c <= range.last; c++) {
        var k = range.k + c - range.first, cx = (c - half + 0.5) * tw;
        var lift = wave(cx, cy, t) * 0.55 - CAM.height;
        slope(cx, cy, t);
        var gx = SX * 0.55 + tiltX[k], gy = SY * 0.55 + tiltY[k];
        var depth = 0, minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9, inView = true;
        for (var i = 0; i < 4; i++) {
          var dx = (CORNER_X[i] - .5) * 0.92 * tw, dy = (CORNER_Y[i] - .5) * 0.92 * th;   // the seam: 4 % of the tile on each side
          var wy = cy + dy + CAM.dist, pz = lift + gx * dx + gy * dy;
          var forward = wy * COS_P - pz * SIN_P;
          if (forward <= 0.2 || forward > 40) { inView = false; break; }
          var scale = FOCAL / forward, sx = OUT_W / 2 + (cx + dx) * scale, sy = OUT_H / 2 - (wy * SIN_P + pz * COS_P) * scale;
          PX[i] = sx; PY[i] = sy; depth += forward;
          if (sx < minX) minX = sx;
          if (sx > maxX) maxX = sx;
          if (sy < minY) minY = sy;
          if (sy > maxY) maxY = sy;
        }
        if (!inView || maxX < -margin || minX > OUT_W + margin || maxY < -margin || minY > OUT_H + margin) continue;

        /* lighting from the slope at the tile centre, a slow band of light travelling
           across the wall, and the dark that comes with distance */
        var nz = 1 / Math.sqrt(gx * gx + gy * gy + 1), dim = 1 - nz;
        var band = smoothstep(0.1, 1.0, Math.sin((minX + maxX) / 440 - t * 0.8));
        var fog = Math.max(0, 1 - (depth * 0.25 - 12) / 28);
        var light = (0.60 + 0.30 * nz + dim * Math.sqrt(dim) + band * 0.28) * (0.22 + 0.78 * fog);
        var tileWidth = (Math.abs(PX[1] - PX[0]) + Math.abs(PX[2] - PX[3])) / 2;

        var u0 = U0[k], u1 = U1[k], v0 = V0[k], v1 = V1[k];   // where the tile's picture is on the image (placeCells)
        for (i = 0; i < 4; i++) {
          var o = (n * 4 + i) * FLOATS;
          f[o] = PX[i]; f[o + 1] = PY[i];
          f[o + 2] = CORNER_X[i] ? u1 : u0;
          f[o + 3] = CORNER_Y[i] ? v0 : v1;                // the edge away from the camera shows the top of the picture, so that it stands upright for the viewer
          f[o + 4] = light; f[o + 5] = tileWidth / SCALE; f[o + 6] = CORNER_X[i]; f[o + 7] = CORNER_Y[i];   // the width as at scale 1, which the shader's thresholds are in
        }
        drawnCell[n] = k < CELLS ? k : k % CELLS;              // the cell shown (the preview's is the tile's number in its grid)
        drawnTile[n] = k;
        n++;
      }
    }
    lastTiles = n;
    return n;
  }

  /* ---------- WebGL: the wall in one call per frame ---------- */
  var gl = null, isWebGL2 = false, uniform = {}, vertexBuffer = null, indexBuffer = null, texture = null;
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
    isWebGL2 = typeof WebGL2RenderingContext !== "undefined" && gl instanceof WebGL2RenderingContext;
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
    /* Mipmaps keep the small far tiles from shimmering, but WebGL 1 only allows them on
       power-of-two sizes, and the atlas's size follows the number of tiles, so it is not one:
       there it filters linearly. */
    var mipmaps = isWebGL2 || (powerOfTwo(image.width) && powerOfTwo(image.height));
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, mipmaps ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
    if (mipmaps) gl.generateMipmap(gl.TEXTURE_2D);
  }
  function setScale(scale) {
    SCALE = scale;
    OUT_W = Math.round(BASE_W * scale); OUT_H = Math.round(BASE_H * scale); FOCAL = CAM.focal * scale;
    canvas.width = OUT_W; canvas.height = OUT_H;
    gl.viewport(0, 0, OUT_W, OUT_H);
    gl.uniform2f(uniform.u_out, OUT_W, OUT_H);
  }
  var lastNow = 0, framesSeen = 0, timeIn = 0;
  function frame(now) {
    if (!running) return;
    raf = requestAnimationFrame(frame);                    // asked for first, so a failing frame cannot stop the wall
    applyReady();
    if (!current) return;                                  // nothing photographic to draw yet
    /* Frames 15 to 45 (the first ones pay for the shader and the uploads) that take 27 ms or more
       on average mean the wall cannot keep up at this scale (a weak GPU, software rendering), and
       from then on it is drawn at scale 1, which has 2.25 times fewer pixels. */
    if (lastNow && framesSeen >= 15) timeIn += now - lastNow;
    lastNow = now;
    if (++framesSeen === 45 && SCALE > 1 && timeIn / 30 >= 27) setScale(1);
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
    var n = buildWall(0), f = verts, image = current;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.fillStyle = "rgb(11,15,20)";
    g.fillRect(0, 0, OUT_W, OUT_H);
    for (var i = 0; i < n; i++) {
      var k = drawnTile[i], o = i * 4 * FLOATS, x0 = f[o], y0 = f[o + 1];                 // the far-left corner
      var sx = U0[k] * image.width, sy = V0[k] * image.height, sw = (U1[k] - U0[k]) * image.width, sh = (V1[k] - V0[k]) * image.height;
      var ux = (f[o + FLOATS] - x0) / sw, uy = (f[o + FLOATS + 1] - y0) / sw;              // per pixel of the picture, along the edge away from the camera
      var vx = (f[o + 3 * FLOATS] - x0) / sh, vy = (f[o + 3 * FLOATS + 1] - y0) / sh;    // per pixel of the picture, from that edge down to the near one
      g.setTransform(ux, uy, vx, vy, x0, y0);
      g.drawImage(image, sx, sy, sw, sh, 0, 0, sw, sh);
      g.fillStyle = "rgba(120,170,240,0.16)";
      g.fillRect(0, 0, sw, sh);
      g.fillStyle = "rgba(0,0,0," + Math.max(0, 1 - Math.min(f[o + 4], 1)).toFixed(3) + ")";
      g.fillRect(0, 0, sw, sh);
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
  /* For every tile, the corners of its picture in the image on the wall, in the image's own
     coordinates (0 .. 1). The atlas gives a row of the wall a row of cells, each as large as its
     tiles are on screen (ATLAS.rows); the preview's cells are all of a size, in a grid. */
  var U0 = new Float32Array(TILES), V0 = new Float32Array(TILES), U1 = new Float32Array(TILES), V1 = new Float32Array(TILES), CELLS = TILES;
  function placeCells(rank) {
    var grid = rank !== 2, layout = grid ? PREVIEW : ATLAS, pad = grid ? .25 : .5;
    CELLS = grid ? (layout.cells || Math.round(layout.cols * layout.height / layout.cellH)) : TILES;
    for (var r = 0; r < WALL.rows; r++) {
      var range = WALL_ROWS.rows[r];
      if (!range) continue;
      for (var c = range.first; c <= range.last; c++) {
        var k = range.k + c - range.first, x, y, w, h;
        if (grid) {                                       // the tile's number, in a grid of equal cells
          var cell = k < CELLS ? k : k % CELLS, column = cell % layout.cols;
          x = column * layout.cellW; y = (cell - column) / layout.cols * layout.cellH; w = layout.cellW; h = layout.cellH;
        } else {                                          // the tile's place in its row
          var row = ATLAS_ROWS[r];
          x = (c - range.first) * row.w; y = row.y; w = row.w; h = row.h;
        }
        U0[k] = (x + pad) / layout.width; U1[k] = (x + w - pad) / layout.width;
        V0[k] = (y + pad) / layout.height; V1[k] = (y + h - pad) / layout.height;
      }
    }
  }
  function applyReady() {
    var rank = ready[2] ? 2 : ready[1] ? 1 : 0;
    if (rank <= applied) return;
    applied = rank;
    current = ready[rank];
    placeCells(rank);
    if (gl) upload(current); else drawStill();
  }
  function decoded(image, rank) { ready[rank] = image; if (!gl) applyReady(); }
  function decode(src, rank) {
    var img = new Image();
    function failed() { console.warn("FACET intro: a tile image did not load (" + src.slice(0, 24) + "…)."); }
    function loaded() {
      /* An ImageBitmap goes onto the texture without a copy on the main thread: the atlas (1408 x
         1080 px) cost the main thread 50 ms as an image element and 15 as a bitmap. The element's
         own decode() ran off the main thread already; without ImageBitmap the element goes up itself. */
      if (!window.createImageBitmap) { decoded(img, rank); return; }
      createImageBitmap(img).then(function (bitmap) { decoded(bitmap, rank); }, function () { decoded(img, rank); });
    }
    if (img.decode) {
      img.src = src;
      img.decode().then(loaded, failed);
    } else {
      img.onload = loaded;
      img.onerror = failed;
      img.src = src;
    }
  }

  /* ---------- lifecycle ---------- */
  var raf = null, running = false, t0 = 0, drawn = 0, idle = null, held = 0;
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
      canvas.addEventListener("webglcontextlost", function (event) { event.preventDefault(); if (running) held = performance.now() - t0; running = false; });
      canvas.addEventListener("webglcontextrestored", function () { setupGL(); if (current) upload(current); resume(); });
    }
    idle = window.setTimeout(autoEnter, PLAY_MS);  // a visitor who stays on the wall is carried into the page by itself
    if (PREVIEW) decode(PREVIEW.src, 1);
    decode(ATLAS.src, 2);
    window.__intro = function () {           // for checks: how the wall is being drawn and from what
      var shown = {}, repeated = 0;          // tiles on screen whose picture another tile on screen shows too
      for (var i = 0; i < lastTiles; i++) { if (shown[drawnCell[i]]) repeated++; shown[drawnCell[i]] = 1; }
      var rows = [];
      for (var r = 0; r < WALL.rows; r++) rows.push(WALL_ROWS.rows[r] ? WALL_ROWS.rows[r].last - WALL_ROWS.rows[r].first + 1 : 0);
      return { renderer: gl ? "webgl" : "still", image: applied, frames: drawn, tiles: lastTiles, wall: TILES, repeated: repeated, scale: SCALE, buffer: [canvas.width, canvas.height], rows: rows.join(","), version: gl ? gl.getParameter(gl.VERSION) : null, covered: covered, progress: +progress.toFixed(3), running: running };
    };
  }
  /* The wall's clock stops with it, so that it flows on from the same moment when the scroll
     brings it back. */
  function stop() {
    if (running) held = performance.now() - t0;
    running = false;
    if (raf) { cancelAnimationFrame(raf); raf = null; }
  }
  function resume() {
    if (running || !gl || covered) return;
    t0 = performance.now() - held;
    lastNow = 0;                            // the first frame back is not to count the pause as a slow one
    running = true;
    raf = requestAnimationFrame(frame);
  }
  /* One push of a wheel, a trackpad or a finger completes a transition in either direction: a
     push up at the scene glides into the page, and a pull down at the top of the page glides back
     into the scene. The push's leftover momentum is consumed, so each side lands at its top
     instead of scrolling past it. */
  var entering = false, returning = false, swallowUntil = 0, glideTimer = null;
  function beginEnter() {
    if (entering || returning || covered) return;
    entering = true;
    glideSafety();
    enter();
  }
  function beginReturn() {
    if (entering || returning) return;
    returning = true;
    glideSafety();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
  /* A glide that is interrupted (the scrollbar, an anchor jump) must not hold the gestures. */
  function glideSafety() {
    if (glideTimer) window.clearTimeout(glideTimer);
    glideTimer = window.setTimeout(function () {
      glideTimer = null;
      entering = false;
      returning = false;
    }, 3000);
  }
  /* Into the page: the scroll glides to where the page begins. The page's heavy parts (Plotly,
     charts, KaTeX) are not started here: parsing them blocks the main thread for seconds and
     would stall the glide itself. They start when the page has arrived (updateScene), with a
     fallback for a glide that never fires a scroll event. */
  function enter() {
    if (idle) { window.clearTimeout(idle); idle = null; }   // once the visitor enters, the page need not carry them in later
    window.scrollTo({ top: paperTop(), behavior: "smooth" });
    window.setTimeout(home, 2000);
  }
  /* A visitor who stays on the wall reaches the page by itself. The glide is skipped when the
     visitor has already scrolled into the scene (they are in charge then), and the page's heavy
     parts start either way. */
  function autoEnter() {
    idle = null;
    if (covered || progress > 0.02) { home(); return; }
    beginEnter();
  }

  /* The top of the page, plus a band just above it: the pull that crosses the page's top is
     still the same gesture, so it completes the return instead of leaving the wall half dissolved. */
  function atPageTop() {
    var y = window.pageYOffset || 0, top = paperTop();
    return y >= top - 160 && y <= top + 2;
  }

  /* ---------- the gestures: one push completes the transition ---------- */
  var touchY = null, gesturesArmed = false;
  function onWheel(e) {
    if (e.ctrlKey || e.metaKey) return;             // pinch-zoom, not a push
    if (entering || returning) { e.preventDefault(); return; }   // a glide owns the scroll; its momentum must not disturb it
    if (performance.now() < swallowUntil) { e.preventDefault(); return; }
    if (e.deltaY > 0) {                             // pushing up asks for the page
      if (covered) return;                          // the page scrolls normally
      e.preventDefault();
      beginEnter();
    } else if (e.deltaY < 0 && atPageTop()) {       // pulling down at the page's top asks for the scene
      e.preventDefault();
      beginReturn();
    }
  }
  function onTouchStart(e) { touchY = e.touches.length === 1 ? e.touches[0].clientY : null; }
  function onTouchMove(e) {
    if (entering || returning || performance.now() < swallowUntil) { e.preventDefault(); return; }
    if (touchY === null || e.touches.length !== 1) return;
    var dy = e.touches[0].clientY - touchY;         // > 0: the finger moves down
    if (dy < -10) {                                 // pushing up asks for the page
      if (covered) return;                          // the page scrolls normally
      e.preventDefault();
      beginEnter();
    } else if (dy > 10 && atPageTop()) {            // pulling down at the page's top asks for the scene
      e.preventDefault();
      beginReturn();
    }
  }
  function onTouchEnd() { touchY = null; }
  function onNavKey(e) {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (entering || returning) {
      if (/^(PageDown|PageUp|ArrowDown|ArrowUp| |Home)$/.test(e.key)) e.preventDefault();
      return;
    }
    if (e.key === "PageDown" || e.key === "ArrowDown" || e.key === " ") {   // the same push, on the keyboard
      if (covered) return;
      e.preventDefault();
      beginEnter();
    } else if ((e.key === "PageUp" || e.key === "ArrowUp" || e.key === "Home") && atPageTop()) {
      e.preventDefault();
      beginReturn();
    }
  }
  function armGestures() {
    if (gesturesArmed) return;
    gesturesArmed = true;
    window.addEventListener("wheel", onWheel, { passive: false });
    window.addEventListener("touchstart", onTouchStart, { passive: true });
    window.addEventListener("touchmove", onTouchMove, { passive: false });
    window.addEventListener("touchend", onTouchEnd, { passive: true });
    window.addEventListener("keydown", onNavKey);
  }
  function disarmGestures() {
    if (!gesturesArmed) return;
    gesturesArmed = false;
    window.removeEventListener("wheel", onWheel);
    window.removeEventListener("touchstart", onTouchStart);
    window.removeEventListener("touchmove", onTouchMove);
    window.removeEventListener("touchend", onTouchEnd);
    window.removeEventListener("keydown", onNavKey);
  }
  function onKey(e) {
    /* Keyboard users get the same affordance as the button: Enter goes into the page, and Esc is
       kept as the other key that does. Once the page has covered the wall, keys are the page's. */
    if (covered || (e.key !== "Enter" && e.key !== "Escape")) return;
    e.preventDefault();
    beginEnter();
  }

  /* The page keeps its heavy work (charts, figures, formulas) off the main thread while the wall
     is on screen: FACET_WHEN_HOME runs a function at once when there is no splash, and otherwise
     once the page has arrived (starting it earlier would stall the scroll that brings it in),
     or after PLAY_MS. */
  var pending = [], homed = false;
  function home() {
    if (homed) return;
    homed = true;
    if (idle) { window.clearTimeout(idle); idle = null; }
    var list = pending; pending = [];
    for (var i = 0; i < list.length; i++) list[i]();
  }

  /* ---------- the scene: the scroll dissolves the wall into the page ---------- */
  var covered = false, progress = 0, sceneQueued = false;
  function paperTop() {
    /* the page begins where the scene's track ends */
    return root.offsetTop + root.offsetHeight;
  }
  function updateScene() {
    sceneQueued = false;
    var top = paperTop(), y = window.pageYOffset || 0;
    if (top <= 0) return;                   // the scene is not laid out
    progress = Math.min(1.2, Math.max(0, y / top));
    var p = progress;
    var blur = smoothstep(0.03, 0.50, p) * 14;             // the wall softens and grows a little while the page's white comes over it
    var scale = 1 + smoothstep(0, 0.60, p) * 0.05;
    var veil = smoothstep(0.05, 0.55, p);
    var shown = 1 - smoothstep(0.02, 0.22, p);             // the headline and the button go first
    canvas.style.transform = scale > 1.0005 ? "scale(" + scale.toFixed(4) + ")" : "";
    canvas.style.filter = blur > 0.15 ? "blur(" + blur.toFixed(2) + "px)" : "";
    paper.style.opacity = veil.toFixed(3);
    copy.style.opacity = shown.toFixed(3);
    root.classList.toggle("is-faded", shown < 0.999);     // faded, the copy must not take clicks
    /* while the scene is on screen, the page's fixed section rail stays hidden (see style.css) */
    document.documentElement.classList.toggle("is-intro-scene", p < 1);
    if (p >= 1) home();                                    // the page has arrived: it may start its heavy work
    var nowCovered = y >= top;                             // the stage's bottom edge has left the screen (Enter lands exactly here)
    if (nowCovered !== covered) {
      covered = nowCovered;
      root.classList.toggle("is-covered", covered);
      if (covered) {
        stop();
        entering = false;
        swallowUntil = performance.now() + 450; // what is left of the push's momentum, not a scroll of the page
      } else {
        resume();
      }
    }
    if (returning && y <= 0) {                  // the pull has brought the scene back
      returning = false;
      swallowUntil = performance.now() + 450;
    }
    /* The scene takes the gestures, and so does the top of the page (where a pull returns to
       the scene); deeper in the page the browser owns the wheel. */
    if (!covered || y <= top + 300) armGestures(); else disarmGestures();
  }
  function queueScene() {
    if (sceneQueued) return;
    sceneQueued = true;
    requestAnimationFrame(updateScene);    // one update per frame at most, however fast the scroll events come
  }
  window.addEventListener("scroll", queueScene, { passive: true });
  window.addEventListener("resize", queueScene, { passive: true });
  window.addEventListener("load", queueScene);
  document.addEventListener("DOMContentLoaded", queueScene);

  btn.addEventListener("click", beginEnter);
  window.addEventListener("keydown", onKey);

  if (reduceMotion) {
    root.remove();
    window.FACET_WHEN_HOME = function (fn) { fn(); };
    return;
  }
  root.classList.add("is-on");
  root.removeAttribute("aria-hidden");       // the markup hides it; the scene is part of the page, and its Enter button must be reachable
  window.FACET_WHEN_HOME = function (fn) { if (homed) fn(); else pending.push(fn); };   // lazy work may ask after the page has arrived
  start();
  queueScene();
})();
