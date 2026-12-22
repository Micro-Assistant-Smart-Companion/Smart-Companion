/* Smart Companion: silk background (plain WebGL, no library, no build step).
   Navy base, cyan and burgundy glossy ribbons. Use:
     <script src="silk-bg.js"></script>      (before </body>)
   It adds a fixed canvas behind everything. Respects "reduce motion", pauses when the tab is hidden,
   and falls back to a plain CSS gradient when WebGL is not available. */
(function () {
  'use strict';
  /* load modern.css by itself (same folder), so one script line is enough */
  try {
    var me = document.currentScript, base = me && me.src ? me.src.replace(/silk-bg\.js(\?.*)?$/, '') : '';
    if (!document.querySelector('link[href*="modern.css"]')) {
      var lk = document.createElement('link'); lk.rel = 'stylesheet'; lk.href = base + 'modern.css';
      document.head.appendChild(lk);
    }
    if (!window.__pfIcons && !document.querySelector('script[src*="pf-icons.js"]')) {   // colourful icons instead of emojis
      var ic = document.createElement('script'); ic.src = base + 'pf-icons.js'; document.head.appendChild(ic);
    }
  } catch (e) {}
  var KEY = 'companion_silk';            // localStorage: 'off' turns the effect off (Settings can set this)
  var cv = document.createElement('canvas');
  cv.id = 'silkBg'; cv.setAttribute('aria-hidden', 'true');
  cv.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;z-index:0;pointer-events:none;display:block';
  var FALLBACK = 'radial-gradient(ellipse 55% 50% at 90% 90%,rgba(176,32,86,.5),transparent 70%),#050508';
  function fallback() { document.documentElement.style.setProperty('--silk-fallback', FALLBACK); document.body.style.backgroundImage = FALLBACK; }

  var off = false; try { off = localStorage.getItem(KEY) === 'off'; } catch (e) {}
  if (off) { fallback(); return; }

  var gl = cv.getContext('webgl', { antialias: false, alpha: false, powerPreference: 'low-power' });
  if (!gl) { fallback(); return; }

  var VS = 'attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}';
  var FS = [
'precision highp float;',
'uniform vec2 uRes; uniform float uTime;',
'float field(vec2 p, float t){',
'  vec2 q = p;',
'  for (int i = 0; i < 4; i++){',
'    float k = float(i);',
'    q += 0.6 * vec2(sin(q.y*1.6 + t*0.22 + k*1.3), cos(q.x*1.4 - t*0.20 + k*2.1));',
'  }',
'  return 0.5 + 0.5*sin(q.x*1.25 + q.y*0.85) + 0.30*sin(q.x*2.2 - q.y*1.3 + t*0.18);',
'}',
'void main(){',
'  vec2 uv = gl_FragCoord.xy / uRes;',
'  vec2 p = (uv*2.0 - 1.0); p.x *= uRes.x/uRes.y; p *= 2.3;',
'  float t = uTime;',
'  float h = field(p, t);',
'  float e = 0.012;',
'  float hx = field(p + vec2(e,0.), t) - h;',
'  float hy = field(p + vec2(0.,e), t) - h;',
'  vec3 n = normalize(vec3(-hx/e*0.5, -hy/e*0.5, 1.0));',
'  vec3 L = normalize(vec3(-0.45, 0.55, 0.70));',
'  float diff = clamp(dot(n, L), 0.0, 1.0);',
'  vec3 R = reflect(-L, n);',
'  float spec = pow(clamp(R.z, 0.0, 1.0), 90.0);',
'  float rim  = pow(1.0 - clamp(n.z, 0.0, 1.0), 2.0);',
'  vec3 navy = vec3(0.004, 0.004, 0.008);',
'  vec3 deep = vec3(0.020, 0.020, 0.030);',
'  vec3 cyan = vec3(0.115, 0.115, 0.150);',
'  vec3 burg = vec3(0.640, 0.115, 0.340);',
'  vec3 burgD= vec3(0.260, 0.040, 0.140);',
'  float side = smoothstep(-0.55, 0.30, uv.x*1.5 - uv.y*0.9 - 0.15 + 0.22*sin(h*5.0));',
'  vec3 ribbon = mix(mix(deep, cyan, smoothstep(0.25, 0.95, h)), mix(burgD, burg, smoothstep(0.25, 0.95, h)), side);',
'  float band = smoothstep(0.34, 0.50, h);',
'  vec3 col = mix(navy, ribbon, band);',
'  col *= 0.30 + 1.05*diff;',
'  col += spec * mix(vec3(0.82,0.84,0.95), vec3(1.0,0.74,0.86), side) * 0.85;',
'  col += rim * 0.05 * mix(vec3(0.5,0.5,0.6), burg, side);',
'  float c = length((uv - vec2(0.5, 0.52)) * vec2(1.05, 1.25));',
'  col *= mix(0.36, 1.0, smoothstep(0.12, 0.85, c));',
'  col *= 0.82;',
'  gl_FragColor = vec4(col, 1.0);',
'}'].join('\n');

  function sh(type, src) { var s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return gl.getShaderParameter(s, gl.COMPILE_STATUS) ? s : null; }
  var vs = sh(gl.VERTEX_SHADER, VS), fs = sh(gl.FRAGMENT_SHADER, FS);
  if (!vs || !fs) { fallback(); return; }
  var pr = gl.createProgram(); gl.attachShader(pr, vs); gl.attachShader(pr, fs); gl.linkProgram(pr);
  if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) { fallback(); return; }
  gl.useProgram(pr);
  var buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 1,-1, -1,1, 1,1]), gl.STATIC_DRAW);
  var loc = gl.getAttribLocation(pr, 'p'); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  var uRes = gl.getUniformLocation(pr, 'uRes'), uTime = gl.getUniformLocation(pr, 'uTime');

  var SCALE = 0.6;                       // render at 60% size, the blur hides it and phones stay cool
  function resize() {
    var w = Math.max(2, Math.floor(window.innerWidth * SCALE)), h = Math.max(2, Math.floor(window.innerHeight * SCALE));
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; gl.viewport(0, 0, w, h); }
  }
  function draw(t) { resize(); gl.uniform2f(uRes, cv.width, cv.height); gl.uniform1f(uTime, t); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); }

  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var start = performance.now(), raf = 0, last = 0;
  function loop(now) {
    raf = requestAnimationFrame(loop);
    if (now - last < 33) return;         // about 30 frames a second is plenty
    last = now; draw((now - start) / 1000 + 14);
  }
  function run() { if (!raf && !reduce) raf = requestAnimationFrame(loop); }
  function stop() { if (raf) { cancelAnimationFrame(raf); raf = 0; } }

  function mount() {
    document.body.insertBefore(cv, document.body.firstChild);
    document.body.style.background = '#050508';
    draw(14);
    run();
  }
  if (document.body) mount(); else document.addEventListener('DOMContentLoaded', mount);
  document.addEventListener('visibilitychange', function () { document.hidden ? stop() : run(); });
  window.addEventListener('resize', function () { draw((performance.now() - start) / 1000 + 14); });
  cv.addEventListener('webglcontextlost', function (e) { e.preventDefault(); stop(); fallback(); });

  /* for the Settings switch:  SilkBackground.set(false) turns it off for good */
  window.SilkBackground = { set: function (on) { try { localStorage.setItem(KEY, on ? 'on' : 'off'); } catch (e) {} location.reload(); } };
})();
