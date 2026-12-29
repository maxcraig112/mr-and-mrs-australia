// Flood-fill territory map: every pixel takes the colour of the nearer kind of store
// (Mr = blue, Mrs = pink, purple along the borders and around "both" stores), and its
// brightness falls off slowly with distance to the nearest store so the glow fills the map.
//
// Performance: the field never changes, so it is baked ONCE into a texture (a few strips per
// frame while the page loads). Each frame then only samples that texture, so panning and
// zooming cost almost nothing no matter how many stores there are.
// When the set of stores changes (filters), the new field is baked into a second texture while the
// current one stays on screen, then the two cross-fade, so the map never goes dark.

const GLOW = {
  blue: [0.247, 0.663, 1.0],   // #3fa9ff
  pink: [1.0, 0.31, 0.64],     // #ff4fa3
  fillRadius: 11000,           // metres: slow falloff so the fill reaches the outer suburbs
  dotRadius: 350,              // metres: small soft lift right at each store
  borderSoftness: 2.2,         // higher = crisper blue/pink borders, lower = wider purple blends
  fill: 0.36,                  // additive pass: overall brightness of the flood fill
  roadBoost: 4.0,              // multiply pass: deepens the land's own tint
  maxPerSide: 4096,
  bakeSize: 4096,              // field texture resolution (~1 km per texel over Australia, ~250-500 m over one state)
  bakeRowsPerFrame: 128,       // rows baked per frame while loading
  fadeMs: 350,                 // cross-fade between old and new field after a filter change
};

// Area covered by the glow (well beyond the stores so it never shows a hard edge).
// Each bake covers one area (see setStores): all the states by default, or just the one picked.
const GLOW_EXTENT = { W: 112.0, E: 154.6, N: -9.5, S: -44.2 };   // all of Australia + margin
const EARTH_CIRCUMFERENCE = 40075016.686;

function mercX(lon) { return (lon + 180) / 360; }
function mercY(lat) {
  const s = Math.sin((lat * Math.PI) / 180);
  return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI);
}

function compile(gl, type, src) {
  const sh = gl.createShader(type);
  gl.shaderSource(sh, src);
  gl.compileShader(sh);
  if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh));
  return sh;
}

function link(gl, vert, frag) {
  const prog = gl.createProgram();
  gl.attachShader(prog, compile(gl, gl.VERTEX_SHADER, vert));
  gl.attachShader(prog, compile(gl, gl.FRAGMENT_SHADER, frag));
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
  return prog;
}

// --- Bake pass: computes the field into the texture (runs once) ---------------------------
const BAKE_VERT = `#version 300 es
in vec2 a_clip;
void main() { gl_Position = vec4(a_clip, 0.0, 1.0); }`;

const BAKE_FRAG = `#version 300 es
precision highp float;
precision highp sampler2D;
uniform sampler2D u_pts;
uniform int u_nMr;
uniform int u_nMrs;
uniform vec2 u_radii;
uniform float u_soft;
uniform vec3 u_blue;
uniform vec3 u_pink;
uniform vec2 u_min;      // local metres at texel (0,0)
uniform vec2 u_max;      // local metres at texel (size,size)
uniform float u_size;
out vec4 fragColor;

float nearest(vec2 pos, int row, int n) {
  float d = 1e9;
  for (int i = 0; i < ${GLOW.maxPerSide}; i++) {
    if (i >= n) break;
    vec2 p = texelFetch(u_pts, ivec2(i, row), 0).xy;
    d = min(d, distance(p, pos));
  }
  return d;
}

void main() {
  vec2 pos = mix(u_min, u_max, gl_FragCoord.xy / u_size);
  float dB = u_nMr > 0 ? nearest(pos, 0, u_nMr) : 1e9;
  float dP = u_nMrs > 0 ? nearest(pos, 1, u_nMrs) : 1e9;
  // Territory hue: inverse-distance weights give a smooth blend across each border.
  float wB = pow(1.0 / (dB + 150.0), u_soft);
  float wP = pow(1.0 / (dP + 150.0), u_soft);
  vec3 hue = mix(u_blue, u_pink, wP / (wB + wP + 1e-30));
  float d = min(dB, dP);
  float i = 0.8 * exp(-d / u_radii.x) + 0.2 * exp(-d / u_radii.y);
  fragColor = vec4(hue * min(i, 1.0), 1.0);
}`;

