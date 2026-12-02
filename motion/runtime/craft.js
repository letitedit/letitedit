/* letitedit motion runtime: the motion-craft kit (M.craft, 28 Nov 2026).
 *
 * Parts for launch-reel motion design in a DOM page: a 3D layer rig with a camera, atmospheres (moving light, a drifting
 * grid, ghosted giant type, particles, grain, vignette), glass and glow cards with a light sweep, kinetic text reveals,
 * scene transitions with motion blur, impacts (recoil, RGB split, flash), a cursor with click ripples, and accents.
 * Every part is a pure function of t, like the rest of the runtime: build once, then set styles from t alone.
 *
 * In a page, and in its hash, only when its script names M.craft (bridge\motion.py uses_craft), so no saved scene changes.
 * Written for letitedit (GPL-3.0-or-later). No third-party code.
 */
(function () {
  'use strict';
  const M = window.M;
  const C = {};
  M.craft = C;
  const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  const lerp = (a, b, u) => a + (b - a) * u;
  const px = (v) => (+v || 0).toFixed(2) + 'px';
  const deg = (v) => (+v || 0).toFixed(3) + 'deg';

  C.palette = { ink: '#161A1D', cream: '#F4EFE6', rust: '#C8653B', teal: '#2A8597' };
  C.ctx = { w: 1080, h: 1920, u: 1, fps: 30, len: 10 };

  // The block's ctx (size, fps, kit) is kept for the parts below, and the SVG filters are put in the page once.
  const block = M.block;
  M.block = (name, build) => block(name, (stage, p, ctx) => {
    C.ctx = ctx;
    C.stage = stage;
    C.defs();
    return build(stage, p, ctx);
  });

  /** A kit colour, #hex or rgb()/rgba()/hsl() text: C.color('rust'), C.color('accent'). */
  C.color = (ref, fallback = '#FFFFFF') => {
    if (typeof ref === 'string' && C.palette[ref]) return C.palette[ref];
    if (typeof ref === 'string' && (ref.startsWith('#') || /^(rgba?|hsla?)\(/.test(ref))) return ref;
    return C.ctx.color ? C.ctx.color(ref, fallback) : fallback;
  };
  /** '#rrggbb' + alpha 0..1 -> rgba(). */
  C.alpha = (hex, a) => {
    const h = C.color(hex).replace('#', '');
    const n = parseInt(h.length === 3 ? h.split('').map((x) => x + x).join('') : h.slice(0, 6), 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${clamp(a).toFixed(3)})`;
  };

  // ------------------------------------------------------------------ SVG filters: directional motion blur, RGB split
  const MB_STEP = 3, MB_LEVELS = 24, RGB_LEVELS = 16;
  C.defs = () => {
    if (document.getElementById('le-craft-defs')) return;
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('id', 'le-craft-defs');
    svg.setAttribute('width', '0');
    svg.setAttribute('height', '0');
    svg.style.position = 'absolute';
    let s = '';
    for (let i = 1; i <= MB_LEVELS; i++) {
      const d = i * MB_STEP;
      s += `<filter id="le-mbx-${i}" x="-20%" y="-5%" width="140%" height="110%"><feGaussianBlur stdDeviation="${d} 0"/></filter>`;
      s += `<filter id="le-mby-${i}" x="-5%" y="-20%" width="110%" height="140%"><feGaussianBlur stdDeviation="0 ${d}"/></filter>`;
    }
    for (let i = 1; i <= RGB_LEVELS; i++) {
      const d = i * 2;
      s += `<filter id="le-rgb-${i}" x="-5%" y="-5%" width="110%" height="110%" color-interpolation-filters="sRGB">` +
        '<feColorMatrix in="SourceGraphic" type="matrix" values="1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0" result="r"/>' +
        `<feOffset in="r" dx="${-d}" dy="0" result="r2"/>` +
        '<feColorMatrix in="SourceGraphic" type="matrix" values="0 0 0 0 0 0 1 0 0 0 0 0 0 0 0 0 0 0 1 0" result="g"/>' +
        '<feColorMatrix in="SourceGraphic" type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 1 0 0 0 0 0 1 0" result="b"/>' +
        `<feOffset in="b" dx="${d}" dy="0" result="b2"/>` +
        '<feComposite in="r2" in2="g" operator="arithmetic" k1="0" k2="1" k3="1" k4="0" result="rg"/>' +
        '<feComposite in="rg" in2="b2" operator="arithmetic" k1="0" k2="1" k3="1" k4="0"/></filter>';
    }
    svg.innerHTML = s;
    document.body.appendChild(svg);
  };

  /** A CSS filter string: {blur (px), mbx, mby (directional motion blur, px), rgb (split, px), bright, sat, glow: [px, colour]}. */
  C.filter = (f = {}) => {
    const out = [];
    const mbx = Math.round((f.mbx || 0) / MB_STEP), mby = Math.round((f.mby || 0) / MB_STEP);
    if (mbx > 0) out.push(`url(#le-mbx-${Math.min(MB_LEVELS, mbx)})`);
    if (mby > 0) out.push(`url(#le-mby-${Math.min(MB_LEVELS, mby)})`);
    const rgb = Math.round((f.rgb || 0) / 2);
    if (rgb > 0) out.push(`url(#le-rgb-${Math.min(RGB_LEVELS, rgb)})`);
    if (f.blur > 0.1) out.push(`blur(${px(f.blur)})`);
    if (f.bright != null && Math.abs(f.bright - 1) > 0.002) out.push(`brightness(${f.bright.toFixed(3)})`);
    if (f.sat != null && Math.abs(f.sat - 1) > 0.002) out.push(`saturate(${f.sat.toFixed(3)})`);
    if (f.glow && f.glow[0] > 0.1) out.push(`drop-shadow(0 0 ${px(f.glow[0])} ${f.glow[1]})`);
    return out.length ? out.join(' ') : 'none';
  };

  // ------------------------------------------------------------------ placing things in 3D
  /** Absolute element centred on its parent's centre, then moved by C.place. */
  C.layer = (parent, opts = {}) => {
    const e = M.el(opts.tag || 'div', { class: opts.class, text: opts.text, html: opts.html }, parent);
    Object.assign(e.style, { position: 'absolute', left: '50%', top: '50%', transformStyle: opts.flat ? 'flat' : 'preserve-3d' });
    if (opts.w != null) e.style.width = px(opts.w);
    if (opts.h != null) e.style.height = px(opts.h);
    if (opts.style) Object.assign(e.style, opts.style);
    e.dataset.leCentred = '1';
    if (opts.at) C.place(e, opts.at);
    return e;
  };
  /** Move an element in 3D: {x, y, z (px, + is toward the viewer), rx, ry, rz (deg), s, sx, sy, o, blur, mbx, mby, rgb,
   *  bright, origin: 'x% y%'}. Elements made by C.layer stay centred on the point. Missing keys are reset to rest. */
  C.place = (e, v = {}) => {
    if (!e) return;
    const tf = [];
    if (e.dataset && e.dataset.leCentred) tf.push('translate(-50%, -50%)');
    if (v.persp) tf.push(`perspective(${px(v.persp)})`);
    tf.push(`translate3d(${px(v.x)}, ${px(v.y)}, ${px(v.z)})`);
    if (v.rx) tf.push(`rotateX(${deg(v.rx)})`);
    if (v.ry) tf.push(`rotateY(${deg(v.ry)})`);
    if (v.rz) tf.push(`rotateZ(${deg(v.rz)})`);
    const s = v.s == null ? 1 : v.s;
    tf.push(`scale(${(s * (v.sx == null ? 1 : v.sx)).toFixed(4)}, ${(s * (v.sy == null ? 1 : v.sy)).toFixed(4)})`);
    e.style.transform = tf.join(' ');
    if (v.origin) e.style.transformOrigin = v.origin;
    e.style.opacity = String(clamp(v.o == null ? 1 : v.o));
    e.style.visibility = v.o != null && v.o <= 0.001 ? 'hidden' : 'visible';
    if (v.blur != null || v.mbx != null || v.mby != null || v.rgb != null || v.bright != null || v.glow != null) e.style.filter = C.filter(v);
  };

  /** A 3D rig: rig.view has the perspective, rig.world holds the layers and is moved by the camera.
   *  opts {perspective: px at 1080p (default 1600), parent}. rig.cam({x, y, z (dolly toward the scene), rx, ry, rz, s})
   *  moves the camera; rig.fx is the outer wrapper for whole-frame filters (RGB split on a hit). */
  C.rig = (parent, opts = {}) => {
    const u = C.ctx.u || 1;
    const fx = M.el('div', { style: { position: 'absolute', inset: '0', overflow: 'hidden' } }, parent);
    const view = M.el('div', { style: { position: 'absolute', inset: '0', perspective: px((opts.perspective || 1600) * u),
      perspectiveOrigin: '50% 50%' } }, fx);
    const world = M.el('div', { style: { position: 'absolute', inset: '0', transformStyle: 'preserve-3d' } }, view);
    const rig = {
      fx, view, world,
      layer: (o = {}) => C.layer(world, o),
      cam(v = {}) {
        world.style.transform = `translate3d(${px(-(v.x || 0))}, ${px(-(v.y || 0))}, ${px(v.z || 0)}) ` +
          `rotateX(${deg(v.rx)}) rotateY(${deg(v.ry)}) rotateZ(${deg(v.rz)}) scale(${(v.s == null ? 1 : v.s).toFixed(4)})`;
        if (v.rgb != null || v.blur != null || v.mbx != null || v.mby != null) fx.style.filter = C.filter(v);
      },
    };
    return rig;
  };

  /** Camera keys [{t, x, y, z, rx, ry, rz, s, ease}] sorted by t -> the camera at t; each segment eased by its end key's
   *  ease ('smooth' by default; a spring curve such as M.springEase(0.06) lands with a little overshoot). */
  C.camKeys = (keys, t) => {
    const ch = ['x', 'y', 'z', 'rx', 'ry', 'rz', 's'];
    const at = (k) => { const o = {}; for (const c of ch) o[c] = k[c] == null ? (c === 's' ? 1 : 0) : k[c]; return o; };
    if (!keys.length) return at({});
    if (t <= keys[0].t) return at(keys[0]);
    for (let i = 1; i < keys.length; i++) {
      if (t <= keys[i].t) {
        const a = at(keys[i - 1]), b = at(keys[i]);
        const uu = M.prog(t, keys[i - 1].t, keys[i].t - keys[i - 1].t, keys[i].ease || 'smooth');
        const o = {};
        for (const c of ch) o[c] = lerp(a[c], b[c], uu);
        return o;
      }
    }
    return at(keys[keys.length - 1]);
  };
  /** A slow living float for a camera or a layer: {x, y, rx, ry, rz} from a few seeded sines. amp in px (deg / 10 for angles). */
  C.drift = (t, o = {}) => {
    const amp = o.amp == null ? 10 : o.amp, sp = o.speed == null ? 1 : o.speed, r = M.rand(o.seed || 7);
    const ph = [r(), r(), r(), r(), r()].map((x) => x * 6.283);
    const wave = (i, f) => Math.sin(t * sp * f + ph[i]) * 0.6 + Math.sin(t * sp * f * 2.13 + ph[(i + 2) % 5]) * 0.4;
    return { x: wave(0, 0.53) * amp, y: wave(1, 0.41) * amp, rx: wave(2, 0.37) * amp * 0.1, ry: wave(3, 0.47) * amp * 0.12,
      rz: wave(4, 0.29) * amp * 0.04 };
  };
  /** Add camera or layer values: C.add(a, b) sums x, y, z, rx, ry, rz and multiplies s. */
  C.add = (...vs) => {
    const o = { x: 0, y: 0, z: 0, rx: 0, ry: 0, rz: 0, s: 1 };
    for (const v of vs) {
      if (!v) continue;
      for (const k of ['x', 'y', 'z', 'rx', 'ry', 'rz']) if (v[k]) o[k] += v[k];
      if (v.s != null) o.s *= v.s;
      for (const k of ['rgb', 'blur', 'mbx', 'mby', 'o']) if (v[k] != null) o[k] = (o[k] || 0) + v[k];
    }
    return o;
  };

  // ------------------------------------------------------------------ impacts
  /** A hit's envelope: 1 at the hit, decaying with `decay` per second; 0 before. */
  C.env = (t, at, decay = 9) => (t < at ? 0 : Math.exp(-(t - at) * decay));
  /** The big-hit kit for the hit times `hits` (s): {k (0..1 envelope), x, y, rz, s (a short camera recoil that rings and
   *  settles), rgb (px of RGB split), flash (0..1)}. opts {recoil px 28, rgb px 14, flash 0.55, decay 9, ring Hz 9}. */
  C.impact = (t, hits, o = {}) => {
    const u = C.ctx.u || 1;
    const rec = (o.recoil == null ? 28 : o.recoil) * u, rgbMax = (o.rgb == null ? 14 : o.rgb) * u;
    const fl = o.flash == null ? 0.55 : o.flash, dec = o.decay || 9, hz = o.ring || 9;
    let k = 0, x = 0, y = 0, rz = 0, s = 1, flash = 0;
    hits.forEach((h, i) => {
      const at = typeof h === 'number' ? h : h.t, w = typeof h === 'number' ? 1 : (h.w == null ? 1 : h.w);
      if (t < at) return;
      const d = t - at, e = Math.exp(-d * dec) * w, ring = Math.cos(d * hz * 6.283);
      k = Math.max(k, e);
      const dir = i % 2 ? -1 : 1;
      x += rec * 0.35 * e * ring * dir;
      y += rec * e * ring;
      rz += 0.6 * e * ring * dir;
      s *= 1 + 0.035 * e * Math.max(0, ring);
      flash = Math.max(flash, fl * Math.exp(-d * dec * 2.2) * w);
    });
    return { k, x, y, rz, s, rgb: rgbMax * Math.pow(k, 1.5), flash };
  };
  /** A full-frame flash layer over the scenes: flash(t-value 0..1). opts {color 'cream', blend 'screen', z 500}. */
  C.flashLayer = (parent, o = {}) => {
    const e = M.el('div', { style: { position: 'absolute', inset: '0', background: C.color(o.color || 'cream'), mixBlendMode: o.blend || 'screen',
      opacity: '0', pointerEvents: 'none', zIndex: String(o.z == null ? 500 : o.z) } }, parent);
    return (v) => { e.style.opacity = String(clamp(v)); e.style.visibility = v > 0.003 ? 'visible' : 'hidden'; };
  };
  /** A pulse on each beat (s): 1 at the beat, falling to 0 over `len` s with a curve; for scale bumps and beat markers. */
  C.beat = (t, beats, len = 0.25) => {
    let v = 0;
    for (const b of beats) if (t >= b && t < b + len) v = Math.max(v, Math.pow(1 - (t - b) / len, 2));
    return v;
  };

  // ------------------------------------------------------------------ atmospheres (the layer behind)
  /** Moving pools of light: n soft radial glows that drift (screen blend). opts {colors ['teal', 'rust'], n 3, size 0.9
   *  (of the frame's longer side), speed 1, seed, alpha 0.55}. Returns render(t). */
  C.glow = (parent, o = {}) => {
    const { w, h } = C.ctx, r = M.rand(o.seed || 11), n = o.n || 3;
    const cols = (o.colors || ['teal', 'rust']).map((c) => C.color(c));
    const big = Math.max(w, h) * (o.size || 0.9), a = o.alpha == null ? 0.55 : o.alpha;
    const wrap = M.el('div', { style: { position: 'absolute', inset: '0', overflow: 'hidden', mixBlendMode: o.blend || 'screen' } }, parent);
    const blobs = Array.from({ length: n }, (_, i) => ({
      e: M.el('div', { style: { position: 'absolute', width: px(big), height: px(big), left: px(-big / 2), top: px(-big / 2),
        borderRadius: '50%', background: `radial-gradient(circle, ${C.alpha(cols[i % cols.length], a)} 0%, ${C.alpha(cols[i % cols.length], a * 0.35)} 35%, rgba(0,0,0,0) 68%)` } }, wrap),
      cx: 0.2 + 0.6 * r(), cy: 0.15 + 0.7 * r(), ax: 0.18 + 0.2 * r(), ay: 0.12 + 0.18 * r(), f: 0.12 + 0.18 * r(), p: r() * 6.283,
    }));
    return (t) => {
      const sp = o.speed == null ? 1 : o.speed;
      for (const b of blobs) {
        const x = (b.cx + b.ax * Math.sin(t * b.f * sp * 6.283 / 4 + b.p)) * w;
        const y = (b.cy + b.ay * Math.cos(t * b.f * sp * 6.283 / 5 + b.p * 1.7)) * h;
        b.e.style.transform = `translate(${px(x)}, ${px(y)}) scale(${(1 + 0.12 * Math.sin(t * 0.7 + b.p)).toFixed(4)})`;
      }
    };
  };
  /** A drifting perspective grid floor (or wall). opts {color 'teal', alpha 0.35, cell 120 (px at 1080p), tilt 72 (deg),
   *  speed 1 (cells a second toward the viewer), y 0.62 (horizon height, of the frame), glow true}. Returns render(t). */
  C.grid = (parent, o = {}) => {
    const { w, h } = C.ctx, u = C.ctx.u || 1, cell = (o.cell || 120) * u, col = C.alpha(o.color || 'teal', o.alpha == null ? 0.35 : o.alpha);
    const box = M.el('div', { style: { position: 'absolute', inset: '0', overflow: 'hidden', perspective: px(900 * u),
      perspectiveOrigin: `50% ${((o.y == null ? 0.62 : o.y) * 100).toFixed(1)}%` } }, parent);
    const W = w * 4, H = h * 2.4, lw = Math.max(1, 2 * u);
    const floor = M.el('div', { style: { position: 'absolute', width: px(W), height: px(H), left: px((w - W) / 2),
      top: px(h * (o.y == null ? 0.62 : o.y)), transformOrigin: '50% 0%', transform: `rotateX(${o.tilt || 72}deg)`,
      backgroundImage: `linear-gradient(${col} ${lw}px, transparent ${lw}px), linear-gradient(90deg, ${col} ${lw}px, transparent ${lw}px)`,
      backgroundSize: `${px(cell)} ${px(cell)}`,
      maskImage: 'linear-gradient(to bottom, rgba(0,0,0,0) 0%, rgba(0,0,0,1) 30%, rgba(0,0,0,1) 70%, rgba(0,0,0,0) 100%)',
      WebkitMaskImage: 'linear-gradient(to bottom, rgba(0,0,0,0) 0%, rgba(0,0,0,1) 30%, rgba(0,0,0,1) 70%, rgba(0,0,0,0) 100%)' } }, box);
    if (o.glow !== false) M.el('div', { style: { position: 'absolute', left: '0', right: '0', height: px(h * 0.2),
      top: px(h * (o.y == null ? 0.62 : o.y) - h * 0.1),
      background: `radial-gradient(ellipse at 50% 50%, ${C.alpha(o.color || 'teal', 0.45)} 0%, rgba(0,0,0,0) 65%)` } }, box);
    return (t) => { floor.style.backgroundPosition = `0px ${px((t * (o.speed == null ? 1 : o.speed) * cell) % cell)}`; };
  };
  /** Giant ghosted type drifting slowly behind everything. opts {font 'heading', size 520 (px at 1080p), color 'cream',
   *  alpha 0.06, outline true, speed 40 (px/s), y 0.5, rz -8}. Returns render(t). */
  C.ghost = (parent, str, o = {}) => {
    const u = C.ctx.u || 1, { w, h } = C.ctx;
    const e = M.el('div', { text: str, style: { position: 'absolute', left: '0', top: px(h * (o.y == null ? 0.5 : o.y)), whiteSpace: 'nowrap',
      lineHeight: '1', transformOrigin: '0 50%' } }, parent);
    C.ctx.style ? C.ctx.style(e, o.font || 'heading', (o.size || 520) * u) : (e.style.fontSize = px((o.size || 520) * u));
    e.style.fontWeight = String(o.weight || 900);
    const colr = C.alpha(o.color || 'cream', o.alpha == null ? 0.07 : o.alpha);
    if (o.outline !== false) { e.style.color = 'transparent'; e.style.webkitTextStroke = `${px(3 * u)} ${colr}`; } else e.style.color = colr;
    return (t) => {
      const x = w * 0.05 - (t * (o.speed == null ? 40 : o.speed) * u);
      e.style.transform = `translate(${px(x)}, -50%) rotate(${deg(o.rz == null ? -8 : o.rz)})`;
    };
  };
  /** Particles: n seeded dots or bokeh that drift and twinkle, nearer ones bigger, softer and faster. opts {n 40, seed,
   *  color 'cream', size 6 (px at 1080p), speed 30 (px/s upward), bokeh false (big soft discs), alpha 0.7}. Returns render(t). */
  C.particles = (parent, o = {}) => {
    const { w, h } = C.ctx, u = C.ctx.u || 1, r = M.rand(o.seed || 23), n = o.n || 40, col = C.color(o.color || 'cream');
    const wrap = M.el('div', { style: { position: 'absolute', inset: '0', overflow: 'hidden', mixBlendMode: C.light(col) > 0.35 ? 'screen' : 'multiply' } }, parent);
    const ps = Array.from({ length: n }, () => {
      const d = 0.3 + 0.7 * r(), sz = (o.size || 6) * u * (o.bokeh ? 6 + 10 * d : 0.5 + 1.5 * d);
      const e = M.el('div', { style: { position: 'absolute', width: px(sz), height: px(sz), left: px(-sz / 2), top: px(-sz / 2), borderRadius: '50%',
        background: o.bokeh ? `radial-gradient(circle, ${C.alpha(col, 0.5)} 0%, ${C.alpha(col, 0.22)} 55%, rgba(0,0,0,0) 72%)` : col } }, wrap);
      return { e, d, x: r() * w, y: r() * h, p: r() * 6.283, f: 0.6 + r() * 1.6 };
    });
    return (t) => {
      const sp = (o.speed == null ? 30 : o.speed) * u;
      for (const q of ps) {
        const y = ((q.y - t * sp * q.d) % h + h) % h, x = q.x + Math.sin(t * 0.5 + q.p) * 20 * u * q.d;
        const a = (o.alpha == null ? 0.7 : o.alpha) * (0.45 + 0.55 * (0.5 + 0.5 * Math.sin(t * q.f * 3 + q.p))) * q.d;
        q.e.style.transform = `translate(${px(x)}, ${px(y)})`;
        q.e.style.opacity = a.toFixed(3);
      }
    };
  };
  /** Light beams: slow rotating shafts of light from a point. opts {color 'cream', n 4, alpha 0.08, x 0.5, y -0.1 (of the
   *  frame), spread 50 (deg), speed 1}. Returns render(t). */
  C.beams = (parent, o = {}) => {
    const { w, h } = C.ctx, L = Math.hypot(w, h) * 1.4, n = o.n || 4, r = M.rand(o.seed || 31);
    const wrap = M.el('div', { style: { position: 'absolute', inset: '0', overflow: 'hidden', mixBlendMode: 'screen' } }, parent);
    const bs = Array.from({ length: n }, (_, i) => ({
      e: M.el('div', { style: { position: 'absolute', left: px((o.x == null ? 0.5 : o.x) * w), top: px((o.y == null ? -0.1 : o.y) * h),
        width: px(w * (0.12 + 0.18 * r())), height: px(L), transformOrigin: '50% 0%',
        background: `linear-gradient(to bottom, ${C.alpha(o.color || 'cream', o.alpha == null ? 0.08 : o.alpha)}, rgba(0,0,0,0) 85%)` } }, wrap),
      a: ((i + 0.5) / n - 0.5) * (o.spread || 50), p: r() * 6.283,
    }));
    return (t) => {
      for (const b of bs) b.e.style.transform = `translateX(-50%) rotate(${deg(b.a + Math.sin(t * 0.35 * (o.speed || 1) + b.p) * 6)})`;
    };
  };
  /** Film grain: a few seeded noise tiles made once, a different one each frame (overlay blend). opts {amount 0.07,
   *  size 220 (tile px), seed}. Returns render(t). */
  C.grain = (parent, o = {}) => {
    const S = o.size || 220, r = M.rand(o.seed || 41), tiles = [];
    for (let k = 0; k < 6; k++) {
      const cv = document.createElement('canvas');
      cv.width = cv.height = S;
      const g = cv.getContext('2d'), im = g.createImageData(S, S);
      for (let i = 0; i < S * S; i++) { const v = Math.floor(r() * 255); im.data[i * 4] = im.data[i * 4 + 1] = im.data[i * 4 + 2] = v; im.data[i * 4 + 3] = 255; }
      g.putImageData(im, 0, 0);
      tiles.push(`url(${cv.toDataURL('image/png')})`);
    }
    const e = M.el('div', { style: { position: 'absolute', inset: '0', mixBlendMode: 'overlay', opacity: String(o.amount == null ? 0.07 : o.amount),
      pointerEvents: 'none' } }, parent);
    return (t) => {
      const f = Math.floor(t * (C.ctx.fps || 30));
      e.style.backgroundImage = tiles[f % tiles.length];
      const q = M.rand(f + 1);
      e.style.backgroundPosition = `${px(q() * S)} ${px(q() * S)}`;
    };
  };
  /** A vignette: the frame's edges darkened. opts {amount 0.55, color 'ink'}. Static (no render needed). */
  C.vignette = (parent, o = {}) => M.el('div', { style: { position: 'absolute', inset: '0', pointerEvents: 'none',
    background: `radial-gradient(ellipse 75% 65% at 50% 50%, rgba(0,0,0,0) 45%, ${C.alpha(o.color || 'ink', o.amount == null ? 0.55 : o.amount)} 100%)` } }, parent);
  /** A drifting texture: 'dots' (a halftone grid), 'lines' (diagonal hatching) or 'grid'. opts {kind 'dots', color (ink on
   *  a light ground, cream on a dark one), alpha 0.12, size 34 (px at 1080p), speed 18 (px/s), angle 30 (deg of travel)}.
   *  Returns render(t). */
  C.texture = (parent, o = {}) => {
    const u = C.ctx.u || 1, S = (o.size || 34) * u, col = C.alpha(o.color || 'cream', o.alpha == null ? 0.12 : o.alpha), k = o.kind || 'dots';
    const img = k === 'lines' ? `repeating-linear-gradient(45deg, ${col} 0 ${px(2 * u)}, transparent ${px(2 * u)} ${px(S / 2)})`
      : k === 'grid' ? `linear-gradient(${col} ${px(1.5 * u)}, transparent ${px(1.5 * u)}), linear-gradient(90deg, ${col} ${px(1.5 * u)}, transparent ${px(1.5 * u)})`
        : `radial-gradient(circle, ${col} ${px(2.6 * u)}, transparent ${px(3.4 * u)})`;
    const e = M.el('div', { style: { position: 'absolute', inset: '-10%', backgroundImage: img, backgroundSize: `${px(S)} ${px(S)}`,
      maskImage: 'radial-gradient(ellipse 70% 60% at 50% 45%, rgba(0,0,0,1) 0%, rgba(0,0,0,0.25) 100%)',
      WebkitMaskImage: 'radial-gradient(ellipse 70% 60% at 50% 45%, rgba(0,0,0,1) 0%, rgba(0,0,0,0.25) 100%)' } }, parent);
    const a = ((o.angle == null ? 30 : o.angle) * Math.PI) / 180, sp = (o.speed == null ? 18 : o.speed) * u;
    return (t) => { e.style.backgroundPosition = `${px((Math.cos(a) * sp * t) % S)} ${px((Math.sin(a) * sp * t) % S)}`; };
  };
  /** Relative luminance (0..1) of a colour. */
  C.light = (ref) => {
    const h = C.color(ref, '#000000');
    if (!h.startsWith('#')) return 0;
    const n = parseInt(h.slice(1, 7), 16), f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f((n >> 16) & 255) + 0.7152 * f((n >> 8) & 255) + 0.0722 * f(n & 255);
  };
  /** A deep backdrop: a base gradient, then {glow, beams, grid, ghost: 'TEXT', texture, particles, vignette, grain} back to
   *  front, each true, false or its options. On by default: glow (moving light; on a light ground it tints with multiply
   *  instead of glowing), texture (drifting dots), vignette and grain, so no scene is a bare colour field unless they are
   *  turned off on purpose. opts.base: [top, bottom] colours (default ink to near black). Returns render(t), with .el. */
  C.atmosphere = (parent, o = {}) => {
    const base = o.base || ['#1d2327', '#0b0d0e'];
    const lightGround = C.light(base[0]) > 0.35;
    const box = M.el('div', { style: { position: 'absolute', inset: '0', overflow: 'hidden',
      background: `radial-gradient(ellipse 120% 80% at 50% 30%, ${C.color(base[0])} 0%, ${C.color(base[1])} 100%)` } }, parent);
    const rs = [];
    const opt = (v) => (v === true || v == null ? {} : v);
    if (o.glow !== false) rs.push(C.glow(box, Object.assign(lightGround ? { blend: 'multiply', alpha: 0.22, colors: ['rust', 'teal'] } : {}, opt(o.glow))));
    if (o.beams) rs.push(C.beams(box, opt(o.beams)));
    if (o.grid) rs.push(C.grid(box, opt(o.grid)));
    if (o.ghost) rs.push(C.ghost(box, typeof o.ghost === 'string' ? o.ghost : o.ghost.text, typeof o.ghost === 'string' ? {} : o.ghost));
    if (o.texture !== false) rs.push(C.texture(box, Object.assign(lightGround ? { color: 'ink', alpha: 0.1 } : {}, opt(o.texture))));
    if (o.particles) rs.push(C.particles(box, Object.assign(lightGround ? { color: 'ink' } : {}, opt(o.particles))));
    if (o.vignette !== false) C.vignette(box, Object.assign(lightGround ? { amount: 0.22 } : {}, opt(o.vignette)));
    if (o.grain !== false) rs.push(C.grain(box, Object.assign(lightGround ? { amount: 0.1 } : {}, opt(o.grain))));
    const render = (t) => { for (const f of rs) f(t); };
    render.el = box;
    return render;
  };

  // ------------------------------------------------------------------ the hero: cards with depth and light
  /** A card: {el (the card, placed with C.place), body (put content here), sheen(t, at, dur)}. opts {w, h (px), radius 36,
   *  style 'glass' | 'solid' | 'neon', color (fill for solid, 'ink' tint by default), accent 'teal' (edge light and glow),
   *  shadow 1 (0 = none), parent3d: a rig (then the card is a C.layer of its world)}. Sizes in frame px. */
  C.card = (parent, o = {}) => {
    const u = C.ctx.u || 1, R = (o.radius == null ? 36 : o.radius) * u, acc = C.color(o.accent || 'teal');
    const el = C.layer(parent, { w: o.w || 800 * u, h: o.h || 500 * u });
    const style = o.style || 'glass', sh = o.shadow == null ? 1 : o.shadow;
    const shadows = sh > 0 ? [`0 ${px(50 * u * sh)} ${px(110 * u * sh)} rgba(0,0,0,${(0.55 * Math.min(1, sh)).toFixed(2)})`,
      `0 ${px(14 * u * sh)} ${px(30 * u * sh)} rgba(0,0,0,${(0.35 * Math.min(1, sh)).toFixed(2)})`] : [];
    const face = M.el('div', { style: { position: 'absolute', inset: '0', borderRadius: px(R), overflow: 'hidden' } }, el);
    if (style === 'glass') {
      face.style.background = `linear-gradient(160deg, rgba(255,255,255,0.16) 0%, rgba(255,255,255,0.05) 45%, rgba(255,255,255,0.03) 100%), ${C.alpha(o.color || 'ink', 0.72)}`;
      face.style.border = `${px(1.5 * u)} solid rgba(255,255,255,0.18)`;
      shadows.push(`inset 0 ${px(1.5 * u)} 0 rgba(255,255,255,0.28)`, `0 0 ${px(60 * u)} ${C.alpha(acc, 0.18)}`);
    } else if (style === 'neon') {
      face.style.background = C.alpha(o.color || 'ink', 0.85);
      face.style.border = `${px(3 * u)} solid ${acc}`;
      shadows.push(`0 0 ${px(30 * u)} ${C.alpha(acc, 0.7)}`, `inset 0 0 ${px(24 * u)} ${C.alpha(acc, 0.35)}`);
    } else {
      face.style.background = C.color(o.color || '#1f2529');
      shadows.push(`inset 0 ${px(1.5 * u)} 0 rgba(255,255,255,0.12)`);
    }
    face.style.boxShadow = shadows.join(', ');
    const body = M.el('div', { style: { position: 'absolute', inset: '0', borderRadius: px(R), overflow: 'hidden' } }, el);
    const sheenBox = M.el('div', { style: { position: 'absolute', inset: '0', borderRadius: px(R), overflow: 'hidden', pointerEvents: 'none' } }, el);
    const W = parseFloat(el.style.width);
    const sheen = M.el('div', { style: { position: 'absolute', top: '-20%', bottom: '-20%', width: px(W * 0.45), left: '0',
      background: 'linear-gradient(100deg, rgba(255,255,255,0) 0%, rgba(255,255,255,0.22) 45%, rgba(255,255,255,0.32) 50%, rgba(255,255,255,0.22) 55%, rgba(255,255,255,0) 100%)',
      mixBlendMode: 'screen', visibility: 'hidden' } }, sheenBox);
    return {
      el, body, face,
      /** A band of light sweeping across the card, starting at `at` for `dur` s (light catching the edge as it turns). */
      sheen(t, at, dur = 0.7) {
        const q = (t - at) / dur;
        if (q < 0 || q > 1) { sheen.style.visibility = 'hidden'; return; }
        sheen.style.visibility = 'visible';
        sheen.style.transform = `translateX(${px(lerp(-W * 0.5, W * 1.1, M.ease.inOut(q)))}) skewX(-18deg)`;
      },
    };
  };
  /** Depth of field: the blur (px) for something at depth z when the focus is at `focus` (both px along z). */
  C.dof = (z, focus = 0, strength = 0.012) => Math.abs(z - focus) * strength * (C.ctx.u || 1);

  // ------------------------------------------------------------------ kinetic type
  /** Text split for motion. opts {font 'heading', size (px), color, weight, split 'words' | 'chars', mask true (each part
   *  in its own clip, for reveals from the baseline), align 'center', maxW (px; the size shrinks to fit), lh 1.0,
   *  tracking (em), upper false, glow: [px, colour], stroke: [px, colour]}. Returns {el, parts, words}. */
  C.text = (parent, str, o = {}) => {
    const u = C.ctx.u || 1;
    const el = M.el('div', { style: { position: 'absolute', left: '50%', top: '50%', textAlign: o.align || 'center', lineHeight: String(o.lh || 1.0),
      whiteSpace: 'pre-line', width: o.maxW ? px(o.maxW) : 'max-content', transformStyle: 'preserve-3d',
      transform: 'translate(-50%, -50%)' } }, parent);
    el.dataset.leCentred = '1';
    if (C.ctx.style) C.ctx.style(el, o.font || 'heading', o.size || 120 * u, o.color || null);
    if (o.color) el.style.color = C.color(o.color);
    if (o.weight) el.style.fontWeight = String(o.weight);
    if (o.tracking != null) el.style.letterSpacing = o.tracking + 'em';
    if (o.glow) el.style.textShadow = `0 0 ${px(o.glow[0])} ${C.color(o.glow[1])}`;
    if (o.stroke) { el.style.webkitTextStroke = `${px(o.stroke[0])} ${C.color(o.stroke[1])}`; }
    const text = o.upper ? String(str).toUpperCase() : String(str);
    const parts = [], words = [];
    const wrapPart = (box, txt) => {
      let host = box;
      if (o.mask !== false) {
        host = M.el('span', { style: { display: 'inline-block', overflow: 'hidden', verticalAlign: 'bottom',
          padding: '0.1em 0.06em 0.14em', margin: '-0.1em -0.06em -0.14em' } }, box);
      }
      const s = M.el('span', { text: txt, style: { display: 'inline-block', whiteSpace: 'pre', transformOrigin: '50% 100%' } }, host);
      parts.push(s);
      return s;
    };
    text.split(/(\s+)/).forEach((wd) => {
      if (!wd) return;
      if (/^\s+$/.test(wd)) { el.appendChild(document.createTextNode(wd.includes('\n') ? '\n' : ' ')); return; }
      const wbox = M.el('span', { style: { display: 'inline-block', whiteSpace: 'nowrap' } }, el);
      const first = parts.length;
      if (o.split === 'chars') Array.from(wd).forEach((ch) => wrapPart(wbox, ch));
      else wrapPart(wbox, wd);
      words.push({ el: wbox, parts: parts.slice(first) });
    });
    if (o.maxW) M.fit(el, parseFloat(el.style.fontSize), o.maxW, o.maxH || Infinity);
    return { el, parts, words };
  };
  const easeOf = (e) => (typeof e === 'function' ? e : M.ease[e] || M.ease.out);
  /** Move a C.text through its entrance and exit at t. inn / out: {at (s), kind, each (s between parts, 0.035), dur
   *  (each part's, 0.5), from 'start'|'center'|'end'|'edges'|'random', overshoot 0.12 (for springy kinds)}.
   *  Entrances: 'rise' (up from the baseline inside its mask), 'drop', 'pop' (scale on a spring), 'slam' (from big and
   *  blurred, hard landing), 'blur' (out of focus into focus), 'track' (letters fly together from wide spacing), 'flip'
   *  (3D, from lying back), 'type' (one at a time, no move), 'fade'. Exits: 'rise' (up out of the mask), 'drop',
   *  'blur', 'scale' (rush toward the viewer), 'shrink', 'fade'. Before the entrance a part is hidden; after the exit too. */
  C.play = (T, t, inn = {}, out = null) => {
    const n = T.parts.length, u = C.ctx.u || 1;
    T.parts.forEach((p, i) => {
      const di = M.stagger(i, n, { each: inn.each == null ? 0.035 : inn.each, from: inn.from || 'start', total: inn.total });
      const kind = inn.kind || 'rise', dur = inn.dur || (kind === 'slam' ? 0.32 : 0.5);
      const spring = M.springEase(inn.overshoot == null ? 0.12 : inn.overshoot);
      const q = clamp((t - (inn.at || 0) - di) / dur), e = spring(q), eo = M.ease.expoOut(q);
      const v = { x: 0, y: 0, z: 0, rx: 0, ry: 0, rz: 0, s: 1, o: 1, blur: 0 };
      if (q <= 0 && kind !== 'none') v.o = 0;
      else if (kind === 'rise') { v.y = (1 - e) * 1.15 * parseFloat(getFS(T)); v.rz = (1 - e) * 6; }
      else if (kind === 'drop') { v.y = -(1 - e) * 1.15 * parseFloat(getFS(T)); }
      else if (kind === 'pop') { v.s = Math.max(0, e); v.o = clamp(q * 4); }
      else if (kind === 'slam') { v.s = lerp(2.8, 1, M.ease.backOut(q)); v.blur = (1 - eo) * 24 * u; v.o = clamp(q * 3); }
      else if (kind === 'blur') { v.blur = (1 - eo) * 28 * u; v.y = (1 - eo) * 30 * u; v.o = eo; v.s = lerp(1.15, 1, eo); }
      else if (kind === 'track') { v.x = (i - (n - 1) / 2) * (1 - eo) * 0.9 * parseFloat(getFS(T)); v.o = clamp(q * 2.5); v.blur = (1 - eo) * 10 * u; }
      else if (kind === 'flip') { v.rx = (1 - e) * -95; v.o = clamp(q * 3); }
      else if (kind === 'type') { v.o = q > 0 ? 1 : 0; }
      else if (kind === 'fade') { v.o = eo; }
      if (out) {
        const dj = M.stagger(i, n, { each: out.each == null ? 0.025 : out.each, from: out.from || 'start', total: out.total });
        const oq = clamp((t - out.at - dj) / (out.dur || 0.35)), oe = M.ease.in(oq);
        const fs = parseFloat(getFS(T));
        if (oq >= 1) v.o = 0;
        else if (out.kind === 'rise') v.y += -oe * 1.15 * fs;
        else if (out.kind === 'drop') v.y += oe * 1.15 * fs;
        else if (out.kind === 'blur') { v.blur += oe * 30 * u; v.o *= 1 - oe; }
        else if (out.kind === 'scale') { v.s *= 1 + oe * 3; v.o *= 1 - oe; v.blur += oe * 16 * u; }
        else if (out.kind === 'shrink') { v.s *= 1 - oe; }
        else v.o *= 1 - oe;
      }
      const tf = `translate3d(${px(v.x)}, ${px(v.y)}, 0) rotateX(${deg(v.rx)}) rotateZ(${deg(v.rz)}) scale(${v.s.toFixed(4)})`;
      p.style.transform = tf;
      p.style.opacity = clamp(v.o).toFixed(3);
      p.style.filter = v.blur > 0.15 ? `blur(${px(v.blur)})` : 'none';
    });
  };
  const fsCache = new WeakMap();
  const getFS = (T) => { if (!fsCache.has(T)) fsCache.set(T, getComputedStyle(T.el).fontSize); return fsCache.get(T); };
  /** A marker swipe behind a word or part (an element): a bar of colour that grows across it. Returns render(t, at, dur). */
  C.highlight = (target, o = {}) => {
    target.style.position = 'relative';
    const bar = M.el('span', { style: { position: 'absolute', left: '-0.08em', right: '-0.08em', top: o.top || '58%', bottom: o.bottom || '4%',
      background: C.color(o.color || 'rust'), zIndex: '-1', transformOrigin: '0 50%', transform: 'scaleX(0)', borderRadius: '0.06em' } }, target);
    target.style.zIndex = '0';
    target.style.isolation = 'isolate';
    return (t, at, dur = 0.35) => { bar.style.transform = `scaleX(${M.ease.expoOut(clamp((t - at) / dur)).toFixed(4)})`; };
  };
  /** A number counting from `from` to `to` over [at, at + dur] in an element, with M.num's formatting. */
  C.count = (el, t, at, dur, from, to, fmt = {}) => {
    const v = lerp(from, to, M.ease.expoOut(clamp((t - at) / dur)));
    el.textContent = M.num(v, fmt.decimals || 0, fmt.sep == null ? ',' : fmt.sep, fmt.prefix || '', fmt.suffix || '');
  };

  // ------------------------------------------------------------------ transitions between scenes
  /** What a transition does to the scene leaving ('out') and the one arriving ('in') at progress u (0..1, already eased).
   *  Each returns {x, y, s, rx, ry, rz, o, clip, origin, persp}. o: {dir: 'left'|'right'|'up'|'down', origin: [x, y] 0..1
   *  (zoom's point), center: [x, y] 0..1 (iris's centre), depth (zoom's scale at the end, 14)}. */
  const TRANS = {
    cut: (u, role) => ({ o: role === 'in' ? (u > 0 ? 1 : 0) : (u > 0 ? 0 : 1) }),
    fade: (u, role) => ({ o: role === 'in' ? u : 1 }),
    zoom: (u, role, o) => {                       // fly through the old scene (at a point) into the new one
      const org = o.origin || [0.5, 0.5], origin = `${(org[0] * 100).toFixed(2)}% ${(org[1] * 100).toFixed(2)}%`;
      if (role === 'out') return { s: Math.exp(u * Math.log(o.depth || 14)), o: 1 - clamp((u - 0.55) / 0.35), origin, blur: u * u * 18 };
      return { s: lerp(0.62, 1, u), o: clamp((u - 0.35) / 0.4), blur: (1 - u) * 14 };
    },
    whip: (u, role, o) => {                       // a fast pan: the old scene leaves, the new one follows on, both blurred
      const { w, h } = C.ctx, d = o.dir || 'left', ax = d === 'left' || d === 'right' ? 'x' : 'y';
      const L = ax === 'x' ? w : h, sg = d === 'left' || d === 'up' ? -1 : 1;     // the two scenes stay edge to edge
      const v = {}; v[ax] = role === 'out' ? sg * L * u : -sg * L * (1 - u);
      return v;
    },
    push: (u, role, o) => {                       // the new scene pushes the old one off; the old one sinks back
      const { h, w } = C.ctx, d = o.dir || 'up', ax = d === 'up' || d === 'down' ? 'y' : 'x', L = ax === 'y' ? h : w;
      const sg = d === 'up' || d === 'left' ? -1 : 1, v = {};
      if (role === 'out') { v[ax] = sg * L * 0.35 * u; v.s = 1 - 0.12 * u; v.bright = 1 - 0.6 * u; } else v[ax] = -sg * L * (1 - u);
      return v;
    },
    flip: (u, role, o) => {                       // a card turning over in 3D
      const ax = o.dir === 'up' || o.dir === 'down' ? 'rx' : 'ry', sg = o.dir === 'left' || o.dir === 'up' ? -1 : 1, v = { persp: 2200 * (C.ctx.u || 1) };
      if (role === 'out') { v[ax] = sg * 90 * clamp(u * 2); v.o = u < 0.5 ? 1 : 0; v.s = 1 - 0.15 * Math.sin(Math.PI * clamp(u * 2) / 2); }
      else { v[ax] = -sg * 90 * (1 - clamp(u * 2 - 1)); v.o = u >= 0.5 ? 1 : 0; v.s = 1 - 0.15 * (1 - clamp(u * 2 - 1)); }
      return v;
    },
    swing: (u, role, o) => {                      // a camera swing round to the next scene
      const { w } = C.ctx, sg = o.dir === 'right' ? 1 : -1, v = { persp: 1800 * (C.ctx.u || 1) };
      if (role === 'out') { v.ry = -sg * 55 * u; v.x = sg * w * 0.75 * u; v.s = 1 - 0.2 * u; v.o = 1 - clamp((u - 0.6) / 0.4); }
      else { v.ry = sg * 55 * (1 - u); v.x = -sg * w * 0.75 * (1 - u); v.s = 1 - 0.2 * (1 - u); v.o = clamp(u / 0.4); }
      return v;
    },
    iris: (u, role, o) => {                       // a circle opening on the new scene
      if (role === 'out') return { s: 1 + 0.08 * u };
      const cn = o.center || [0.5, 0.5];
      return { clip: `circle(${(u * 120).toFixed(3)}% at ${(cn[0] * 100).toFixed(1)}% ${(cn[1] * 100).toFixed(1)}%)` };
    },
    wipe: (u, role, o) => {                       // a diagonal blade crossing the frame
      if (role === 'out') return { x: -C.ctx.w * 0.08 * u };
      const a = u * 1.6 - 0.3, k = 0.3;           // the edge from top to bottom slants by k
      const pts = o.dir === 'right'
        ? [[1 - a - k, 0], [1, 0], [1, 1], [1 - a, 1]]
        : [[0, 0], [a + k, 0], [a, 1], [0, 1]];
      return { clip: `polygon(${pts.map((p) => `${(p[0] * 100).toFixed(2)}% ${(p[1] * 100).toFixed(2)}%`).join(', ')})` };
    },
    split: (u, role) => {                         // the new scene opens from a thin band in the middle
      if (role === 'out') return { s: 1 + 0.05 * u, bright: 1 - 0.5 * u };
      const g = ((1 - u) * 50).toFixed(3);
      return { clip: `inset(${g}% 0% ${g}% 0%)` };
    },
    drop: (u, role) => {                          // the new scene falls in on a spring; the old one ducks back
      if (role === 'out') return { s: 1 - 0.1 * u, bright: 1 - 0.5 * u };
      return { y: -C.ctx.h * (1 - u) };
    },
  };
  // ------------------------------------------------------------------ meta transitions: moves made of the editor itself
  // The geometry is pure (C.meta.dive, letter, portal, playhead; plain Node can test it). C.scenes measures a `from` or
  // `through` element on each frame, with both scenes' own transforms set aside, so the move follows the element.
  const RECT = (r) => (Array.isArray(r) ? { x: r[0], y: r[1], w: r[2], h: r[3] } : r || { x: 0, y: 0, w: C.ctx.w, h: C.ctx.h });
  C.meta = {};
  /** Into an element: the camera pushes straight into `rect` (frame px {x, y, w, h} or [x, y, w, h]) until it fits the
   *  frame on one side (0..split of u), then the rect opens on the other side to the full frame. Returns {a: {x, y, s}
   *  (the outer scene, scaled about the frame's centre), win: {x, y, w, h, r} (the window the inner scene shows through,
   *  frame px), b: {x, y, s} (the inner scene, scaled to cover the window)}. o {split 0.72, over 1.25 (how much further
   *  the outer scene pushes while the window opens), radius (the element's corner, px)}. */
  C.meta.dive = (u, rect, o = {}) => {
    const W = C.ctx.w, H = C.ctx.h, F = [W / 2, H / 2], r = RECT(rect);
    const rw = Math.max(1, r.w), rh = Math.max(1, r.h), c = [r.x + rw / 2, r.y + rh / 2];
    const fit = Math.max(1.0001, Math.min(W / rw, H / rh)), split = o.split == null ? 0.72 : o.split;
    const p1 = clamp(u / split), p2 = clamp((u - split) / (1 - split));
    const s1 = Math.exp(p1 * Math.log(fit)), v = (s1 - 1) / (fit - 1);     // the centre travels with the growth: a dolly
    const cu = [lerp(c[0], F[0], v), lerp(c[1], F[1], v)];
    const sA = s1 * Math.exp(p2 * Math.log(o.over == null ? 1.25 : o.over));
    const ww = lerp(rw * s1, W, p2), wh = lerp(rh * s1, H, p2);
    const sB = Math.max(ww / W, wh / H);
    return {
      a: { x: cu[0] - F[0] - (c[0] - F[0]) * sA, y: cu[1] - F[1] - (c[1] - F[1]) * sA, s: sA },
      win: { x: cu[0] - ww / 2, y: cu[1] - wh / 2, w: ww, h: wh, r: (o.radius || 0) * s1 * (1 - p2) },
      b: { x: cu[0] - F[0], y: cu[1] - F[1], s: sB },
    };
  };
  /** Through a letter: the camera flies through a glyph's counter (box: the glyph's frame rect; hole {cx, cy, side}: the
   *  biggest square inside the counter, as fractions of the box, side of its width). Returns {a: {x, y, s}, mask: {x, y,
   *  w, h} (the glyph box on screen, frame px), b: {s}}. o.depth: the final scale (default: the counter's square grows
   *  to 1.15 times the frame's longer side). */
  C.meta.letter = (u, box, hole, o = {}) => {
    const W = C.ctx.w, H = C.ctx.h, F = [W / 2, H / 2], b = RECT(box);
    const P = [b.x + hole.cx * b.w, b.y + hole.cy * b.h], side = Math.max(1, hole.side * b.w);
    const end = Math.max(1.0001, o.depth || (Math.max(W, H) * 1.15) / side);
    const sA = Math.exp(u * Math.log(end)), v = (sA - 1) / (end - 1);
    const cu = [lerp(P[0], F[0], v), lerp(P[1], F[1], v)];
    const T = [cu[0] - F[0] - (P[0] - F[0]) * sA, cu[1] - F[1] - (P[1] - F[1]) * sA];
    return { a: { x: T[0], y: T[1], s: sA }, mask: { x: F[0] + T[0] + (b.x - F[0]) * sA, y: F[1] + T[1] + (b.y - F[1]) * sA, w: b.w * sA, h: b.h * sA },
      b: { s: lerp(1.2, 1, u) } };
  };
  /** Click to portal: at raw progress x (0..1) the clicked rect is pressed (the first 14%), then opens out on a spring
   *  into the full frame. Returns {win: {x, y, w, h, r}, b: {x, y, s} (the new scene, growing from 0.72 on the window's
   *  centre), a: {s, bright, blur} (the old scene, pushed back), tint (0..1, the button's colour over the new scene)}. */
  C.meta.portal = (x, rect, o = {}) => {
    const W = C.ctx.w, H = C.ctx.h, F = [W / 2, H / 2], r = RECT(rect), u = C.ctx.u || 1;
    const press = x < 0.14 ? Math.sin(Math.PI * x / 0.14) : 0, k = 1 - 0.07 * press;
    const e = M.springEase(o.overshoot == null ? 0.05 : o.overshoot)(clamp((x - 0.1) / 0.9)), ec = clamp(e);
    const c = [r.x + r.w / 2, r.y + r.h / 2], cx = lerp(c[0], F[0], e), cy = lerp(c[1], F[1], e);
    const ww = lerp(r.w * k, W, e), wh = lerp(r.h * k, H, e);
    return { win: { x: cx - ww / 2, y: cy - wh / 2, w: ww, h: wh, r: (o.radius == null ? 28 * u : o.radius) * (1 - ec) },
      b: { x: cx - F[0], y: cy - F[1], s: lerp(0.72, 1, e) }, a: { s: 1 - 0.07 * ec, bright: 1 - 0.4 * ec, blur: 8 * u * ec },
      tint: 1 - clamp((x - 0.1) / 0.35) };
  };
  /** The playhead's x (frame px) at progress u: from just off one edge to just off the other (dir 'right' sweeps left to right). */
  C.meta.playhead = (u, o = {}) => {
    const W = C.ctx.w, X = lerp(-0.04 * W, 1.04 * W, u);
    return o.dir === 'left' ? W - X : X;
  };
  /** The window `win` (frame px) as a clip-path for a scene drawn with {x, y, s} about the frame's centre. */
  const winClip = (win, b) => {
    const W = C.ctx.w, H = C.ctx.h, s = b.s || 1;
    const lx = (q) => W / 2 + (q - W / 2 - (b.x || 0)) / s, ly = (q) => H / 2 + (q - H / 2 - (b.y || 0)) / s;
    return `inset(${px(ly(win.y))} ${px(W - lx(win.x + win.w))} ${px(H - ly(win.y + win.h))} ${px(lx(win.x))} round ${px(Math.max(0, (win.r || 0) / s))})`;
  };
  const glyphs = new WeakMap();
  /** A glyph's counter, found by drawing the element's one letter on a canvas in its own font and filling the outside
   *  from the edges: {url (the counter as a mask image), cx, cy, side} (fractions of the element's box), or {url: null}
   *  when the letter has no closed counter (an L, a T). Kept once the page's fonts have loaded. */
  C.meta.glyph = (el) => {
    if (glyphs.has(el)) return glyphs.get(el);
    const ch = (el.textContent || '').trim(), w0 = el.offsetWidth, h0 = el.offsetHeight;
    let res = { url: null };
    if (ch && w0 > 0 && h0 > 0) {
      const cs = getComputedStyle(el), fs = parseFloat(cs.fontSize) || 100, k = Math.min(4, Math.max(0.5, 360 / fs));
      const W = Math.ceil(w0 * k), H = Math.ceil(h0 * k);
      const cv = document.createElement('canvas');
      cv.width = W; cv.height = H;
      const g = cv.getContext('2d');
      g.font = `${cs.fontStyle} ${cs.fontWeight} ${(fs * k).toFixed(2)}px ${cs.fontFamily}`;
      const mt = g.measureText(ch), A = mt.fontBoundingBoxAscent || fs * k * 0.9, D = mt.fontBoundingBoxDescent || fs * k * 0.25;
      const lh = cs.lineHeight === 'normal' ? A + D : parseFloat(cs.lineHeight) * k;
      g.fillStyle = '#ffffff';
      g.textBaseline = 'alphabetic';
      g.fillText(ch, 0, (lh + A - D) / 2 + (H - lh) / 2);
      const data = g.getImageData(0, 0, W, H).data, N = W * H, lab = new Int32Array(N);
      for (let i = 0; i < N; i++) if (data[i * 4 + 3] > 110) lab[i] = -1;
      const stack = [];
      const flood = (p0, id) => {
        let n = 0;
        stack.push(p0); lab[p0] = id;
        while (stack.length) {
          const p = stack.pop(), x = p % W, y = (p - x) / W;
          n++;
          if (x > 0 && !lab[p - 1]) { lab[p - 1] = id; stack.push(p - 1); }
          if (x < W - 1 && !lab[p + 1]) { lab[p + 1] = id; stack.push(p + 1); }
          if (y > 0 && !lab[p - W]) { lab[p - W] = id; stack.push(p - W); }
          if (y < H - 1 && !lab[p + W]) { lab[p + W] = id; stack.push(p + W); }
        }
        return n;
      };
      for (let x = 0; x < W; x++) { if (!lab[x]) flood(x, -2); if (!lab[N - W + x]) flood(N - W + x, -2); }
      for (let y = 0; y < H; y++) { if (!lab[y * W]) flood(y * W, -2); if (!lab[y * W + W - 1]) flood(y * W + W - 1, -2); }
      let best = 0, bestN = 0, id = 0;
      for (let i = 0; i < N; i++) if (!lab[i]) { const n = flood(i, ++id); if (n > bestN) { bestN = n; best = id; } }
      if (best && bestN > N * 0.004) {
        const inC = new Uint8Array(N);
        for (let i = 0; i < N; i++) inC[i] = lab[i] === best ? 1 : 0;
        for (let pass = 0; pass < Math.max(1, Math.round(k * 1.5)); pass++) {   // grow a little into the ink: no halo of the old ground
          const nx = inC.slice();
          for (let i = 0; i < N; i++) {
            if (inC[i]) continue;
            const x = i % W;
            if ((x > 0 && inC[i - 1]) || (x < W - 1 && inC[i + 1]) || (i >= W && inC[i - W]) || (i < N - W && inC[i + W])) nx[i] = 1;
          }
          inC.set(nx);
        }
        const d = new Int32Array(N);                       // chessboard distance inside the counter: the biggest square
        for (let i = 0; i < N; i++) {
          if (!inC[i]) continue;
          const x = i % W, y = (i - x) / W;
          d[i] = 1 + Math.min(x ? d[i - 1] : 0, y ? d[i - W] : 0, x && y ? d[i - W - 1] : 0, y && x < W - 1 ? d[i - W + 1] : 0);
        }
        let dm = 0, at = 0;
        for (let i = N - 1; i >= 0; i--) {
          if (!inC[i]) continue;
          const x = i % W, y = (i - x) / W;
          d[i] = Math.min(d[i], 1 + Math.min(x < W - 1 ? d[i + 1] : 0, y < H - 1 ? d[i + W] : 0, x < W - 1 && y < H - 1 ? d[i + W + 1] : 0,
            x && y < H - 1 ? d[i + W - 1] : 0));
          if (d[i] > dm) { dm = d[i]; at = i; }
        }
        const mk = document.createElement('canvas');
        mk.width = W; mk.height = H;
        const mg = mk.getContext('2d'), im = mg.createImageData(W, H);
        for (let i = 0; i < N; i++) if (inC[i]) { im.data[i * 4] = im.data[i * 4 + 1] = im.data[i * 4 + 2] = 255; im.data[i * 4 + 3] = 255; }
        mg.putImageData(im, 0, 0);
        const ax = at % W, ay = (at - ax) / W;
        res = { url: mk.toDataURL('image/png'), cx: (ax + 0.5) / W, cy: (ay + 0.5) / H, side: (2 * dm - 1) / W };
      }
    }
    if (!document.fonts || document.fonts.status === 'loaded') glyphs.set(el, res);
    return res;
  };
  TRANS.dive = (u, role, o, x) => {                // into an element of the old scene: it grows into the new one
    const g = C.meta.dive(u, o._rect || o.rect, o);
    if (role === 'out') return { x: g.a.x, y: g.a.y, s: g.a.s };
    return { x: g.b.x, y: g.b.y, s: g.b.s, clip: winClip(g.win, g.b), o: clamp(x / 0.18) };
  };
  TRANS.pullout = (u, role, o, x) => {             // the reverse: pull back out of the old scene to find it inside the new one
    const g = C.meta.dive(1 - u, o._rect || o.rect, o);
    if (role === 'in') return { x: g.a.x, y: g.a.y, s: g.a.s };
    return { x: g.b.x, y: g.b.y, s: g.b.s, clip: winClip(g.win, g.b), o: clamp((1 - x) / 0.18), front: true };
  };
  TRANS.playhead = (u, role, o) => {               // a playhead sweeps across; the new scene is behind it, as if cut there
    if (role === 'out') return {};
    const W = C.ctx.w, X = C.meta.playhead(u, o);
    return { clip: o.dir === 'left' ? `inset(0px 0px 0px ${px(X)})` : `inset(0px ${px(W - X)} 0px 0px)` };
  };
  TRANS.letter = (u, role, o, x) => {              // through the counter of a giant letter
    const m = o._glyph;
    if (!m || !m.hole || !m.hole.url) {             // no closed counter: a zoom into the letter's middle
      const b = m ? m.box : null;
      return TRANS.zoom(u, role, Object.assign({}, o, b ? { origin: [(b.x + b.w / 2) / C.ctx.w, (b.y + b.h / 2) / C.ctx.h] } : {}));
    }
    const g = C.meta.letter(u, m.box, m.hole, o);
    if (role === 'out') return { x: g.a.x, y: g.a.y, s: g.a.s };
    const W = C.ctx.w, H = C.ctx.h, s = g.b.s, v = { s, o: clamp(x / 0.2), blur: (1 - u) * 6 * (C.ctx.u || 1) };
    if (u < 0.995) v.mask = { url: m.hole.url, x: W / 2 + (g.mask.x - W / 2) / s, y: H / 2 + (g.mask.y - H / 2) / s, w: g.mask.w / s, h: g.mask.h / s };
    return v;
  };
  TRANS.portal = (u, role, o, x) => {              // a click opens the button, card or command into the next scene
    const g = C.meta.portal(x, o._rect || o.rect, o);
    if (role === 'out') return { s: g.a.s, bright: g.a.bright, blur: g.a.blur };
    return { x: g.b.x, y: g.b.y, s: g.b.s, clip: winClip(g.win, g.b), tint: g.tint, tintColor: o.color };
  };
  const META_MEASURE = { dive: 'from', pullout: 'from', portal: 'from', letter: 'through' };
  // What a meta transition draws over both scenes (in C.scenes' own top layer): the playhead, the click's ripples.
  const DECO = {
    playhead: {
      build(box, o) {
        const u = C.ctx.u || 1, col = C.color(o.color || 'rust'), H = C.ctx.h;
        const root = M.el('div', { style: { position: 'absolute', left: '0', top: '0', width: '0', height: px(H), visibility: 'hidden' } }, box);
        const trail = M.el('div', { style: { position: 'absolute', top: '0', height: px(H), width: px(260 * u), left: px(o.dir === 'left' ? 0 : -260 * u),
          background: `linear-gradient(${o.dir === 'left' ? 270 : 90}deg, rgba(0,0,0,0) 0%, ${C.alpha(col, 0.32)} 100%)`, mixBlendMode: 'screen' } }, root);
        M.el('div', { style: { position: 'absolute', top: '0', height: px(H), width: px(7 * u), left: px(-3.5 * u), background: col,
          boxShadow: `0 0 ${px(18 * u)} ${col}, 0 0 ${px(46 * u)} ${C.alpha(col, 0.6)}` } }, root);
        M.el('div', { style: { position: 'absolute', top: '0', height: px(H), width: px(2 * u), left: px(-1 * u), background: C.color('cream') } }, root);
        const y = (o.y == null ? 0.13 : o.y) * H;
        const ruler = M.el('div', { style: { position: 'absolute', top: px(y - 34 * u), height: px(26 * u), left: px(-C.ctx.w * 1.1), width: px(C.ctx.w * 2.2),
          backgroundImage: `repeating-linear-gradient(90deg, ${C.alpha('cream', 0.55)} 0 ${px(2 * u)}, transparent ${px(2 * u)} ${px(24 * u)})`,
          maskImage: 'linear-gradient(90deg, rgba(0,0,0,0) 0%, rgba(0,0,0,1) 30%, rgba(0,0,0,1) 70%, rgba(0,0,0,0) 100%)',
          WebkitMaskImage: 'linear-gradient(90deg, rgba(0,0,0,0) 0%, rgba(0,0,0,1) 30%, rgba(0,0,0,1) 70%, rgba(0,0,0,0) 100%)' } }, root);
        M.el('div', { style: { position: 'absolute', top: px(y - 10 * u), left: px(-26 * u), width: px(52 * u), height: px(64 * u), background: col,
          clipPath: 'polygon(0% 0%, 100% 0%, 100% 62%, 50% 100%, 0% 62%)', filter: `drop-shadow(0 0 ${px(14 * u)} ${col})` } }, root);
        const label = M.el('div', { style: { position: 'absolute', top: px(y - 96 * u), left: px(o.dir === 'left' ? -200 * u : 30 * u), padding: `${px(8 * u)} ${px(16 * u)}`,
          borderRadius: px(10 * u), background: C.alpha('ink', 0.82), border: `${px(2 * u)} solid ${col}`, whiteSpace: 'nowrap' } }, root);
        if (C.ctx.style) C.ctx.style(label, { family: 'JetBrains Mono', weight: 600 }, 34 * u, C.color('cream'));
        label.style.color = C.color('cream');
        return { root, trail, ruler, label };
      },
      draw(d, u, x, o, t) {
        const X = C.meta.playhead(u, o), fps = C.ctx.fps || 30;
        d.root.style.visibility = 'visible';
        d.root.style.transform = `translateX(${px(X)})`;
        d.ruler.style.transform = `translateX(${px(-X * 0.25)})`;
        d.ruler.style.opacity = Math.sin(Math.PI * clamp(x)).toFixed(3);
        const f = Math.floor(t * fps + 1e-6), ss = Math.floor(f / fps), ff = f % fps;
        d.label.textContent = o.label != null ? String(o.label) : `00:${String(ss).padStart(2, '0')}:${String(ff).padStart(2, '0')}`;
      },
    },
    portal: {
      build(box, o) {
        const u = C.ctx.u || 1, S = 300 * u, col = C.color(o.ring || 'cream');
        return { rings: [0, 1].map(() => M.el('div', { style: { position: 'absolute', left: '0', top: '0', width: px(S), height: px(S), marginLeft: px(-S / 2),
          marginTop: px(-S / 2), borderRadius: '50%', border: `${px(5 * u)} solid ${col}`, boxShadow: `0 0 ${px(24 * u)} ${C.alpha(col, 0.6)}`, visibility: 'hidden' } }, box)) };
      },
      draw(d, u, x, o) {
        const r = RECT(o._rect || o.rect), c = o.click || [r.x + r.w / 2, r.y + r.h / 2];
        d.rings.forEach((e, i) => {
          const q = clamp((x - i * 0.1) / 0.55);
          e.style.visibility = q > 0 && q < 1 ? 'visible' : 'hidden';
          e.style.transform = `translate(${px(c[0])}, ${px(c[1])}) scale(${(0.15 + 2.2 * M.ease.expoOut(q)).toFixed(4)})`;
          e.style.opacity = ((1 - q) * 0.9).toFixed(3);
        });
      },
    },
  };
  C.transitions = Object.keys(TRANS);
  const TRANS_EASE = { cut: 'linear', fade: 'inOut', zoom: 'expoIn', whip: 'quartInOut', push: 'quintOut', flip: 'inOut',
    swing: 'quartInOut', iris: 'quartInOut', wipe: 'quartInOut', split: 'quintOut', drop: null,
    dive: 'quartInOut', pullout: 'quartInOut', playhead: 'inOut', letter: 'expoIn', portal: 'linear' };
  const styleScene = (e, v, mb) => {
    const tf = [];
    if (v.persp) tf.push(`perspective(${px(v.persp)})`);
    tf.push(`translate3d(${px(v.x)}, ${px(v.y)}, 0)`);
    if (v.rx) tf.push(`rotateX(${deg(v.rx)})`);
    if (v.ry) tf.push(`rotateY(${deg(v.ry)})`);
    if (v.rz) tf.push(`rotateZ(${deg(v.rz)})`);
    tf.push(`scale(${(v.s == null ? 1 : v.s).toFixed(4)})`);
    e.style.transform = tf.join(' ');
    e.style.transformOrigin = v.origin || '50% 50%';
    e.style.opacity = String(clamp(v.o == null ? 1 : v.o));
    e.style.clipPath = v.clip || 'none';
    e.style.filter = C.filter({ blur: v.blur, mbx: mb.x, mby: mb.y, bright: v.bright });
    if (v.mask) {
      const m = v.mask;
      e.style.webkitMaskImage = e.style.maskImage = `url(${m.url})`;
      e.style.webkitMaskSize = e.style.maskSize = `${px(m.w)} ${px(m.h)}`;
      e.style.webkitMaskPosition = e.style.maskPosition = `${px(m.x)} ${px(m.y)}`;
      e.style.webkitMaskRepeat = e.style.maskRepeat = 'no-repeat';
      e.leMasked = true;
    } else if (e.leMasked) {
      e.style.webkitMaskImage = e.style.maskImage = 'none';
      e.leMasked = false;
    }
    if (v.tint != null && v.tint > 0.002) {
      if (!e.leTint) e.leTint = M.el('div', { style: { position: 'absolute', inset: '0', zIndex: '9998', pointerEvents: 'none' } }, e);
      e.leTint.style.background = C.color(v.tintColor || 'rust');
      e.leTint.style.opacity = clamp(v.tint).toFixed(3);
      e.leTint.style.visibility = 'visible';
    } else if (e.leTint) e.leTint.style.visibility = 'hidden';
  };
  /** Scenes in order with the transition into each: list [{el (a full-frame element), at (s it starts arriving),
   *  in: 'cut' | 'fade' | 'zoom' | 'whip' | 'push' | 'flip' | 'swing' | 'iris' | 'wipe' | 'split' | 'drop' | 'dive' |
   *  'pullout' | 'playhead' | 'letter' | 'portal', dur (s), dir, origin, center, depth, ...}] (the extra keys are the
   *  transition's options; `ease` overrides its curve). The meta transitions, made of the editor itself:
   *  dive {from: an element of the old scene (a preview monitor, a timeline clip, a card, a phone screen) or rect
   *  [x, y, w, h] frame px, radius}: the camera pushes into it and it grows into the new scene; pullout {from: an element
   *  of the NEW scene}: the old scene shrinks back into it; playhead {dir 'right', color 'rust', y 0.13 (the handle's
   *  height), label (default the clip's timecode)}: a playhead sweeps across with the new scene behind it; letter
   *  {through: one letter's element, e.g. a C.text part}: through the letter's real counter (the hole of an O, A, e, found
   *  from the glyph), a zoom into the letter when it has none; portal {from or rect, click [x, y], color (the button's
   *  fill), ring}: a pressed button opens on a spring into the new scene, with click ripples. With `from` or `through`,
   *  call seq.render(t) after placing that scene's things for t, so the element is measured where it is on this frame.
   *  Motion blur comes from each scene's own speed between frames (opts.shutter 0.5 = half a frame's travel).
   *  opts.backdrop: a colour put behind every scene, so a flip or swing never shows through to transparent (leave it out
   *  for an overlay). Returns {render(t), active(t) -> the index of the scene in front, local(i, t) -> s since scene i
   *  finished arriving}. */
  C.scenes = (list, opts = {}) => {
    const shutter = opts.shutter == null ? 0.5 : opts.shutter;
    const parent = list.length ? list[0].el.parentNode : C.stage;
    if (opts.backdrop && list.length) {
      parent.insertBefore(M.el('div', { style: { position: 'absolute', inset: '0', background: C.color(opts.backdrop) } }), list[0].el);
    }
    list.forEach((sc) => { Object.assign(sc.el.style, { position: 'absolute', inset: '0', overflow: 'hidden', willChange: 'transform' }); });
    let deco = null;
    const decoLayer = () => deco || (deco = M.el('div', { style: { position: 'absolute', inset: '0', overflow: 'hidden', pointerEvents: 'none', zIndex: '400' } }, parent));
    const durOf = (sc) => ((sc.in || 'cut') === 'cut' ? 0 : (sc.dur || 0.5));
    const raw = (sc, t) => { const dur = durOf(sc); return dur <= 0 ? (t >= sc.at ? 1 : 0) : clamp((t - sc.at) / dur); };
    const progress = (sc, t) => {
      const kind = sc.in || 'cut', x = raw(sc, t);
      if (kind === 'drop' && !sc.ease) return M.springEase(0.1)(x);
      return easeOf(sc.ease || TRANS_EASE[kind] || 'inOut')(x);
    };
    const styleAt = (i, t) => {                    // scene i's look at t, or null when it isn't on screen
      const sc = list[i], nx = list[i + 1];
      if (t < sc.at) return null;
      let v = {};
      if (i > 0 && (sc.in || 'cut') !== 'cut') {
        const uu = progress(sc, t);
        if (uu < 1) v = TRANS[sc.in](uu, 'in', sc, raw(sc, t));
      }
      if (nx && t >= nx.at) {
        const kind = nx.in || 'cut';
        if (t >= nx.at + durOf(nx)) return null;
        const w = TRANS[kind](progress(nx, t), 'out', nx, raw(nx, t));
        v = Object.assign({}, v, w);
      }
      return v;
    };
    const frameRect = () => parent.getBoundingClientRect();
    const measure = (i, t) => {                    // a meta transition's element, where it is on this frame
      const sc = list[i], key = META_MEASURE[sc.in];
      const el = key && sc[key];
      if (!el || i < 1 || t < sc.at || t >= sc.at + durOf(sc)) return;
      const pair = [list[i - 1].el, sc.el];
      pair.forEach((e) => { e.style.display = 'block'; e.style.transform = 'none'; e.style.clipPath = 'none'; });
      const fr = frameRect(), er = el.getBoundingClientRect(), k = fr.width ? C.ctx.w / fr.width : 1;
      sc._rect = { x: (er.left - fr.left) * k, y: (er.top - fr.top) * k, w: er.width * k, h: er.height * k };
      if (sc.in === 'letter') sc._glyph = { box: sc._rect, hole: C.meta.glyph(el) };
    };
    const render = (t) => {
      const dt = 1 / (C.ctx.fps || 30);
      list.forEach((sc, i) => measure(i, t));
      list.forEach((sc, i) => {
        const v = styleAt(i, t);
        if (!v) { sc.el.style.display = 'none'; return; }      // display, not visibility: a child's visibility would show through
        sc.el.style.display = 'block';
        if (sc.el.atmos) sc.el.atmos(t);
        sc.el.style.zIndex = String(v.front ? list.length + 1 + i : i + 1);
        const pv = styleAt(i, t - dt) || v;
        const mb = { x: Math.abs((v.x || 0) - (pv.x || 0)) * shutter, y: Math.abs((v.y || 0) - (pv.y || 0)) * shutter };
        const ds = Math.abs((v.s || 1) - (pv.s || 1));
        if (ds > 0.01) v.blur = Math.max(v.blur || 0, Math.min(30, ds * 60 * (C.ctx.u || 1)));
        styleScene(sc.el, v, mb);
      });
      list.forEach((sc, i) => {                    // the meta transitions' own layer: the playhead, the click's ripples
        const d = DECO[sc.in];
        if (!d || i < 1) return;
        if (!sc._deco) sc._deco = d.build(decoLayer(), sc);
        const x = raw(sc, t);
        if (t < sc.at || x >= 1) {
          if (sc._deco.root) sc._deco.root.style.visibility = 'hidden';
          (sc._deco.rings || []).forEach((e) => { e.style.visibility = 'hidden'; });
          return;
        }
        d.draw(sc._deco, progress(sc, t), x, sc, t);
      });
    };
    const active = (t) => { let k = 0; list.forEach((sc, i) => { if (t >= sc.at) k = i; }); return k; };
    const local = (i, t) => t - list[i].at - durOf(list[i]);
    return { render, active, local, list };
  };
  /** One full-frame scene element to put things in (for C.scenes), with an atmosphere behind by default: o.atmosphere is
   *  C.atmosphere's options, or false for a bare scene (a deliberate choice: an overlay over footage, or a Look that asks
   *  for plainness). C.scenes draws a scene's atmosphere (el.atmos) while it is on screen. */
  C.scene = (parent, o = {}) => {
    const el = M.el('div', { class: o.class, style: Object.assign({ position: 'absolute', inset: '0', overflow: 'hidden' }, o.style || {}) }, parent || C.stage);
    if (o.atmosphere !== false) el.atmos = C.atmosphere(el, o.atmosphere || {});
    return el;
  };
  /** The part of a 9:16 frame no phone app covers, in px: {x0, y0, x1, y1, w, h, cx, cy} and the same relative to the
   *  frame's centre (left, right, top, bottom) for C.place. Default: the union of the apps' covered areas (the top 12%,
   *  the right-hand 14%, the bottom 20%; letitedit_platforms gives each app's own). opts {top, right, bottom, left}
   *  fractions. Readable text and chips stay inside; only decorative pieces cross. */
  C.safe = (o = {}) => {
    const { w, h } = C.ctx;
    const x0 = (o.left == null ? 0.06 : o.left) * w, x1 = (1 - (o.right == null ? 0.14 : o.right)) * w;
    const y0 = (o.top == null ? 0.12 : o.top) * h, y1 = (1 - (o.bottom == null ? 0.2 : o.bottom)) * h;
    return { x0, y0, x1, y1, w: x1 - x0, h: y1 - y0, cx: (x0 + x1) / 2, cy: (y0 + y1) / 2,
      left: x0 - w / 2, right: x1 - w / 2, top: y0 - h / 2, bottom: y1 - h / 2 };
  };
  /** For drafts: the covered areas shaded red over the frame, so a look at the frames shows what crosses them. */
  C.safeGuide = (parent, o = {}) => {
    const r = C.safe(o), { w, h } = C.ctx, box = M.el('div', { style: { position: 'absolute', inset: '0', pointerEvents: 'none', zIndex: '9999' } }, parent || C.stage);
    [[0, 0, w, r.y0], [0, r.y1, w, h - r.y1], [r.x1, r.y0, w - r.x1, r.y1 - r.y0], [0, r.y0, r.x0, r.y1 - r.y0]].forEach(([x, y, ww, hh]) =>
      M.el('div', { style: { position: 'absolute', left: px(x), top: px(y), width: px(ww), height: px(hh), background: 'rgba(255,0,0,0.28)' } }, box));
    return box;
  };

  // ------------------------------------------------------------------ accents in front
  /** A pointer that glides between keys and clicks with a ripple. opts {color 'cream', ring 'teal', size 64 (px at
   *  1080p)}. Returns render(t, keys [{t, x, y, click: true}]) (x, y in px of the parent; holds at each key). */
  C.cursor = (parent, o = {}) => {
    const u = C.ctx.u || 1, S = (o.size || 64) * u;
    const ripples = [0, 1, 2].map(() => M.el('div', { style: { position: 'absolute', left: '0', top: '0', width: px(S * 2.4), height: px(S * 2.4),
      marginLeft: px(-S * 1.2), marginTop: px(-S * 1.2), borderRadius: '50%', border: `${px(4 * u)} solid ${C.color(o.ring || 'teal')}`,
      visibility: 'hidden' } }, parent));
    const cur = M.el('div', { style: { position: 'absolute', left: '0', top: '0', width: px(S), height: px(S), transformOrigin: '8% 6%',
      filter: `drop-shadow(0 ${px(6 * u)} ${px(10 * u)} rgba(0,0,0,0.5))` },
    html: `<svg viewBox="0 0 24 24" width="100%" height="100%"><path d="M3 2 L3 19 L7.6 14.9 L10.6 21.6 L13.6 20.3 L10.7 13.7 L17 13.4 Z" fill="${C.color(o.color || 'cream')}" stroke="${C.color('ink')}" stroke-width="1.3" stroke-linejoin="round"/></svg>` }, parent);
    return (t, keys) => {
      let x = keys[0].x, y = keys[0].y;
      for (let i = 1; i < keys.length; i++) {
        if (t >= keys[i - 1].t) {
          const uu = M.prog(t, keys[i - 1].t + (keys[i - 1].hold || 0), keys[i].t - keys[i - 1].t - (keys[i - 1].hold || 0), keys[i].ease || 'quartInOut');
          x = lerp(keys[i - 1].x, keys[i].x, uu); y = lerp(keys[i - 1].y, keys[i].y, uu);
        }
      }
      if (t >= keys[keys.length - 1].t) { x = keys[keys.length - 1].x; y = keys[keys.length - 1].y; }
      let press = 0, ri = 0;
      ripples.forEach((r) => { r.style.visibility = 'hidden'; });
      for (const k of keys) {
        if (!k.click || t < k.t) continue;
        const d = t - k.t;
        press = Math.max(press, d < 0.18 ? Math.sin(Math.PI * d / 0.18) : 0);
        if (d < 0.6 && ri < ripples.length) {
          const r = ripples[ri++], q = d / 0.6;
          r.style.visibility = 'visible';
          r.style.transform = `translate(${px(k.x)}, ${px(k.y)}) scale(${(0.15 + 0.85 * M.ease.expoOut(q)).toFixed(4)})`;
          r.style.opacity = ((1 - q) * 0.9).toFixed(3);
        }
      }
      cur.style.transform = `translate(${px(x)}, ${px(y)}) scale(${(1 - 0.18 * press).toFixed(4)})`;
    };
  };
  /** A pill badge: {el}. opts {color 'rust', text colour 'cream', font 'body', size 52 (px at 1080p)}. Place it with C.place. */
  C.badge = (parent, str, o = {}) => {
    const u = C.ctx.u || 1;
    const el = C.layer(parent, { style: { padding: `${px(14 * u)} ${px(30 * u)}`, borderRadius: px(999), background: C.color(o.color || 'rust'),
      whiteSpace: 'nowrap', boxShadow: `0 ${px(10 * u)} ${px(30 * u)} rgba(0,0,0,0.4), 0 0 ${px(30 * u)} ${C.alpha(o.color || 'rust', 0.45)}` } });
    el.textContent = str;
    if (C.ctx.style) C.ctx.style(el, o.font || 'body', (o.size || 52) * u);
    el.style.color = C.color(o.textColor || 'cream');
    el.style.fontWeight = String(o.weight || 800);
    return { el };
  };
  /** A ring that bursts out from a point: render(t, at) (place the returned element's parent point with x, y). opts
   *  {color 'rust', size 300 (px at 1080p), x, y (px), width 6}. */
  C.burstRing = (parent, o = {}) => {
    const u = C.ctx.u || 1, S = (o.size || 300) * u;
    const e = M.el('div', { style: { position: 'absolute', left: px((o.x || 0) - S / 2), top: px((o.y || 0) - S / 2), width: px(S), height: px(S),
      borderRadius: '50%', border: `${px((o.width || 6) * u)} solid ${C.color(o.color || 'rust')}`, visibility: 'hidden' } }, parent);
    return (t, at, dur = 0.5) => {
      const q = (t - at) / dur;
      if (q < 0 || q > 1) { e.style.visibility = 'hidden'; return; }
      e.style.visibility = 'visible';
      e.style.transform = `scale(${(0.2 + 1.1 * M.ease.expoOut(q)).toFixed(4)})`;
      e.style.opacity = (1 - q).toFixed(3);
    };
  };
})();