// --- Draw pass: samples the baked texture on the map (runs every frame) -------------------
// The quad covers both textures' areas; each texture is looked up by its own area (mercator).
const DRAW_VERT = `#version 300 es
uniform mat4 u_matrix;
in vec2 a_merc;
out vec2 v_merc;
void main() {
  v_merc = a_merc;
  gl_Position = u_matrix * vec4(a_merc, 0.0, 1.0);
}`;

const DRAW_FRAG = `#version 300 es
precision highp float;   // highp: texture lookups are computed from mercator positions
uniform sampler2D u_field;
uniform sampler2D u_prev;
uniform float u_t;
uniform float u_strength;
uniform vec4 u_fieldArea;   // mercator x, y of the south-west corner, then of the north-east corner
uniform vec4 u_prevArea;
in vec2 v_merc;
out vec4 fragColor;
vec3 sampleIn(sampler2D tex, vec4 area) {
  vec2 uv = (v_merc - area.xy) / (area.zw - area.xy);
  if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) return vec3(0.0);
  return texture(tex, uv).rgb;
}
void main() {
  vec3 c = mix(sampleIn(u_prev, u_prevArea), sampleIn(u_field, u_fieldArea), u_t);
  if (c.r + c.g + c.b < 0.004) discard;
  fragColor = vec4(c * u_strength, 0.0);
}`;

function addGlowLayer(map, stores, beforeId) {
  const lat0 = -37.95, lon0 = 145.0;            // local origin (metres are measured from here)
  const ox = mercX(lon0), oy = mercY(lat0);
  const metresPerUnit = EARTH_CIRCUMFERENCE * Math.cos((lat0 * Math.PI) / 180);
  const toLocal = (lon, lat) => [(mercX(lon) - ox) * metresPerUnit, (mercY(lat) - oy) * metresPerUnit];

  let mrSide = [], mrsSide = [];
  function split(list) {
    mrSide = list.filter(s => s.kind !== 'mrs').slice(0, GLOW.maxPerSide);
    mrsSide = list.filter(s => s.kind !== 'mr').slice(0, GLOW.maxPerSide);
  }
  split(stores);

  // Texture row 0 = south edge, last row = north edge; columns run west -> east.
  const mercArea = ({ W, E, N, S }) => [mercX(W), mercY(S), mercX(E), mercY(N)];

  const layer = {
    id: 'glow',
    type: 'custom',
    renderingMode: '2d',

    onAdd(m, gl) {
      if (!(typeof WebGL2RenderingContext !== 'undefined' && gl instanceof WebGL2RenderingContext)) {
        console.warn('Glow layer needs WebGL2; showing dots only.');
        this.disabled = true;
        return;
      }
      this.map = m;
      this.size = Math.min(GLOW.bakeSize, gl.getParameter(gl.MAX_TEXTURE_SIZE));
      this.bakedRows = 0;

      this.bakeProg = link(gl, BAKE_VERT, BAKE_FRAG);
      this.drawProg = link(gl, DRAW_VERT, DRAW_FRAG);
      const loc = (prog, names) => Object.fromEntries(names.map(n => [n, gl.getUniformLocation(prog, n)]));
      this.bakeU = loc(this.bakeProg, ['u_pts', 'u_nMr', 'u_nMrs', 'u_radii', 'u_soft', 'u_blue', 'u_pink', 'u_min', 'u_max', 'u_size']);
      this.drawU = loc(this.drawProg, ['u_matrix', 'u_field', 'u_prev', 'u_t', 'u_strength', 'u_fieldArea', 'u_prevArea']);
      this.aClip = gl.getAttribLocation(this.bakeProg, 'a_clip');
      this.aMerc = gl.getAttribLocation(this.drawProg, 'a_merc');
      this.ext = [GLOW_EXTENT, GLOW_EXTENT];   // area of each field texture
      this.nextExtent = GLOW_EXTENT;

      // Full-screen quad for baking.
      this.clipBuf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, this.clipBuf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);

      // Map quad (mercator), refilled each frame to cover both textures' areas.
      this.mapBuf = gl.createBuffer();

      this.ptsTex = gl.createTexture();
      this.uploadPoints(gl);

      // Two field textures + framebuffers: one on screen ("front"), one being baked ("back").
      this.fieldTex = [];
      this.fbo = [];
      const prevFbo = gl.getParameter(gl.FRAMEBUFFER_BINDING);
      for (let k = 0; k < 2; k++) {
        const tex = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, tex);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, this.size, this.size, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
        const fbo = gl.createFramebuffer();
        gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
        gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT);
        this.fieldTex.push(tex);
        this.fbo.push(fbo);
      }
      gl.bindFramebuffer(gl.FRAMEBUFFER, prevFbo);
      this.front = 0;          // texture shown on the map
      this.back = 1;           // texture being baked
      this.fadeStart = 0;      // when the latest swap happened (performance.now())
    },

    // Store positions as a float texture: row 0 = Mr side, row 1 = Mrs side.
    uploadPoints(gl) {
      const width = Math.max(1, mrSide.length, mrsSide.length);
      const px = new Float32Array(width * 2 * 4);
      mrSide.forEach((s, i) => px.set(toLocal(s.lon, s.lat), i * 4));
      mrsSide.forEach((s, i) => px.set(toLocal(s.lon, s.lat), (width + i) * 4));
      gl.bindTexture(gl.TEXTURE_2D, this.ptsTex);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, width, 2, 0, gl.RGBA, gl.FLOAT, px);
    },

    // Bake a strip of the field per frame until it is complete.
    prerender(gl) {
      if (this.disabled || this.bakedRows >= this.size) return;
      if (this.pendingUpload) { this.uploadPoints(gl); this.pendingUpload = false; }
      if (this.bakedRows === 0) this.ext[this.back] = this.nextExtent;
      const prevFbo = gl.getParameter(gl.FRAMEBUFFER_BINDING);
      const prevViewport = gl.getParameter(gl.VIEWPORT);

      gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo[this.back]);
      gl.viewport(0, 0, this.size, this.size);
      if (this.bakedRows === 0) {             // fresh bake: wipe the previous field
        gl.disable(gl.SCISSOR_TEST);
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT);
      }
      gl.enable(gl.SCISSOR_TEST);
      const rows = Math.min(GLOW.bakeRowsPerFrame, this.size - this.bakedRows);
      gl.scissor(0, this.bakedRows, this.size, rows);
      gl.disable(gl.BLEND);
      gl.disable(gl.DEPTH_TEST);
      gl.disable(gl.STENCIL_TEST);

      gl.useProgram(this.bakeProg);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, this.ptsTex);
      const u = this.bakeU;
      gl.uniform1i(u.u_pts, 0);
      gl.uniform1i(u.u_nMr, mrSide.length);
      gl.uniform1i(u.u_nMrs, mrsSide.length);
      gl.uniform2f(u.u_radii, GLOW.fillRadius, GLOW.dotRadius);
      gl.uniform1f(u.u_soft, GLOW.borderSoftness);
      gl.uniform3fv(u.u_blue, GLOW.blue);
      gl.uniform3fv(u.u_pink, GLOW.pink);
      const { W, E, N, S } = this.ext[this.back];
      gl.uniform2fv(u.u_min, toLocal(W, S));
      gl.uniform2fv(u.u_max, toLocal(E, N));
      gl.uniform1f(u.u_size, this.size);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.clipBuf);
      gl.enableVertexAttribArray(this.aClip);
      gl.vertexAttribPointer(this.aClip, 2, gl.FLOAT, false, 0, 0);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.disableVertexAttribArray(this.aClip);

      gl.disable(gl.SCISSOR_TEST);
      gl.bindFramebuffer(gl.FRAMEBUFFER, prevFbo);
      gl.viewport(prevViewport[0], prevViewport[1], prevViewport[2], prevViewport[3]);

      this.bakedRows += rows;
      if (this.bakedRows >= this.size) {
        // Swap: the freshly baked field goes on screen and fades in over the old one.
        [this.front, this.back] = [this.back, this.front];
        this.fadeStart = performance.now();
        window.glowReady = true;
        window.glowSwapAt = this.fadeStart;
        const cb = this.onSwap;
        this.onSwap = null;
        if (cb) cb();                       // e.g. start the dots' fade at the same moment
      }
      this.map.triggerRepaint();
    },

    render(gl, matrix) {
      if (this.disabled || !this.fadeStart) return;   // nothing baked yet
      const t = Math.min(1, (performance.now() - this.fadeStart) / GLOW.fadeMs);
      gl.useProgram(this.drawProg);
      gl.uniformMatrix4fv(this.drawU.u_matrix, false, matrix);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, this.fieldTex[this.front]);
      gl.uniform1i(this.drawU.u_field, 0);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, this.fieldTex[this.back]);
      gl.uniform1i(this.drawU.u_prev, 1);
      gl.uniform1f(this.drawU.u_t, t);
      const fieldArea = mercArea(this.ext[this.front]), prevArea = mercArea(this.ext[this.back]);
      gl.uniform4fv(this.drawU.u_fieldArea, fieldArea);
      gl.uniform4fv(this.drawU.u_prevArea, prevArea);
      gl.activeTexture(gl.TEXTURE0);
      if (t < 1) this.map.triggerRepaint();

      // mercator y grows southward: [1] is the south edge, [3] the north edge.
      const x0 = Math.min(fieldArea[0], prevArea[0]), x1 = Math.max(fieldArea[2], prevArea[2]);
      const yS = Math.max(fieldArea[1], prevArea[1]), yN = Math.min(fieldArea[3], prevArea[3]);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.mapBuf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([x0, yN, x1, yN, x0, yS, x1, yS]), gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(this.aMerc);
      gl.vertexAttribPointer(this.aMerc, 2, gl.FLOAT, false, 0, 0);

      gl.disable(gl.DEPTH_TEST);
      gl.disable(gl.STENCIL_TEST);
      gl.enable(gl.BLEND);
      // Pass 1 — multiply-add: result = dst * (1 + glow). Dark ground stays dark.
      gl.blendFunc(gl.DST_COLOR, gl.ONE);
      gl.uniform1f(this.drawU.u_strength, GLOW.roadBoost);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      // Pass 2 — additive flood fill so every point on the map carries the gradient.
      gl.blendFunc(gl.ONE, gl.ONE);
      gl.uniform1f(this.drawU.u_strength, GLOW.fill);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);

      gl.disableVertexAttribArray(this.aMerc);
    },
  };
  map.addLayer(layer, beforeId);

  return {
    // Re-bake the glow for a different set of stores (e.g. only cafés), over `extent`
    // ({ W, E, N, S }; default: every state). onSwap runs when the new glow starts fading in
    // (immediately if there is no glow).
    setStores(list, onSwap, extent) {
      split(list);
      layer.nextExtent = extent || GLOW_EXTENT;
      if (layer.disabled || !layer.size) { if (onSwap) onSwap(); return; }
      layer.onSwap = onSwap || null;
      layer.pendingUpload = true;
      layer.bakedRows = 0;
      // The old field stays on screen untouched while the new one bakes into the back texture.
      if (layer.fadeStart) layer.fadeStart = performance.now() - GLOW.fadeMs;
      window.glowReady = false;
      map.triggerRepaint();
    },
  };
}
