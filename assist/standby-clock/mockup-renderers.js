/* Kayock Show v0.7 Engineering Clock - three visual mockup renderers.
 *
 * All three keep the proven choreography engine untouched: they render the
 * same plan (props, segment tracks, actor tracks, phases, events) and the same
 * preview settings / priority states.  Art is composited from lightweight PNG
 * sprites that were baked offline on the RTX A2000 (offline-render/).
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory(require('./engine.js'), require('./renderer.js'));
  } else {
    root.KayockMockupRenderers = factory(root.KayockClockEngine, root.KayockClockRenderer);
  }
})(typeof self !== 'undefined' ? self : this, function (Engine, RR) {
  'use strict';

  var W = 480, H = 240;
  // Sprite/background paths in mockup-atlases.js are relative to the script folder.
  // Resolve them against this script's URL so the page can live at /show/engineering-clock
  // while the assets stay under /standby-clock/assets/... (and the preview keeps working).
  var ASSET_BASE = (typeof document !== 'undefined' && document.currentScript && document.currentScript.src)
    ? document.currentScript.src.replace(/[^/]*$/, '')
    : '/standby-clock/';
  var LAYOUT = Engine.LAYOUT;
  var DIGIT_X = LAYOUT.DIGIT_X;
  var DIGIT_Y = LAYOUT.DIGIT_Y;
  var FLOOR_Y = LAYOUT.FLOOR_Y;
  var HATCH_X = LAYOUT.HATCH.x;
  var SEG_RECT = {
    a: [3, 0, 34, 9], b: [31, 3, 9, 31], c: [31, 42, 9, 31], d: [3, 73, 34, 9],
    e: [0, 42, 9, 31], f: [0, 3, 9, 31], g: [3, 34, 34, 8]
  };
  var WEEKDAYS = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
  var MONTHS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];

  var PALETTE_ACCENTS = {
    bridge_amber: { on: '#ffb347', glow: '#ffe0a3', hot: '#fff2c9', text: '#f4e8d4', date: '#d9c4a3', accent: '#7fe3ff', bad: '#e07a3c' },
    starfleet_teal: { on: '#41f0d0', glow: '#c7fff4', hot: '#e6fffb', text: '#e6fffa', date: '#9fe5dc', accent: '#9bf6ff', bad: '#f4d35e' },
    crimson_alert: { on: '#ff6b5e', glow: '#ffd3c9', hot: '#fff0e8', text: '#fff1ec', date: '#e7b0aa', accent: '#ffb199', bad: '#ffd166' },
    mono_green: { on: '#7dff8a', glow: '#d2ffd8', hot: '#effff2', text: '#e9ffec', date: '#9ad9a2', accent: '#b9ffb0', bad: '#5ecf7d' },
    night_blue: { on: '#a8c2ff', glow: '#e0e9ff', hot: '#f4f7ff', text: '#eff4ff', date: '#a9bbeb', accent: '#8fe6ff', bad: '#ffc76b' }
  };

  var STYLES = {
    horology: {
      key: 'horology', title: 'Atelier No. 7', subtitle: 'Miniature clockwork workshop',
      header: 'ATELIER NO. 7 // CLOCKWORK STANDBY',
      bg: '#150f0b', panel: '#1b1410', panelEdge: '#7a5f34', frame: '#cfae63', frameHi: '#eddba0', frameLo: '#4f3d2b',
      text: '#f4e8d4', date: '#d9c4a3', dim: '#8a6f45', hazard: '#e09a3e', badge: '#43b3ae',
      shadow: '#120d0a', glass: '#120d0a', coreOff: '#2a1d16',
      offText: 'ALL PROPS STOWED · AUTOMATONS ON ROUNDS',
      robotPoseReachAt: [0.18, 0.9]
    },
    bay: {
      key: 'bay', title: 'Bay 07', subtitle: 'Cinematic sci-fi engineering bay',
      header: 'STARSHIP KAYOCK // BAY 07 // STANDBY',
      bg: '#05080d', panel: '#08131c', panelEdge: '#1c2a3b', frame: '#586873', frameHi: '#8da3ad', frameLo: '#22304a',
      text: '#d9e6ea', date: '#9fc0cf', dim: '#3d6a7c', hazard: '#c9a83f', badge: '#68c6e8',
      shadow: '#06090d', glass: '#08131c', coreOff: '#0d1f2a',
      offText: 'BAY SECURE · CREW ON ROUNDS',
      robotPoseReachAt: [0.12, 0.9]
    },
    iso: {
      key: 'iso', title: 'Iso Deck', subtitle: 'Isometric cutaway diorama',
      header: 'ISO DECK // KAYOCK STANDBY',
      bg: '#0b1626', panel: '#132235', panelEdge: '#1d2b53', frame: '#c2c3c7', frameHi: '#fff1e8', frameLo: '#2a4a6b',
      text: '#fff1e8', date: '#ffccaa', dim: '#8fb3b8', hazard: '#ffa300', badge: '#29adff',
      shadow: '#132235', glass: '#132235', coreOff: '#1d2b53',
      offText: 'ALL PROPS STOWED · CREW ON ROUNDS',
      robotPoseReachAt: [0.16, 0.88]
    }
  };

  function clamp01(n) { return Math.max(0, Math.min(1, n)); }
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function lerp(a, b, f) { return a + (b - a) * f; }
  function hashStr(s) { var h = 0; for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0; return h; }

  function hexToRgb(hex) {
    var h = String(hex || '#ffffff').replace('#', '');
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }
  function rgba(hex, a) {
    var c = hexToRgb(hex);
    return 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',' + a + ')';
  }
  function hexMix(a, b, f) {
    var ca = hexToRgb(a), cb = hexToRgb(b);
    var r = Math.round(lerp(ca[0], cb[0], f)), g = Math.round(lerp(ca[1], cb[1], f)), bl = Math.round(lerp(ca[2], cb[2], f));
    return 'rgb(' + r + ',' + g + ',' + bl + ')';
  }
  function px(ctx, x, y, w, h, color) {
    ctx.fillStyle = color;
    ctx.fillRect(Math.round(x), Math.round(y), Math.max(1, Math.round(w)), Math.max(1, Math.round(h)));
  }
  function text(ctx, str, x, y, scale, color) { RR.drawText(ctx, String(str), x, y, scale, color); }
  function textW(str, scale) { return String(str).length * 6 * scale - scale; }
  function textC(ctx, str, cx, y, scale, color) { RR.drawText(ctx, String(str), Math.round(cx - textW(str, scale) / 2), y, scale, color); }

  function formatDate(snapshot) {
    var d = snapshot && snapshot.date;
    if (!d) return '';
    return WEEKDAYS[d.getDay()] + ' · ' + MONTHS[d.getMonth()] + ' ' + (d.getDate() < 10 ? '0' + d.getDate() : d.getDate()) + ' · ' + d.getFullYear();
  }
  function formatDateKey(key) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(key || ''));
    if (!m) return '';
    var d = new Date(+m[1], +m[2] - 1, +m[3]);
    return WEEKDAYS[d.getDay()] + ' · ' + MONTHS[d.getMonth()] + ' ' + m[3] + ' · ' + m[1];
  }
  function trackAt(track, t) {
    if (!track || !track.length) return { x: 0, y: 0 };
    if (t <= track[0].t) return { x: track[0].x, y: track[0].y };
    for (var i = 1; i < track.length; i++) {
      if (t <= track[i].t) {
        var a = track[i - 1], b = track[i];
        var f = b.t > a.t ? (t - a.t) / (b.t - a.t) : 1;
        return { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f };
      }
    }
    var last = track[track.length - 1];
    return { x: last.x, y: last.y };
  }
  function sampleActor(actor, t) {
    var kf = actor.track;
    if (!kf.length || t < kf[0].t || t > kf[kf.length - 1].t) return null;
    var prev = kf[0], next = kf[kf.length - 1];
    for (var i = 0; i < kf.length; i++) {
      if (kf[i].t <= t) prev = kf[i];
      if (kf[i].t >= t) { next = kf[i]; break; }
    }
    var f = next.t > prev.t ? (t - prev.t) / (next.t - prev.t) : 0;
    return {
      x: prev.x + (next.x - prev.x) * f,
      y: prev.y + (next.y - prev.y) * f,
      pose: f >= 0.999 ? next.pose : prev.pose,
      facing: prev.facing !== undefined ? prev.facing : (next.facing !== undefined ? next.facing : 1)
    };
  }
  function propExtent(prop, elapsedMs) {
    if (elapsedMs < prop.setupStartMs) return 0;
    if (elapsedMs < prop.setupEndMs) return clamp01((elapsedMs - prop.setupStartMs) / Math.max(1, prop.setupEndMs - prop.setupStartMs));
    if (elapsedMs < prop.foldStartMs) return 1;
    if (elapsedMs < prop.foldEndMs) return 1 - clamp01((elapsedMs - prop.foldStartMs) / Math.max(1, prop.foldEndMs - prop.foldStartMs));
    return 0;
  }
  function findActor(tr, id) {
    for (var i = 0; i < tr.actors.length; i++) if (tr.actors[i].id === id) return tr.actors[i];
    return null;
  }
  function actionsForRole(role) {
    if (role === 'helper') return 'porter';
    if (role === 'sweeper') return 'technician';
    if (role === 'tech') return 'technician';
    return role;
  }
  function poseAction(pose) {
    switch (pose) {
      case 'walk': case 'carry': case 'push': case 'climb': case 'ride':
      case 'work': case 'weld': case 'signal': case 'inspect': case 'operate': case 'cheer':
        return pose;
      default: return 'idle';
    }
  }
  function isoProj(x, y, z) {
    var k = 0.70710678;
    var sx = 240 + (x - z) * k;
    var syUp = -60 - (x + z) * 0.35355339 + y * 0.8660254;
    return { x: sx, y: 240 - syUp };
  }

  // ---------------------------------------------------------------------------
  // Mockup renderer (inherits state machine from the verified classic renderer)
  // ---------------------------------------------------------------------------
  function MockupRenderer(canvas, art) {
    RR.Renderer.call(this, canvas);
    this.art = STYLES[art] ? art : 'bay';
    this.styleCfg = STYLES[this.art];
    this.ready = false;
    this.images = { bg: null, fg: null, atlas: null };
    this.meta = null;
    this.readyPromise = this._loadAssets();
  }

  MockupRenderer.prototype = Object.create(RR.Renderer.prototype);
  MockupRenderer.prototype.constructor = MockupRenderer;

  MockupRenderer.prototype._loadAssets = function () {
    var self = this;
    var assets = (typeof window !== 'undefined' && window.KayockMockupAssets) || null;
    var styleMeta = assets && assets.styles && assets.styles[this.art];
    if (!styleMeta) {
      return Promise.resolve(false);
    }
    this.meta = styleMeta;
    return new Promise(function (resolve) {
      var pending = 3;
      function done() {
        pending--;
        if (pending === 0) {
          self.ready = true;
          // Replay the current instant (a frozen demo / active transition) now that art is ready.
          try { self.redraw(self.transitionElapsed || 0); } catch (e) {}
          resolve(true);
        }
      }
      function load(key, src) {
        var img = new Image();
        img.onload = function () { self.images[key] = img; done(); };
        img.onerror = function () { done(); };
        img.src = /^(?:[a-z]+:)?\//i.test(src) ? src : ASSET_BASE + src;
      }
      load('bg', styleMeta.background.src);
      load('fg', styleMeta.foreground.src);
      load('atlas', styleMeta.atlas.src);
    });
  };

  MockupRenderer.prototype._spriteRect = function (name) {
    if (!this.meta || !this.meta.atlas || !this.meta.atlas.sprites) return null;
    return this.meta.atlas.sprites[name] || null;
  };

  MockupRenderer.prototype._drawSprite = function (ctx, name, x, y, opts) {
    opts = opts || {};
    var r = this._spriteRect(name);
    if (!r || !this.images.atlas) return false;
    ctx.save();
    if (opts.alpha !== undefined) ctx.globalAlpha = opts.alpha;
    if (opts.flip) {
      ctx.translate(Math.round(x), 0);
      ctx.scale(-1, 1);
      ctx.drawImage(this.images.atlas, r.x, r.y, r.w, r.h, -Math.round(r.ax), Math.round(y) - Math.round(r.ay), r.w, r.h);
    } else if (opts.scaleY !== undefined) {
      var sy = opts.scaleY;
      var groundY = Math.round(y);
      ctx.translate(0, groundY);
      ctx.scale(1, sy);
      ctx.translate(0, -groundY);
      ctx.drawImage(this.images.atlas, r.x, r.y, r.w, r.h, Math.round(x) - Math.round(r.ax), groundY - Math.round(r.ay), r.w, r.h);
    } else {
      ctx.drawImage(this.images.atlas, r.x, r.y, r.w, r.h, Math.round(x) - Math.round(r.ax), Math.round(y) - Math.round(r.ay), r.w, r.h);
    }
    ctx.restore();
    return true;
  };

  MockupRenderer.prototype._drawCrew = function (ctx, role, action, frame, x, y, opts) {
    opts = opts || {};
    var atlasRole = actionsForRole(role);
    var name = 'crew/' + atlasRole + '/' + action + '_' + (((frame % 4) + 4) % 4);
    if (!this._spriteRect(name)) name = 'crew/' + atlasRole + '/idle_0';
    return this._drawSprite(ctx, name, x, y, opts);
  };

  // ---------------------------------------------------------------------------
  // Main draw
  // ---------------------------------------------------------------------------
  MockupRenderer.prototype.draw = function (elapsedMs) {
    elapsedMs = elapsedMs || 0;
    var ctx = this.ctx, s = this.settings, tr = this.transition, st = this.styleCfg;
    var art = this.art;
    var acc = PALETTE_ACCENTS[s.palette] || PALETTE_ACCENTS.bridge_amber;
    var anim = s.animation !== 'off';
    var speed = Number(s.animation_speed) || 1;
    var calm = s.animation === 'calm';
    var t = elapsedMs / 1000;
    ctx.imageSmoothingEnabled = false;
    ctx.globalAlpha = 1;
    // Start each frame from a clean canvas: the foreground layer is transparent,
    // so clear first (also removes any loading frame before assets arrive).
    ctx.clearRect(0, 0, W, H);

    var scene = {
      idle: !tr, transition: !!tr, phase: null, phaseLabel: 'STANDBY',
      kind: tr ? tr.kind : null, style: tr ? tr.style : null,
      props: [], actors: [], pieces: [], idleCrew: [], sparks: 0, scans: 0,
      dateText: this.dateText, visualDigits: this.visualDigits.slice(),
      artStyle: art, assetsReady: this.ready, drones: [],
      bayPolish: art === 'bay', eyeCores: art === 'bay' ? 2 : 0
    };

    if (this.ready && this.images.bg) {
      ctx.drawImage(this.images.bg, 0, 0);
    } else {
      px(ctx, 0, 0, W, H, st.bg);
      textC(ctx, 'LOADING ' + st.title.toUpperCase(), W / 2, H / 2 - 4, 2, st.frame);
    }
    if (!this.ready) {
      this.scene = scene;
      return;
    }

    // animated background layers (illuminated conduits, light, gears)
    this.drawBackdropFx(ctx, scene, elapsedMs, t, anim, speed, calm, acc);
    // top gantry with a travelling trolley + task lamp (behind digits)
    this.drawGantry(ctx, scene, elapsedMs, t, anim, speed, acc, tr);

    // header
    px(ctx, 0, 0, W, 15, rgba(st.panel, 0.86));
    px(ctx, 0, 15, W, 1, rgba(st.panelEdge, 0.9));
    if (art === 'bay') {
      for (var hi = 0; hi < 10; hi++) px(ctx, 12 + hi * 48, 5, 3, 3, rgba(acc.accent, 0.55));
    } else if (art === 'horology') {
      for (var hj = 0; hj < 12; hj++) { px(ctx, 4 + hj * 41, 4, 2, 2, st.frameLo); px(ctx, 4 + hj * 41, 8, 2, 2, st.frameLo); }
    } else {
      for (var hk = 0; hk < 16; hk++) px(ctx, 8 + hk * 30, 11, 12, 1, rgba(st.dim, 0.5));
    }
    text(ctx, st.header, 8, 4, 1, st.date);
    var phaseLabel = 'STANDBY';
    if (tr) {
      var ph = tr.phases;
      if (elapsedMs < ph.arriveEndMs) phaseLabel = 'ARRIVE';
      else if (elapsedMs < ph.setupEndMs) phaseLabel = 'SET UP';
      else if (elapsedMs < ph.removalsEndMs) phaseLabel = 'REMOVE';
      else if (elapsedMs < ph.installsEndMs) phaseLabel = 'INSTALL';
      else if (elapsedMs < ph.inspectEndMs) phaseLabel = 'INSPECT';
      else phaseLabel = 'PACK UP';
      scene.phase = phaseLabel;
      scene.phaseLabel = phaseLabel;
    }
    text(ctx, phaseLabel, W - textW(phaseLabel, 1) - 8, 4, 1, tr ? acc.on : st.badge);
    if (art === 'bay' && tr) {
      // Bay 07 phase rail: a steady progress trace ties ARRIVE through PACK UP together.
      var prog = clamp01(elapsedMs / Math.max(1, tr.totalDurationMs));
      px(ctx, 0, 14, W, 1, rgba(st.panelEdge, 0.4));
      px(ctx, 0, 14, Math.round(W * prog), 1, acc.accent);
      px(ctx, Math.round(W * prog) - 2, 13, 3, 3, acc.hot);
    }

    // optional local cards
    if (s.show_temperature) this.drawCard(ctx, 'TEMP', s.temperature_f + '°F', 8, 44, 'thermo', acc);
    if (s.show_humidity) this.drawCard(ctx, 'HUM', s.humidity_pct + '%', 392, 44, 'drop', acc);

    // display panel inner treatment + digits
    this.drawPanelFx(ctx, tr, elapsedMs, t, anim, acc);
    this.drawDigits(ctx, elapsedMs, t, anim, acc, st);

    // date plate
    if (s.show_date && this.dateText) this.drawDatePlate(ctx, st, acc);

    // robot arms (wall/floor side), set dressing, props, crew, pieces, drones
    this.drawRobotArms(ctx, scene, elapsedMs, t, anim, tr, acc);
    this.drawSetDressing(ctx, scene, elapsedMs, t, anim, acc, tr);
    if (tr) this.drawProps(ctx, scene, elapsedMs, acc);
    if (tr && anim) this.drawActors(ctx, scene, elapsedMs, t, speed, calm, acc);
    else if (!tr && anim) this.drawIdleCrew(ctx, scene, t, speed, calm, acc);
    if (tr) this.drawPieces(ctx, scene, elapsedMs, t, acc);
    this.drawDrones(ctx, scene, elapsedMs, t, anim, speed, acc, tr);
    if (tr) this.drawEffects(ctx, scene, elapsedMs, t, anim, speed, acc, calm);

    // foreground layer from the baker (clipped to the scene band so framed
    // edges never cover the header or the footer captions)
    if (this.images.fg) {
      ctx.drawImage(this.images.fg, 0, 16, W, 196, 0, 16, W, 196);
    }

    // captions + trim
    var bottomLeft, bottomRight;
    if (tr) {
      bottomLeft = 'STYLE: ' + tr.style.replace(/_/g, ' ').toUpperCase();
      bottomRight = tr.kind === 'midnight' ? 'WATCH CHANGE' : (tr.kind === 'hour' ? 'SHIFT CHANGE' : 'MINUTE CHANGE');
    } else {
      bottomLeft = st.offText;
      bottomRight = 'STANDBY';
    }
    px(ctx, 0, 213, W, 27, rgba(st.shadow, 0.62));
    px(ctx, 0, 212, W, 1, rgba(st.panelEdge, 0.85));
    text(ctx, bottomLeft, 8, 217, 1, st.date);
    text(ctx, bottomRight, W - textW(bottomRight, 1) - 8, 217, 1, st.badge);
    // style-specific footer trim
    if (art === 'horology') {
      px(ctx, 0, 235, W, 5, st.frameLo);
      for (var fx = 0; fx < W; fx += 16) { px(ctx, fx + 2, 236, 6, 2, st.frame); px(ctx, fx + 2, 236, 2, 1, st.frameHi); }
    } else if (art === 'bay') {
      px(ctx, 0, 235, W, 5, '#0b1117');
      for (var bx = 0; bx < W; bx += 18) { px(ctx, bx, 236, 10, 3, st.hazard); px(ctx, bx + 10, 236, 8, 3, '#1c2a3b'); }
      for (var lx = 6; lx < W; lx += 60) px(ctx, lx, 232, 4, 1, rgba(acc.accent, 0.9));
    } else {
      px(ctx, 0, 235, W, 5, st.panelEdge);
      for (var ix = 4; ix < W; ix += 12) px(ctx, ix, 236, 6, 3, st.frame);
      px(ctx, 0, 234, W, 1, '#0b1626');
    }

    // midnight watch-change soft flash
    if (tr && tr.kind === 'midnight' && anim) {
      var flash = Math.sin(clamp01(elapsedMs / tr.totalDurationMs) * Math.PI) * 0.14;
      if (flash > 0.02) { ctx.globalAlpha = flash; px(ctx, 0, 0, W, H, acc.accent); ctx.globalAlpha = 1; }
    }
    scene.meridiem = this.meridiem;
    this.scene = scene;
  };

  // ---------------------------------------------------------------------------
  // Background FX
  // ---------------------------------------------------------------------------
  MockupRenderer.prototype.drawBackdropFx = function (ctx, scene, elapsedMs, t, anim, speed, calm, acc) {
    var art = this.art, st = this.styleCfg;
    if (!anim) return;
    var S = speed * (calm ? 0.55 : 1);
    var i, phase;
    if (art === 'horology') {
      // warm embers drifting up the side copper pipes
      var pipes = [10, 24, 456, 470];
      for (i = 0; i < 8; i++) {
        phase = ((t * S * 0.12 + i * 0.137) % 1 + 1) % 1;
        var px0 = pipes[i % 4];
        var py0 = 196 - phase * 172;
        ctx.globalAlpha = 0.25 + 0.45 * Math.sin(phase * Math.PI);
        px(ctx, px0 - 1, py0, 2, 3, acc.glow);
        if (i % 2 === 0) px(ctx, px0 + 2, py0 + 3, 1, 2, acc.on);
      }
      ctx.globalAlpha = 1;
      // warm lamp halos at top corners
      for (i = 0; i < 2; i++) {
        var lx = i === 0 ? 118 : 362;
        var pulse = 0.12 + 0.03 * Math.sin(t * S * 1.7 + i);
        ctx.fillStyle = rgba(acc.glow, pulse);
        ctx.beginPath(); ctx.arc(lx, 19, 34, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = rgba(acc.glow, pulse * 0.8);
        ctx.beginPath(); ctx.arc(lx, 19, 16, 0, Math.PI * 2); ctx.fill();
      }
      // gentle steam puffs from the side boilers
      for (i = 0; i < 6; i++) {
        var sx = i < 3 ? 38 : 442;
        phase = ((t * S * 0.22 + (i % 3) * 0.27) % 1 + 1) % 1;
        ctx.globalAlpha = (1 - phase) * 0.22;
        var rad = 2 + phase * 7;
        px(ctx, sx - rad + Math.sin(phase * 6 + i) * 3, 152 - phase * 34, rad * 1.6, rad * 1.2, st.date);
      }
      ctx.globalAlpha = 1;
      // rotating clockwork gears (8 baked rotation frames)
      var gears = [
        ['gear_big_', 58, 86, 1.0, 0.55], ['gear_big_', 424, 82, -0.45, 0.55],
        ['gear_small_', 62, 150, -0.9, 0.7], ['gear_small_', 416, 148, 1.1, 0.7],
        ['gear_small_', 18, 54, 0.7, 0.8], ['gear_small_', 462, 50, -0.8, 0.8],
        ['gear_small_', 86, 40, 1.4, 0.9], ['gear_small_', 394, 38, -1.2, 0.9]
      ];
      for (i = 0; i < gears.length; i++) {
        var g = gears[i];
        var frame = Math.floor((((t * S * g[3] * 0.5) % 1) + 1) % 1 * 8 + i) % 8;
        this._drawSprite(ctx, g[0] + frame, g[1], g[2]);
      }
      // drifting dust motes in the lamp beams
      for (i = 0; i < 10; i++) {
        var mx = (i * 53 + t * S * (4 + (i % 3))) % 480;
        var my = 40 + ((i * 29 + t * S * (2 + (i % 4) * 0.7)) % 130);
        ctx.globalAlpha = 0.18 + 0.14 * Math.sin(t * S + i);
        px(ctx, mx, my, 1, 1, acc.glow);
      }
      ctx.globalAlpha = 1;
    } else if (art === 'bay') {
      // travelling pulses along wall conduits
      var conduits = [44.6, 78.6, 414.6, 448.6];
      for (i = 0; i < 4; i++) {
        var cx = conduits[i];
        for (var k = 0; k < 3; k++) {
          phase = ((t * S * 0.28 + i * 0.23 + k * 0.34) % 1 + 1) % 1;
          var cy = 172 - phase * 142;
          ctx.globalAlpha = 0.35 + 0.55 * Math.sin(phase * Math.PI);
          px(ctx, cx - 1, cy, 2.4, 9, acc.accent);
          px(ctx, cx - 1, cy + 2, 2.4, 4, acc.hot);
        }
      }
      ctx.globalAlpha = 1;
      // reactor core breathing glow
      for (i = 0; i < 2; i++) {
        var rx = i === 0 ? 56 : 424, ry = 108;
        var beat = 0.5 + 0.5 * Math.sin(t * S * 1.8 + i * 1.3);
        var halo = 0.10 + beat * 0.10;
        ctx.fillStyle = rgba(acc.accent, halo);
        ctx.beginPath(); ctx.arc(rx, ry, 28 + beat * 5, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = rgba(acc.glow, halo * 0.8);
        ctx.beginPath(); ctx.arc(rx, ry, 12 + beat * 2, 0, Math.PI * 2); ctx.fill();
      }
      // Bay 07 reactor cores keep their blue eye-like glow. A slow lens gaze
      // and a rare shutter blink keep them alive without flashing or distraction.
      for (i = 0; i < 2; i++) {
        var ex = i === 0 ? 56 : 424, ey = 108;
        var eyeCycle = t * S + i * 2.4;
        var blinkAt = ((eyeCycle % 7.3) + 7.3) % 7.3;
        if (blinkAt > 6.95) {
          px(ctx, ex - 9, ey, 18, 2, '#07121c');
          px(ctx, ex - 5, ey + 2, 10, 1, rgba(acc.glow, 0.35));
        } else {
          var gazeX = Math.round(Math.sin(eyeCycle * 0.55) * 2.4);
          var gazeY = Math.round(Math.cos(eyeCycle * 0.37) * 1.1);
          px(ctx, ex - 4 + gazeX, ey - 2 + gazeY, 8, 5, rgba(acc.accent, 0.72));
          px(ctx, ex - 2 + gazeX, ey - 1 + gazeY, 4, 3, acc.hot);
          px(ctx, ex - 5 + gazeX, ey - 1 + gazeY, 1, 3, st.glass);
          px(ctx, ex + 4 + gazeX, ey - 1 + gazeY, 1, 3, st.glass);
        }
      }
      // drifting dust / sparks in the light shafts
      for (i = 0; i < 14; i++) {
        var dx = (i * 71 + t * S * (5 + (i % 3))) % 480;
        var dy = 30 + ((i * 37 + t * S * (3 + (i % 4))) % 160);
        ctx.globalAlpha = 0.14 + 0.18 * Math.sin(t * S * 1.2 + i);
        px(ctx, dx, dy, 1, 1, i % 3 === 0 ? acc.on : acc.accent);
      }
      ctx.globalAlpha = 1;
      // slow diagonal light shafts (pixel bands, cheap)
      for (i = 0; i < 3; i++) {
        var shx = ((t * S * 4 + i * 170) % 560) - 40;
        ctx.globalAlpha = 0.035 + 0.015 * Math.sin(t * S * 0.8 + i);
        px(ctx, shx, 14, 46, 186, acc.accent);
        px(ctx, shx + 14, 14, 18, 186, acc.hot);
      }
      ctx.globalAlpha = 1;
    } else {
      // iso: energy dashes along the wall conduit strips (projected like the room)
      var L = [];
      for (var zz = -230; zz <= 230; zz += 46) L.push(isoProj(-314.8, 88, zz));
      var R = [];
      for (var xx = -230; xx <= 230; xx += 46) R.push(isoProj(xx, 66, -316));
      for (i = 0; i < 4; i++) {
        phase = ((t * S * 0.32 + i * 0.25) % 1 + 1) % 1;
        var pL = L[Math.floor(phase * (L.length - 1))];
        var pR = R[Math.min(R.length - 1, Math.floor((1 - phase) * (R.length - 1)))];
        ctx.globalAlpha = 0.45 + 0.4 * Math.sin(phase * Math.PI);
        px(ctx, pL.x, pL.y, 4, 3, acc.accent);
        px(ctx, pL.x + 1, pL.y, 2, 2, acc.hot);
        px(ctx, pR.x, pR.y, 4, 3, '#00e436');
        px(ctx, pR.x + 1, pR.y, 2, 2, acc.hot);
      }
      ctx.globalAlpha = 1;
      // wall lamp glow pools
      var lamps = [[isoProj(-308, 96, -190)], [isoProj(-308, 96, 160)], [isoProj(-170, 96, -308)], [isoProj(160, 96, -308)]];
      for (i = 0; i < lamps.length; i++) {
        var lp = lamps[i][0];
        ctx.fillStyle = rgba('#ffec27', 0.10 + 0.03 * Math.sin(t * S * 2.0 + i));
        ctx.beginPath(); ctx.arc(lp.x, lp.y, 18, 0, Math.PI * 2); ctx.fill();
      }
      // bright miniature dust motes
      for (i = 0; i < 12; i++) {
        var ix = (i * 59 + t * S * (4 + (i % 2))) % 480;
        var iy = 70 + ((i * 41 + t * S * (2 + (i % 3))) % 150);
        ctx.globalAlpha = 0.25 + 0.2 * Math.sin(t * S * 1.3 + i);
        px(ctx, ix, iy, 1, 1, i % 4 === 0 ? '#ffec27' : '#fff1e8');
      }
      ctx.globalAlpha = 1;
      // a small rotating brass machine wheel near the front-right corner
      var gf = Math.floor(t * S * 3.2) % 8;
      this._drawSprite(ctx, 'gear_small_' + gf, 452, 186);
    }
  };

  MockupRenderer.prototype.drawGantry = function (ctx, scene, elapsedMs, t, anim, speed, acc, tr, opts) {
    var art = this.art;
    var S = anim ? speed : 0;
    var tx;
    if (tr) {
      var cx = 0, n = 0;
      for (var i = 0; i < tr.changedDigits.length; i++) { cx += DIGIT_X[tr.changedDigits[i]] + 20; n++; }
      cx = n ? cx / n : 240;
      tx = clamp(cx, 118, 362);
      // nudge out of the way while packing up
      var ph = tr.phases;
      if (elapsedMs > ph.inspectEndMs) tx = lerp(tx, tx < 240 ? 96 : 384, clamp01((elapsedMs - ph.inspectEndMs) / Math.max(1, ph.totalDurationMs - ph.inspectEndMs)));
    } else if (anim) {
      tx = 240 + Math.sin(t * S * 0.16) * 92;
    } else {
      tx = 240;
    }
    if (!opts || !opts.skipBeam) this._drawSprite(ctx, 'gantry_beam', 48, 15);
    // trolley rides just under the rail, in front of the room but behind the digits
    var ty = 25;
    this._drawSprite(ctx, 'gantry_trolley', tx, ty);
    if (art === 'bay' && anim) {
      var gbeacon = Math.floor(t * S * 2.6) % 2 === 0;
      if (gbeacon) {
        px(ctx, tx - 10, ty - 2, 3, 2, acc.hot);
        px(ctx, tx + 7, ty - 2, 3, 2, acc.accent);
      }
    }
    // hoist cable + task lamp / hook
    var active = tr && elapsedMs >= tr.phases.setupEndMs * 0.75 && elapsedMs <= tr.phases.foldEndMs;
    var cableLen = active ? 34 : 14;
    if (anim && !active) cableLen = 14 + Math.round((Math.sin(t * S * 1.6) + 1) * 3);
    px(ctx, tx, ty + 8, 1, cableLen, art === 'iso' ? '#1d2b53' : '#17120e');
    // small hook block / lamp
    var hy = ty + 8 + cableLen;
    px(ctx, tx - 3, hy, 6, 4, art === 'bay' ? '#8da3ad' : art === 'horology' ? '#cfae63' : '#fff1e8');
    px(ctx, tx - 1, hy + 1, 2, 2, active ? acc.glow : '#4f3d2b');
    if (active && anim) {
      // downward task glow behind the digits
      var ph2 = tr.phases;
      var strength = 0.10 + 0.04 * Math.sin(t * S * 6);
      if (elapsedMs >= ph2.inspectStartMs && elapsedMs <= ph2.inspectEndMs) strength = 0.14 + 0.05 * Math.sin(t * S * 9);
      ctx.fillStyle = rgba(acc.glow, strength);
      ctx.beginPath();
      ctx.moveTo(tx - 4, hy + 4); ctx.lineTo(tx + 4, hy + 4);
      ctx.lineTo(tx + 26, 172); ctx.lineTo(tx - 26, 172);
      ctx.closePath(); ctx.fill();
    }
  };

  MockupRenderer.prototype.drawPanelFx = function (ctx, tr, elapsedMs, t, anim, acc) {
    var art = this.art, st = this.styleCfg;
    if (art === 'bay') {
      // scanlines across the glass panel
      ctx.globalAlpha = 0.10;
      for (var y = 23; y < 126; y += 3) px(ctx, 104, y, 272, 1, '#68c6e8');
      ctx.globalAlpha = 1;
      // cyan corner brackets
      var corners = [[103, 22, 1, 1], [377, 22, -1, 1], [103, 126, 1, -1], [377, 126, -1, -1]];
      for (var i = 0; i < corners.length; i++) {
        var c = corners[i];
        var bx = c[0], by = c[1], sx = c[2], sy = c[3];
        px(ctx, sx > 0 ? bx : bx - 11, by, 12, 1, rgba(acc.accent, 0.8));
        px(ctx, bx, sy > 0 ? by : by - 11, 1, 12, rgba(acc.accent, 0.8));
      }
      // tiny animated data ticker inside the left margin
      if (anim) {
        for (var k = 0; k < 4; k++) {
          var yy = 34 + k * 18;
          var on = (Math.floor(t * 4 + k) % 3) !== 0;
          px(ctx, 108, yy, 3, on ? 8 : 3, on ? rgba(acc.accent, 0.75) : rgba(acc.accent, 0.25));
        }
      }
    } else if (art === 'horology') {
      // warm inner rim glow and engraved corner filigree
      px(ctx, 102, 22, 276, 1, rgba(st.frameLo, 0.7));
      px(ctx, 102, 22, 1, 104, rgba(st.frameLo, 0.7));
      px(ctx, 377, 22, 1, 104, rgba(st.frameLo, 0.7));
      var cs = [[106, 26, 1, 1], [374, 26, -1, 1], [106, 122, 1, -1], [374, 122, -1, -1]];
      for (var j = 0; j < cs.length; j++) {
        var q = cs[j], qx = q[0], qy = q[1], qsx = q[2], qsy = q[3];
        px(ctx, qsx > 0 ? qx : qx - 8, qy, 8, 1, st.frame);
        px(ctx, qx, qsy > 0 ? qy : qy - 8, 1, 8, st.frame);
        px(ctx, qx, qy, 2, 2, st.frameHi);
      }
    } else {
      // iso: a mounted display screen in the cutaway room corner
      px(ctx, 99, 19, 282, 112, '#1d2b53');
      px(ctx, 101, 21, 278, 108, '#c2c3c7');
      px(ctx, 103, 23, 274, 104, '#132235');
      px(ctx, 103, 23, 274, 2, '#0b1626');
      px(ctx, 103, 125, 274, 2, '#23364f');
      for (var p = 0; p < 4; p++) {
        var px0 = p % 2 === 0 ? 100 : 375, py0 = p < 2 ? 20 : 123;
        px(ctx, px0, py0, 5, 5, st.frameHi);
        px(ctx, px0 + 2, py0 + 2, 1, 1, st.panelEdge);
      }
    }
  };

  // ---------------------------------------------------------------------------
  // Digits, date, cards
  // ---------------------------------------------------------------------------
  MockupRenderer.prototype.drawDigits = function (ctx, elapsedMs, t, anim, acc, st) {
    var art = this.art;
    var colonOn = !anim || !!this.transition || !this.snapshot || (this.snapshot.seconds % 2 === 0);
    // colon
    for (var ci = 0; ci < 2; ci++) {
      var cy0 = ci === 0 ? 58 : 92;
      if (art === 'horology') {
        px(ctx, 234, cy0, 9, 9, st.frameLo);
        px(ctx, 235, cy0 + 1, 7, 7, colonOn ? acc.glow : '#38271c');
        px(ctx, 236, cy0 + 2, 3, 3, colonOn ? acc.hot : '#2a1d16');
        px(ctx, 239, cy0 + 5, 2, 2, st.frameLo);
      } else if (art === 'bay') {
        px(ctx, 236, cy0 + 1, 6, 7, colonOn ? acc.on : '#132533');
        px(ctx, 237, cy0 + 2, 2, 4, colonOn ? acc.hot : '#0d1f2a');
        if (colonOn && anim) { ctx.globalAlpha = 0.25; px(ctx, 233, cy0 - 2, 12, 13, acc.glow); ctx.globalAlpha = 1; }
      } else {
        px(ctx, 234, cy0, 10, 8, st.panelEdge);
        px(ctx, 235, cy0 + 1, 8, 6, colonOn ? acc.on : st.coreOff);
        px(ctx, 236, cy0 + 1, 3, 2, colonOn ? acc.hot : st.coreOff);
      }
    }

    var activeSegs = this.visualSegments || [];
    for (var di = 0; di < 4; di++) {
      var active = activeSegs[di] || [];
      for (var si = 0; si < Engine.ALL_SEGMENTS.length; si++) {
        var seg = Engine.ALL_SEGMENTS[si];
        var on = active.indexOf(seg) !== -1;
        var r = SEG_RECT[seg];
        if (!r) continue;
        var x = DIGIT_X[di] + r[0], y = DIGIT_Y + r[1], w = r[2], h = r[3];
        var vertical = h > w;
        // baked housing frame
        this._drawSprite(ctx, vertical ? 'seg_v' : 'seg_h', x - 2, y - 2);
        if (on) {
          if (art === 'bay') {
            ctx.globalAlpha = anim ? 0.16 + 0.04 * Math.sin(t * 5 + di + si) : 0.16;
            px(ctx, x - 4, y - 4, w + 8, h + 8, acc.glow);
            ctx.globalAlpha = 1;
          }
          px(ctx, x, y, w, h, acc.on);
          if (vertical) {
            px(ctx, x + 1, y + 1, 2, h - 2, acc.hot);
            px(ctx, x + w - 2, y + 1, 1, h - 2, acc.glow);
            px(ctx, x + 2, y + 2, 1, h - 5, acc.glow);
          } else {
            px(ctx, x + 1, y + 1, w - 2, 2, acc.hot);
            px(ctx, x + 1, y + h - 2, w - 2, 1, acc.glow);
            px(ctx, x + 2, y + 1, 1, h - 3, acc.hot);
          }
          if (art === 'horology') {
            // enamel rivet highlight
            px(ctx, x + (vertical ? 4 : 4), y + (vertical ? 4 : 3), 1, 1, st.frameLo);
            px(ctx, x + w - 5, y + h - 4, 1, 1, st.frameLo);
          } else if (art === 'iso') {
            px(ctx, x + 2, y + 2, 2, 1, st.frameHi);
          }
        } else {
          px(ctx, x, y, w, h, art === 'bay' ? '#0b1a24' : st.coreOff);
          px(ctx, x, y, w, 1, rgba('#000000', 0.35));
          if (art === 'horology') px(ctx, x + 1, y + 1, w - 2, 1, '#38271c');
          if (art === 'iso') px(ctx, x + 1, y + 1, w - 2, 1, '#23364f');
        }
      }
    }
    if (this.meridiem) text(ctx, this.meridiem, 357, 107, 2, art === 'horology' ? st.date : acc.accent);
  };

  MockupRenderer.prototype.drawDatePlate = function (ctx, st, acc) {
    var art = this.art;
    var dw = textW(this.dateText, 2);
    var plateW = dw + 18;
    var x = Math.round(W / 2 - plateW / 2), y = 129;
    if (art === 'horology') {
      px(ctx, x - 1, y - 1, plateW + 2, 23, st.frameLo);
      px(ctx, x, y, plateW, 21, '#2a1d16');
      px(ctx, x, y, plateW, 1, st.frameHi);
      px(ctx, x, y + 20, plateW, 1, st.frame);
      px(ctx, x, y, 1, 21, st.frame);
      px(ctx, x + plateW - 1, y, 1, 21, st.frameLo);
      // brass rivets at the ends of the plaque (clear of the date text)
      for (var i = 0; i < 2; i++) {
        var rx = i === 0 ? x + 5 : x + plateW - 5;
        px(ctx, rx - 1, y + 9, 3, 3, st.frameLo);
        px(ctx, rx - 1, y + 9, 2, 2, st.frameHi);
      }
      textC(ctx, this.dateText, W / 2, y + 4, 2, st.date);
    } else if (art === 'bay') {
      px(ctx, x, y, plateW, 21, rgba('#08131c', 0.92));
      px(ctx, x, y, plateW, 2, st.badge);
      px(ctx, x, y + 19, plateW, 2, st.frameLo);
      px(ctx, x - 4, y + 8, 3, 5, acc.accent);
      px(ctx, x + plateW + 1, y + 8, 3, 5, acc.accent);
      textC(ctx, this.dateText, W / 2, y + 4, 2, st.date);
    } else {
      px(ctx, x - 2, y - 1, plateW + 4, 24, st.panelEdge);
      px(ctx, x, y + 1, plateW, 20, st.panel);
      px(ctx, x, y + 1, plateW, 2, st.frameHi);
      px(ctx, x, y + 19, plateW, 2, st.frame);
      px(ctx, x, y + 1, 2, 20, st.frame);
      px(ctx, x + plateW - 2, y + 1, 2, 20, st.frame);
      textC(ctx, this.dateText, W / 2, y + 5, 2, st.date);
    }
  };

  MockupRenderer.prototype.drawCard = function (ctx, label, value, x, y, icon, acc) {
    var st = this.styleCfg, art = this.art;
    var p = st.panel;
    if (art === 'horology') {
      px(ctx, x, y, 80, 42, rgba('#2a1d16', 0.92));
      px(ctx, x, y, 80, 2, st.frame);
      px(ctx, x, y + 40, 80, 2, st.frameLo);
      px(ctx, x, y, 2, 42, st.frame);
      px(ctx, x + 78, y, 2, 42, st.frame);
      px(ctx, x + 4, y + 4, 72, 1, st.frameLo);
    } else if (art === 'bay') {
      px(ctx, x, y, 80, 42, rgba('#08131c', 0.9));
      px(ctx, x, y, 80, 2, st.badge);
      px(ctx, x, y + 40, 80, 2, st.frameLo);
      px(ctx, x, y, 2, 42, st.frame);
      px(ctx, x + 78, y, 2, 42, st.frame);
      px(ctx, x + 74, y + 5, 3, 3, rgba(acc.accent, 0.9));
    } else {
      px(ctx, x, y, 80, 42, st.panel);
      px(ctx, x, y, 80, 2, st.frameHi);
      px(ctx, x, y + 40, 80, 2, st.panelEdge);
      px(ctx, x, y, 2, 42, st.panelEdge);
      px(ctx, x + 78, y, 2, 42, st.panelEdge);
      px(ctx, x + 3, y + 39, 74, 1, st.frameLo);
    }
    text(ctx, label, x + 18, y + 5, 1, st.date);
    if (icon === 'thermo') {
      px(ctx, x + 7, y + 10, 3, 12, acc.accent);
      px(ctx, x + 5, y + 21, 7, 7, acc.on);
      px(ctx, x + 8, y + 12, 1, 9, p);
      px(ctx, x + 7, y + 19, 3, 5, acc.glow);
    } else {
      px(ctx, x + 8, y + 10, 3, 4, acc.accent);
      px(ctx, x + 5, y + 14, 9, 7, acc.accent);
      px(ctx, x + 6, y + 21, 7, 3, acc.accent);
      px(ctx, x + 6, y + 22, 3, 3, p);
      px(ctx, x + 8, y + 13, 1, 3, acc.hot);
    }
    text(ctx, value, x + 16, y + 22, 2, acc.on);
  };

  // ---------------------------------------------------------------------------
  // Set dressing + robot arms
  // ---------------------------------------------------------------------------
  MockupRenderer.prototype.drawRobotArms = function (ctx, scene, elapsedMs, t, anim, tr, acc) {
    var art = this.art;
    var S = anim ? (this.settings.animation_speed || 1) : 1;
    var active = false;
    if (tr) {
      var ph = tr.phases;
      active = elapsedMs >= ph.setupEndMs && elapsedMs <= ph.inspectEndMs;
    }
    var poseL = 'robot_arm_idle', poseR = 'robot_arm_idle';
    if (anim) {
      if (tr) {
        poseL = active ? 'robot_arm_reach' : 'robot_arm_idle';
        poseR = (!active && elapsedMs < tr.phases.packStartMs) ? 'robot_arm_reach' : 'robot_arm_idle';
        if (active) {
          // tiny working shake while reaching
          poseL = (Math.floor(t * S * 1.4) % 4 === 0) ? 'robot_arm_idle' : 'robot_arm_reach';
        }
      } else {
        var cycle = (t * S * 0.11 + 0.2) % 1;
        poseL = cycle < 0.22 ? 'robot_arm_reach' : 'robot_arm_idle';
        var cycle2 = (t * S * 0.09 + 0.7) % 1;
        poseR = cycle2 < 0.18 ? 'robot_arm_reach' : 'robot_arm_idle';
      }
    }
    if (art === 'iso') {
      this._drawSprite(ctx, poseL, 34, 199);
    } else {
      this._drawSprite(ctx, poseL, 25, 200);
      this._drawSprite(ctx, poseR, 455, 200, { flip: true });
    }
  };

  MockupRenderer.prototype.drawSetDressing = function (ctx, scene, elapsedMs, t, anim, acc, tr) {
    var art = this.art, st = this.styleCfg;
    var floor = FLOOR_Y;
    // floor hatch / dock marks
    if (art === 'iso') {
      px(ctx, HATCH_X - 15, floor - 2, 30, 6, '#1d2b53');
      px(ctx, HATCH_X - 13, floor - 1, 26, 4, '#3e7c8c');
      for (var hi = 0; hi < 4; hi++) px(ctx, HATCH_X - 11 + hi * 6, floor, 3, 2, st.frameHi);
    } else if (art === 'bay') {
      px(ctx, HATCH_X - 13, floor - 2, 26, 4, '#08131c');
      px(ctx, HATCH_X - 12, floor - 1, 24, 1, acc.accent);
      for (var hj = 0; hj < 4; hj++) px(ctx, HATCH_X - 10 + hj * 6, floor, 3, 2, st.hazard);
    } else {
      px(ctx, HATCH_X - 13, floor - 2, 26, 4, '#2a1d16');
      px(ctx, HATCH_X - 12, floor - 1, 24, 1, st.frameLo);
      for (var hk = 0; hk < 4; hk++) px(ctx, HATCH_X - 10 + hk * 6, floor, 3, 2, st.frame);
      px(ctx, HATCH_X - 1, floor - 1, 2, 3, st.frameHi);
    }
    // dock pads
    [LAYOUT.DOCK_LEFT.x, LAYOUT.DOCK_RIGHT.x].forEach(function (dx) {
      px(ctx, dx - 16, floor - 1, 32, 3, art === 'iso' ? '#1d2b53' : '#1b1410');
      for (var i = 0; i < 4; i++) px(ctx, dx - 14 + i * 8, floor, 4, 1, st.hazard);
    });

    // shadows under static dressing
    function shadow(x, y, w) {
      ctx.globalAlpha = 0.32;
      px(ctx, x - w / 2, y - 1, w, 3, st.shadow);
      ctx.globalAlpha = 1;
    }
    shadow(LAYOUT.RACK_LEFT.x, floor, 26);
    shadow(LAYOUT.RACK_RIGHT.x, floor, 26);
    shadow(LAYOUT.SCRAP.x, floor, 30);
    this._drawSprite(ctx, 'rack', LAYOUT.RACK_LEFT.x, floor);
    this._drawSprite(ctx, 'rack', LAYOUT.RACK_RIGHT.x, floor);
    this._drawSprite(ctx, 'scrap_bin', LAYOUT.SCRAP.x, floor);
    // scrap pile grows as removed pieces arrive
    var pile = 0;
    if (tr) {
      for (var i = 0; i < tr.ops.length; i++) {
        if (tr.ops[i].action === 'remove' && elapsedMs >= tr.ops[i].scrapAtMs) pile++;
      }
    }
    for (var q = 0; q < Math.min(pile, 8); q++) {
      var col = q % 3 === 0 ? st.hazard : (q % 3 === 1 ? acc.on : st.frame);
      px(ctx, LAYOUT.SCRAP.x - 9 + (q % 4) * 5, floor - 2 - Math.floor(q / 4) * 3, 4, 2, col);
    }
    // parked tool carts (purposeful, ready at the racks)
    shadow(102, floor, 24);
    shadow(378, floor, 24);
    this._drawSprite(ctx, 'tool_cart', 102, floor);
    this._drawSprite(ctx, 'tool_cart', 378, floor);
  };

  // ---------------------------------------------------------------------------
  // Props
  // ---------------------------------------------------------------------------
  MockupRenderer.prototype.drawProps = function (ctx, scene, elapsedMs, acc) {
    var tr = this.transition, st = this.styleCfg, art = this.art;
    var speed = Number(this.settings.animation_speed) || 1;
    var anim = this.settings.animation !== 'off';
    var tSec = elapsedMs / 1000;
    function ease(f) { return f * f * (3 - 2 * f); }
    for (var i = 0; i < tr.props.length; i++) {
      var prop = tr.props[i];
      if (elapsedMs < prop.deployStartMs || elapsedMs > prop.stowEndMs) continue;
      var pos = trackAt(prop.track, elapsedMs);
      var extent = propExtent(prop, elapsedMs);
      var workerActor = findActor(tr, 'worker-' + prop.id);
      var ws = workerActor ? sampleActor(workerActor, elapsedMs) : null;
      var activeWork = elapsedMs >= prop.setupEndMs && elapsedMs <= prop.foldStartMs;
      // ground shadow scales with the prop
      ctx.globalAlpha = 0.34;
      var shadowW = prop.type === 'crane' ? 42 : (prop.type === 'scaffold' ? 40 : 32);
      px(ctx, pos.x - shadowW / 2, FLOOR_Y - 1, shadowW, 3, st.shadow);
      ctx.globalAlpha = 1;
      if (art === 'bay' && anim && ((elapsedMs >= prop.deployStartMs && elapsedMs <= prop.deployEndMs) || (elapsedMs >= prop.foldEndMs && elapsedMs <= prop.stowEndMs))) {
        // rolling gear kicks up cooling dust on the bay floor while it travels
        var dphase = ((elapsedMs * 0.018) % 1 + 1) % 1;
        ctx.globalAlpha = 0.38 * (1 - dphase);
        px(ctx, pos.x - 11 - dphase * 9, FLOOR_Y - 2, 2, 1, st.date);
        px(ctx, pos.x + 9 + dphase * 9, FLOOR_Y - 1, 2, 1, st.date);
        ctx.globalAlpha = 1;
      }
      var topY = pos.y - 48;
      var beaconX = pos.x + 10, beaconY = FLOOR_Y - 100;
      if (prop.type === 'ladder' || prop.type === 'scaffold') {
        if (extent < 0.04) {
          this._drawSprite(ctx, 'prop_' + prop.type + '_folded', pos.x, pos.y);
          topY = pos.y - 16;
          beaconX = pos.x + 12; beaconY = pos.y - 18;
        } else {
          var grow = 0.26 + 0.74 * ease(clamp01(extent));
          this._drawSprite(ctx, 'prop_' + prop.type + '_full', pos.x, pos.y, { scaleY: grow });
          if (prop.type === 'scaffold') {
            if (extent > 0.94 && ws && activeWork) {
              // plank appears right under the engineer's feet on the tower
              var py = Math.round(ws.y + 1);
              var deckCol = art === 'bay' ? '#8da3ad' : art === 'iso' ? '#f6dcb8' : '#7a5f34';
              var deckHi = art === 'bay' ? '#f4d35e' : art === 'iso' ? '#ffa300' : '#eddba0';
              px(ctx, ws.x - 17, py, 34, 4, deckCol);
              px(ctx, ws.x - 17, py, 34, 1, deckHi);
              px(ctx, ws.x - 19, py + 2, 3, 3, st.shadow);
              px(ctx, ws.x + 16, py + 2, 3, 3, st.shadow);
            }
            topY = pos.y - 150 * grow;
            beaconX = pos.x + 22; beaconY = pos.y - 152 * grow;
          } else {
            topY = pos.y - 150 * grow;
            beaconX = pos.x; beaconY = pos.y - 152 * grow;
          }
        }
      } else if (prop.type === 'lift') {
        var baseTopY = pos.y - 13;
        var defaultPlat = pos.y - 54;
        var platY;
        if (extent < 0.04) {
          platY = pos.y - 11;
        } else {
          var target = defaultPlat;
          if (extent > 0.94 && ws && activeWork) target = clamp(ws.y, 54, 182);
          platY = extent >= 0.995 ? target : lerp(pos.y - 11, target, ease(clamp01(extent)));
        }
        // scissor arms drawn between the baked base and deck
        if (platY < pos.y - 18) {
          var armCol = art === 'bay' ? '#8da3ad' : art === 'iso' ? '#fff1e8' : '#cfae63';
          var armDark = art === 'bay' ? '#0b1117' : art === 'iso' ? '#1d2b53' : '#2a1d16';
          ctx.save();
          ctx.lineCap = 'butt';
          for (var pass = 0; pass < 2; pass++) {
            ctx.strokeStyle = pass === 0 ? armDark : armCol;
            ctx.lineWidth = pass === 0 ? 4 : 2;
            ctx.beginPath();
            ctx.moveTo(Math.round(pos.x - 8), Math.round(baseTopY));
            ctx.lineTo(Math.round(pos.x + 7), Math.round(platY + 5));
            ctx.moveTo(Math.round(pos.x + 8), Math.round(baseTopY));
            ctx.lineTo(Math.round(pos.x - 7), Math.round(platY + 5));
            if (platY < pos.y - 70) {
              // extra scissor stage for tall lifts
              var midY = Math.round((baseTopY + platY) / 2);
              ctx.moveTo(Math.round(pos.x - 8), midY);
              ctx.lineTo(Math.round(pos.x + 7), Math.round(platY + 5));
              ctx.moveTo(Math.round(pos.x + 8), midY);
              ctx.lineTo(Math.round(pos.x - 7), Math.round(platY + 5));
            }
            ctx.stroke();
          }
          // centre hydraulic ram
          px(ctx, pos.x, Math.min(baseTopY, platY + 4), 2, Math.abs(baseTopY - (platY + 4)), armDark);
          if (art === 'bay') {
            // hydraulic pressure indicator rises with the deck; pivot lights mark the scissor joints
            var ramTop = Math.round(Math.min(baseTopY, platY + 4));
            var ramH = Math.max(1, Math.round(Math.abs(baseTopY - (platY + 4))));
            px(ctx, pos.x, ramTop + ramH - 3 - (Math.floor(tSec * 4) % 2), 2, 2, acc.accent);
            px(ctx, Math.round(pos.x - 8), Math.round(baseTopY), 2, 2, st.frameHi);
            px(ctx, Math.round(pos.x + 7), Math.round(platY + 5), 2, 2, st.frameHi);
          }
          ctx.restore();
        }
        this._drawSprite(ctx, 'prop_lift_base', pos.x, pos.y);
        this._drawSprite(ctx, 'prop_lift_deck', pos.x, platY);
        topY = platY - 18;
        beaconX = pos.x + 16; beaconY = platY - 21;
      } else {
        // crane: tall lattice mast + jib; hanging basket follows the working engineer
        var state, tipdx, tipdy;
        if (extent < 0.04) { state = 'folded'; tipdx = 28; tipdy = 29; }
        else if (extent < 0.62) { state = 'half'; tipdx = 38; tipdy = 103; }
        else { state = 'full'; tipdx = 40; tipdy = 167; }
        this._drawSprite(ctx, 'prop_crane_' + state, pos.x, pos.y);
        var jibX = pos.x + tipdx, jibY = pos.y - tipdy;
        var basketX, basketY;
        var hanging = (state === 'folded') ? 14 : 26;
        if (extent > 0.6 && ws && activeWork) {
          basketX = clamp(ws.x, pos.x - 26, pos.x + 64);
          basketY = ws.y;
        } else {
          var bob = anim ? Math.sin(elapsedMs * 0.003 * speed + i) * 2 : 0;
          basketX = pos.x + (state === 'folded' ? 18 : 34);
          if (art === 'bay' && anim) basketX += Math.round(Math.sin(elapsedMs * 0.0023 * speed + i * 1.7) * 2);
          basketY = clamp(jibY + hanging + bob, 78, 184);
        }
        // cable from hoist block to the basket yoke
        var cableTop = jibY;
        var cableBottom = basketY - 17;
        if (cableBottom > cableTop) {
          for (var cy2 = Math.round(cableTop); cy2 < Math.round(cableBottom); cy2 += 2) {
            px(ctx, basketX, cy2, 1, 2, art === 'bay' ? '#8da3ad' : art === 'iso' ? '#1d2b53' : '#cfae63');
          }
        }
        this._drawSprite(ctx, 'prop_crane_basket', basketX, basketY);
        topY = pos.y - (state === 'full' ? 166 : state === 'half' ? 101 : 28);
        beaconX = jibX; beaconY = jibY - 3;
      }
      // active beacon pulse
      if (extent > 0.9 && activeWork) {
        var blinkOn = Math.floor(elapsedMs / (art === 'bay' ? 170 : 240) + i) % 2 === 0;
        if (blinkOn) {
          ctx.globalAlpha = 0.85;
          px(ctx, beaconX - 2, beaconY - 2, 4, 4, acc.hot);
          ctx.globalAlpha = 0.3;
          px(ctx, beaconX - 5, beaconY - 5, 10, 10, acc.glow);
          if (art === 'bay') {
            px(ctx, beaconX - 1, beaconY - 9, 2, 2, acc.accent);
            px(ctx, beaconX - 1, beaconY - 12, 2, 1, rgba(acc.glow, 0.45));
          }
          ctx.globalAlpha = 1;
        }
      }
      scene.props.push({ id: prop.id, type: prop.type, digitIndex: prop.digitIndex, x: Math.round(pos.x), y: Math.round(pos.y), extent: Math.round(extent * 100) / 100, folded: extent < 0.04, visible: true, topY: Math.round(topY) });
    }
  };

  // ---------------------------------------------------------------------------
  // Crew
  // ---------------------------------------------------------------------------
  MockupRenderer.prototype.drawActors = function (ctx, scene, elapsedMs, t, speed, calm, acc) {
    var tr = this.transition, st = this.styleCfg;
    var list = [];
    for (var i = 0; i < tr.actors.length; i++) {
      var smp = sampleActor(tr.actors[i], elapsedMs);
      if (!smp) continue;
      list.push({ actor: tr.actors[i], smp: smp });
    }
    list.sort(function (a, b) { return a.smp.y - b.smp.y; });
    var factor = calm ? 1.35 : 1;
    var tFrame = elapsedMs * speed * factor;
    for (var j = 0; j < list.length; j++) {
      var a = list[j].actor, sp = list[j].smp;
      var action = poseAction(sp.pose);
      var hash = hashStr(a.id) % 4;
      var div = (action === 'walk' || action === 'carry' || action === 'push') ? 108 : (action === 'climb' ? 145 : 235);
      var frame = ((Math.floor(tFrame / div) + hash) % 4 + 4) % 4;
      var art = this.art;
      var moving = action === 'walk' || action === 'carry' || action === 'push' || action === 'climb';
      var drawX = sp.x, drawY = sp.y;
      if (art === 'bay') {
        // Bay 07: a one-pixel step lift gives weight to walking poses; haulers
        // settle into the magnetic clamp on alternating carry frames.
        if (moving) drawY -= (frame % 2 === 0 ? 1 : 0);
        if (action === 'carry') drawX += (sp.facing >= 0 ? 1 : -1) * (frame % 2 === 0 ? 1 : 0);
        if (moving && frame % 2 === 1) {
          ctx.globalAlpha = 0.35;
          px(ctx, sp.x - sp.facing * 5, sp.y - 1, 2, 1, st.date);
          ctx.globalAlpha = 1;
        }
      }
      // shadow
      ctx.globalAlpha = 0.34;
      px(ctx, sp.x - 6, sp.y, 12, 2, st.shadow);
      ctx.globalAlpha = 1;
      this._drawCrew(ctx, a.role, action, frame, drawX, drawY, { flip: sp.facing < 0 });
      if (art === 'bay') {
        // Role cues: welders throw a tiny arc, foremen wave a beacon wand,
        // inspectors sweep a lens, operators blink a remote, haulers clamp.
        var hx = sp.x + sp.facing * 9, hy = sp.y - 13;
        if (action === 'weld' || (a.role === 'welder' && action === 'work')) {
          var arc = Math.floor(tFrame / 70) % 3;
          px(ctx, hx, hy, 2, 2, acc.hot);
          if (arc !== 0) {
            px(ctx, hx + sp.facing * 2, hy - 2, 1, 1, acc.glow);
            px(ctx, hx - sp.facing, hy + 2, 1, 1, acc.on);
            px(ctx, hx + sp.facing * 3, hy + 1, 1, 1, acc.hot);
          }
          ctx.globalAlpha = 0.16 + 0.08 * arc;
          px(ctx, hx - 5, hy - 5, 11, 11, acc.glow);
          ctx.globalAlpha = 1;
        } else if (action === 'signal' && a.role === 'foreman') {
          var wy = Math.round(Math.sin(tFrame * 0.009) * 2);
          px(ctx, hx, hy - 3 + wy, 1, 4, acc.accent);
          px(ctx, hx, hy - 5 + wy, 2, 2, acc.hot);
          ctx.globalAlpha = 0.4;
          px(ctx, hx - 2, hy - 7 + wy, 6, 6, acc.glow);
          ctx.globalAlpha = 1;
        } else if (action === 'inspect') {
          var sweep = Math.round(Math.sin(tFrame * 0.006) * 3);
          px(ctx, hx, hy - 5, 2, 2, acc.hot);
          ctx.globalAlpha = 0.45;
          px(ctx, hx + sp.facing * 3, hy - 6 + sweep, 2, 2, acc.accent);
          px(ctx, hx + sp.facing * 6, hy - 5 + sweep * 1.4, 1, 1, acc.glow);
          ctx.globalAlpha = 1;
        } else if (action === 'operate') {
          var blip = Math.floor(tFrame / 140) % 2 === 0;
          px(ctx, hx, hy, 2, 2, blip ? acc.hot : acc.accent);
          if (blip) {
            px(ctx, hx - 1, hy - 4, 1, 2, acc.glow);
            px(ctx, hx + 2, hy - 5, 1, 3, acc.glow);
          }
        } else if (action === 'carry') {
          px(ctx, hx, hy, 2, 2, acc.hot);
          ctx.globalAlpha = 0.32;
          px(ctx, hx - 2, hy - 2, 6, 6, acc.glow);
          ctx.globalAlpha = 1;
        }
      }
      scene.actors.push({ id: a.id, role: a.role, pose: sp.pose, action: action, x: Math.round(sp.x), y: Math.round(sp.y), propId: a.propId, opId: a.opId || null });
    }
  };

  MockupRenderer.prototype.drawIdleCrew = function (ctx, scene, t, speed, calm, acc) {
    var st = this.styleCfg, art = this.art;
    var S = speed * (calm ? 0.55 : 1);
    function loopPos(period, phase, span, start) {
      var cyc = ((t * S / period) + phase) % 1;
      if (cyc < 0) cyc += 1;
      var tri = cyc < 0.5 ? cyc * 2 : (1 - cyc) * 2;
      return { x: start + tri * span, facing: cyc < 0.5 ? 1 : -1 };
    }
    var crew = [];
    var pos = loopPos(16, 0.0, 200, 120);
    crew.push({ id: 'sweeper', role: 'technician', drawRole: 'technician', pose: 'work', x: pos.x, y: FLOOR_Y, facing: pos.facing, prop: 'broom' });
    pos = loopPos(22, 0.35, 150, 150);
    crew.push({ id: 'cart-hauler', role: 'porter', drawRole: 'porter', pose: 'push', x: pos.x, y: FLOOR_Y, facing: pos.facing, prop: 'cart' });
    pos = loopPos(19, 0.62, 130, 180);
    crew.push({ id: 'patrol-foreman', role: 'foreman', drawRole: 'foreman', pose: Math.sin(t * S * 0.5) > 0.3 ? 'signal' : 'walk', x: pos.x, y: FLOOR_Y, facing: pos.facing });
    crew.push({ id: 'rack-tech-left', role: 'technician', drawRole: 'technician', pose: 'work', x: 46, y: FLOOR_Y, facing: 1 });
    crew.push({ id: 'rack-tech-right', role: 'inspector', drawRole: 'inspector', pose: 'inspect', x: 434, y: FLOOR_Y, facing: -1 });
    var roam = Math.sin(t * S * 0.25);
    crew.push({ id: 'roving-tech', role: 'technician', drawRole: 'technician', pose: 'inspect', x: 300 + Math.round(roam * 30), y: FLOOR_Y + Math.round(Math.abs(roam) * 3), facing: roam > 0 ? 1 : -1 });
    for (var i = 0; i < crew.length; i++) {
      var c = crew[i];
      var f = ((Math.floor(t * S * 7 + i * 2) % 4) + 4) % 4;
      var action = poseAction(c.pose);
      var x = c.x, y = c.y;
      if (c.prop === 'cart') {
        var cx = x + c.facing * 20;
        ctx.globalAlpha = 0.32; px(ctx, cx - 11, FLOOR_Y, 22, 2, st.shadow); ctx.globalAlpha = 1;
        this._drawSprite(ctx, 'tool_cart', cx, FLOOR_Y, { flip: c.facing < 0 });
      }
      ctx.globalAlpha = 0.32; px(ctx, x - 6, FLOOR_Y, 12, 2, st.shadow); ctx.globalAlpha = 1;
      this._drawCrew(ctx, c.drawRole, action, f, x, y, { flip: c.facing < 0 });
      if (art === 'bay') {
        // idle bay crew stay purposeful between changes
        if (c.id === 'rack-tech-left') {
          var idleArc = Math.floor(t * S * 9) % 4;
          if (idleArc !== 0) {
            px(ctx, x + 9, FLOOR_Y - 14, 2, 2, acc.hot);
            px(ctx, x + 11, FLOOR_Y - 16, 1, 1, acc.glow);
          }
          ctx.globalAlpha = 0.1 + 0.07 * (idleArc === 0 ? 1 : 0);
          px(ctx, x + 5, FLOOR_Y - 19, 9, 9, acc.glow);
          ctx.globalAlpha = 1;
        } else if (c.id === 'rack-tech-right') {
          var isweep = Math.round(Math.sin(t * S * 2.2) * 4);
          px(ctx, x - 9, FLOOR_Y - 18, 2, 2, acc.hot);
          ctx.globalAlpha = 0.4;
          px(ctx, x - 12, FLOOR_Y - 12 + isweep, 2, 1, acc.accent);
          px(ctx, x - 15, FLOOR_Y - 10 + isweep, 1, 1, acc.glow);
          ctx.globalAlpha = 1;
        } else if (c.id === 'patrol-foreman' && action === 'signal') {
          var fwy = Math.round(Math.sin(t * S * 4) * 2);
          px(ctx, x + c.facing * 9, FLOOR_Y - 23 + fwy, 2, 2, acc.hot);
          ctx.globalAlpha = 0.4;
          px(ctx, x + c.facing * 9 - 2, FLOOR_Y - 25 + fwy, 6, 6, acc.glow);
          ctx.globalAlpha = 1;
        } else if (c.prop === 'cart') {
          ctx.globalAlpha = 0.3;
          px(ctx, x - c.facing * 13, FLOOR_Y - 1, 3, 1, st.date);
          ctx.globalAlpha = 1;
        }
      }
      if (c.prop === 'broom') {
        var bx = x + c.facing * 8;
        px(ctx, bx, FLOOR_Y - 11, 1, 11, art === 'iso' ? '#ab5236' : '#8a6f45');
        px(ctx, bx - 2 + (c.facing < 0 ? -2 : 2), FLOOR_Y - 2, 6, 2, art === 'iso' ? '#ffec27' : st.hazard);
        if (Math.sin(t * S * 5.4) > 0.6) {
          ctx.globalAlpha = 0.35; px(ctx, bx - c.facing * 3, FLOOR_Y - 5, 2, 2, st.date); ctx.globalAlpha = 1;
        }
      }
      scene.idleCrew.push({ id: c.id, role: c.role, pose: c.pose, x: Math.round(x), y: y });
    }
  };

  // ---------------------------------------------------------------------------
  // Travelling segments
  // ---------------------------------------------------------------------------
  MockupRenderer.prototype.drawPieces = function (ctx, scene, elapsedMs, t, acc) {
    var tr = this.transition, st = this.styleCfg, art = this.art;
    if (art === 'bay') {
      // Pre-handoff target brackets pulse at the exact rack or slot point while
      // the crew approaches, so each pickup/detach has a visible cue before motion.
      for (var pi = 0; pi < tr.ops.length; pi++) {
        var pop = tr.ops[pi];
        var pt0 = pop.action === 'remove' ? pop.detachAtMs : pop.pickupAtMs;
        if (elapsedMs < pt0 - 300 || elapsedMs >= pt0) continue;
        var prePoint = trackAt(pop.segmentTrack, pt0);
        var prePulse = 0.35 + 0.4 * Math.sin((elapsedMs - (pt0 - 300)) * 0.05);
        var br = 10 + Math.round((1 - (pt0 - elapsedMs) / 300) * 2);
        ctx.globalAlpha = prePulse;
        px(ctx, prePoint.x - br, prePoint.y - br, br, 1, acc.glow); px(ctx, prePoint.x - br, prePoint.y - br, 1, br, acc.glow);
        px(ctx, prePoint.x, prePoint.y - br, br, 1, acc.glow); px(ctx, prePoint.x, prePoint.y - br, 1, br, acc.glow);
        px(ctx, prePoint.x - br, prePoint.y, br, 1, acc.glow); px(ctx, prePoint.x - br, prePoint.y, 1, br, acc.glow);
        px(ctx, prePoint.x, prePoint.y, br, 1, acc.glow); px(ctx, prePoint.x, prePoint.y, 1, br, acc.glow);
        ctx.globalAlpha = 1;
      }
    }
    for (var i = 0; i < tr.ops.length; i++) {
      var op = tr.ops[i];
      var t0 = op.action === 'remove' ? op.detachAtMs : op.pickupAtMs;
      var t1 = op.action === 'remove' ? op.scrapAtMs : op.attachAtMs;
      if (elapsedMs < t0 || elapsedMs >= t1) continue;
      var pos = trackAt(op.segmentTrack, elapsedMs);
      var r = SEG_RECT[op.segment];
      if (!r) continue;
      var w = r[2], h = r[3];
      var x = Math.round(pos.x - w / 2), y = Math.round(pos.y - h / 2);
      var vertical = h > w;
      var dirx = 0, diry = 0;
      if (art === 'bay') {
        // travel direction drives the clamp trail and handoff brackets
        var prevP = trackAt(op.segmentTrack, Math.max(t0, elapsedMs - 40));
        var ddx = pos.x - prevP.x, ddy = pos.y - prevP.y;
        var dlen = Math.sqrt(ddx * ddx + ddy * ddy);
        if (dlen > 0.01) { dirx = ddx / dlen; diry = ddy / dlen; }
      }
      // soft shadow / glow around the carried piece
      ctx.globalAlpha = op.action === 'install' ? 0.25 : 0.2;
      px(ctx, x - 4, y - 4, w + 8, h + 8, op.action === 'install' ? acc.glow : st.date);
      ctx.globalAlpha = 1;
      // piece frame + bright face
      px(ctx, x - 2, y - 2, w + 4, h + 4, art === 'bay' ? st.frameLo : art === 'iso' ? st.panelEdge : st.frameLo);
      px(ctx, x, y, w, h, op.action === 'install' ? acc.on : st.frame);
      if (vertical) {
        px(ctx, x + 1, y + 1, 2, h - 2, op.action === 'install' ? acc.hot : st.frameHi);
        px(ctx, x + w - 2, y + 1, 1, h - 2, acc.glow);
      } else {
        px(ctx, x + 1, y + 1, w - 2, 2, op.action === 'install' ? acc.hot : st.frameHi);
        px(ctx, x + 1, y + h - 2, w - 2, 1, acc.glow);
      }
      // grip brackets matching the carrier
      px(ctx, x + (vertical ? 0 : 3), y + (vertical ? 3 : 0), 2, 2, st.panelEdge);
      px(ctx, x + w - 2 - (vertical ? 0 : 3), y + h - 2 - (vertical ? 3 : 0), 2, 2, st.panelEdge);
      if (art === 'bay') {
        // Bay 07 segment handling: magnetic clamp bracket, short motion trail,
        // and a scanner line that shows the piece being energised or released.
        var clampCol = op.action === 'install' ? acc.accent : st.hazard;
        for (var trail = 1; trail <= 3; trail++) {
          ctx.globalAlpha = 0.34 / trail;
          px(ctx, pos.x - dirx * (4 + trail * 4) - 1, pos.y - diry * (4 + trail * 4) - 1, 3, 3, clampCol);
        }
        ctx.globalAlpha = 0.88;
        var clampHot = Math.floor(elapsedMs / 120) % 2 === 0;
        var cc = clampHot ? acc.hot : acc.accent;
        px(ctx, x - 3, y - 3, 4, 1, cc);
        px(ctx, x - 3, y - 3, 1, 4, cc);
        px(ctx, x + w - 1, y + h, 4, 1, cc);
        px(ctx, x + w, y + h - 3, 1, 4, cc);
        ctx.globalAlpha = 0.9;
        var scan = (((elapsedMs - t0) / Math.max(1, t1 - t0)) % 1 + 1) % 1;
        if (vertical) px(ctx, x, y + Math.round(scan * Math.max(1, h - 1)), w, 1, op.action === 'install' ? acc.hot : st.hazard);
        else px(ctx, x + Math.round(scan * Math.max(1, w - 1)), y, 1, h, op.action === 'install' ? acc.hot : st.hazard);
        ctx.globalAlpha = 1;
      }
      scene.pieces.push({ id: op.id, action: op.action, digitIndex: op.digitIndex, segment: op.segment, x: Math.round(pos.x), y: Math.round(pos.y), propId: op.propId });
    }
  };

  // ---------------------------------------------------------------------------
  // Maintenance drones
  // ---------------------------------------------------------------------------
  MockupRenderer.prototype.drawDrones = function (ctx, scene, elapsedMs, t, anim, speed, acc, tr) {
    var S = speed * (this.settings.animation === 'calm' ? 0.6 : 1);
    var st = this.styleCfg;
    var positions = [];
    if (!anim) {
      positions.push({ x: 168, y: 162, f: 0, beam: false });
      positions.push({ x: 330, y: 168, f: 0, beam: false });
    } else if (tr) {
      var cx = 0, n = 0;
      for (var i = 0; i < tr.changedDigits.length; i++) { cx += DIGIT_X[tr.changedDigits[i]] + 20; n++; }
      cx = n ? cx / n : 240;
      var ph = tr.phases;
      // drone A escorts the work: arrives with the props, stays above the work zone, leaves with pack-up
      var enter = clamp01(elapsedMs / Math.max(1, ph.arriveEndMs));
      var leave = clamp01((elapsedMs - ph.inspectEndMs) / Math.max(1, ph.totalDurationMs - ph.inspectEndMs));
      var homeX = 128;
      var targetX = lerp(lerp(homeX, clamp(cx, 120, 360), enter), 128, leave);
      var inWork = elapsedMs >= ph.setupEndMs && elapsedMs <= ph.foldEndMs;
      var inspect = elapsedMs >= ph.inspectStartMs && elapsedMs <= ph.inspectEndMs;
      var dy = inWork ? 2.5 * Math.sin(elapsedMs * S * 0.006) : 1.5 * Math.sin(elapsedMs * S * 0.004);
      positions.push({ x: targetX, y: (inspect ? 152 : 162) + dy, f: Math.floor(elapsedMs * S / 95) % 4, beam: inWork, inspect: inspect });
      // drone B circles the rack / depot side
      var then = elapsedMs / 1000 * S;
      positions.push({ x: 72 + Math.sin(then * 0.8) * 24, y: 168 + Math.cos(then * 1.3) * 4, f: Math.floor(then * 10) % 4, beam: false });
    } else {
      var tm = t * S;
      positions.push({ x: 172 + Math.sin(tm * 0.22) * 68, y: 160 + Math.sin(tm * 0.61) * 4, f: Math.floor(tm * 9) % 4, beam: Math.sin(tm * 0.4) > 0.55 });
      positions.push({ x: 306 + Math.cos(tm * 0.17) * 54, y: 168 + Math.sin(tm * 0.9) * 3, f: Math.floor(tm * 9 + 2) % 4, beam: false });
    }
    for (var k = 0; k < positions.length; k++) {
      var d = positions[k];
      if (anim && d.beam) {
        // small scanner cone / floor pool under the drone
        ctx.fillStyle = rgba(acc.accent, d.inspect ? 0.13 : 0.08);
        ctx.beginPath();
        ctx.moveTo(d.x - 4, d.y + 5); ctx.lineTo(d.x + 4, d.y + 5);
        ctx.lineTo(d.x + 18, FLOOR_Y - 2); ctx.lineTo(d.x - 18, FLOOR_Y - 2);
        ctx.closePath(); ctx.fill();
        ctx.globalAlpha = 0.35 + 0.2 * Math.sin(t * 7 + k);
        px(ctx, d.x - 7 + Math.sin(t * 5 + k) * 7, FLOOR_Y - 3, 5, 2, acc.glow);
        ctx.globalAlpha = 1;
      }
      this._drawSprite(ctx, 'drone_' + d.f, d.x, d.y);
      scene.drones.push({ id: 'drone-' + k, x: Math.round(d.x), y: Math.round(d.y), frame: d.f, scanning: !!d.beam });
    }
  };

  // ---------------------------------------------------------------------------
  // Effects: sparks, scrap, pickup, tractor beams, inspection scan
  // ---------------------------------------------------------------------------
  MockupRenderer.prototype.drawEffects = function (ctx, scene, elapsedMs, t, anim, speed, acc, calm) {
    var tr = this.transition, st = this.styleCfg, art = this.art;
    var dur = Math.max(150, 240 * tr.totalDurationMs / tr.requestedDurationMs) / (calm ? 1.2 : 1);
    var i, ev;
    for (i = 0; i < tr.events.length; i++) {
      ev = tr.events[i];
      var dt = elapsedMs - ev.t;
      if (dt < 0 || dt > dur) continue;
      var f = dt / dur, a = 1 - f;
      if (art === 'bay') {
        // Bay 07 handoff ring: every cut, pickup, weld and scrap closes with
        // the same deliberate bracket so phase handoffs read as one action.
        var rr = 8 + f * 16;
        var bl = Math.max(2, Math.round(rr * 0.45));
        ctx.globalAlpha = a * 0.7;
        px(ctx, ev.x - rr, ev.y - rr, bl, 1, acc.hot); px(ctx, ev.x - rr, ev.y - rr, 1, bl, acc.hot);
        px(ctx, ev.x + rr - bl, ev.y - rr, bl, 1, acc.hot); px(ctx, ev.x + rr, ev.y - rr, 1, bl, acc.hot);
        px(ctx, ev.x - rr, ev.y + rr, bl, 1, acc.hot); px(ctx, ev.x + rr, ev.y + rr, 1, bl, acc.hot);
        px(ctx, ev.x + rr, ev.y + rr - bl, 1, bl, acc.hot);
        ctx.globalAlpha = 1;
      }
      if (ev.type === 'cut' || ev.type === 'weld') {
        scene.sparks++;
        var spread = 3 + f * 9;
        ctx.globalAlpha = Math.min(1, a * 1.1);
        px(ctx, ev.x - spread, ev.y - 2, 3, 2, acc.hot);
        px(ctx, ev.x + spread, ev.y - 3, 3, 2, acc.hot);
        px(ctx, ev.x, ev.y - 4 - spread, 2, 2, acc.hot);
        px(ctx, ev.x - 2, ev.y + spread * 0.45, 2, 2, ev.type === 'weld' ? acc.on : acc.bad);
        px(ctx, ev.x + spread * 0.5, ev.y + spread * 0.7, 2, 2, acc.glow);
        ctx.globalAlpha = (1 - f) * 0.42;
        px(ctx, ev.x - 12, ev.y - 8, 24, 16, ev.type === 'weld' ? acc.glow : acc.hot);
        ctx.globalAlpha = 1;
      } else if (ev.type === 'scrap') {
        ctx.globalAlpha = a * 0.85;
        px(ctx, ev.x - 6 - f * 5, ev.y - 2 - f * 7, 4, 3, st.hazard);
        px(ctx, ev.x + 2 + f * 4, ev.y - 1 - f * 10, 3, 2, st.frame);
        ctx.globalAlpha = 1;
      } else if (ev.type === 'pickup') {
        ctx.globalAlpha = a * 0.85;
        px(ctx, ev.x - 9, ev.y - 10 - f * 5, 18, 1, acc.accent);
        px(ctx, ev.x - 5, ev.y - 11 - f * 5, 10, 1, acc.hot);
        ctx.globalAlpha = 1;
      }
    }

    // tractor beams from each hauler to the piece it carries
    for (i = 0; i < tr.actors.length; i++) {
      var actor = tr.actors[i];
      if (!actor.opId) continue;
      var op = null;
      for (var oi = 0; oi < tr.ops.length; oi++) if (tr.ops[oi].id === actor.opId) { op = tr.ops[oi]; break; }
      if (!op) continue;
      var t0 = op.action === 'remove' ? op.detachAtMs : op.pickupAtMs;
      var t1 = op.action === 'remove' ? op.scrapAtMs : op.attachAtMs;
      if (elapsedMs < t0 || elapsedMs >= t1) continue;
      var hs = sampleActor(actor, elapsedMs);
      if (!hs) continue;
      var piecePos = trackAt(op.segmentTrack, elapsedMs);
      var hx = hs.x + hs.facing * 8, hy = hs.y - 14;
      // dotted beam with drifting pixel sparks
      var steps = 7;
      for (var k = 0; k < steps; k++) {
        var ff = ((k + (elapsedMs * speed * 0.004) % 1) / steps);
        if (ff > 1) ff -= 1;
        var bx = lerp(hx, piecePos.x, ff), by = lerp(hy, piecePos.y, ff);
        ctx.globalAlpha = 0.55 + 0.25 * Math.sin(t * 14 + k);
        px(ctx, bx - 1, by - 1, 3, 2, k % 2 ? acc.accent : acc.glow);
      }
      ctx.globalAlpha = 1;
      px(ctx, hx - 2, hy - 2, 4, 4, acc.hot);
      if (art === 'bay') {
        // magnetic clamp lock on the piece + hauler tether lamp
        ctx.globalAlpha = 0.4;
        px(ctx, piecePos.x - 6, piecePos.y - 1, 13, 1, acc.accent);
        px(ctx, piecePos.x - 1, piecePos.y - 6, 1, 13, acc.accent);
        ctx.globalAlpha = 1;
        px(ctx, hx - 1, hy - 1, 2, 2, acc.glow);
      }
    }

    // inspection scan beams from the inspector to each changed digit
    var ph = tr.phases;
    if (elapsedMs >= ph.inspectStartMs && elapsedMs <= ph.inspectEndMs) {
      var insp = null;
      for (i = 0; i < tr.actors.length; i++) if (tr.actors[i].role === 'inspector') { insp = sampleActor(tr.actors[i], elapsedMs); break; }
      if (insp) {
        for (var d = 0; d < tr.changedDigits.length; d++) {
          var di = tr.changedDigits[d];
          var tx = DIGIT_X[di] + 20, ty = 78;
          var sx = insp.x, sy = insp.y - 14;
          scene.scans++;
          // dashed beam travelling from the inspector's scanner to the digit
          for (var seg2 = 0; seg2 < 6; seg2++) {
            var f0 = ((seg2 + ((t * 2.2 + d * 0.2) % 1)) / 6) % 1;
            var f1 = Math.min(1, f0 + 0.055);
            ctx.globalAlpha = 0.35 + 0.25 * Math.sin(t * 9 + seg2);
            px(ctx, lerp(sx, tx, f0), lerp(sy, ty, f0), 2, 2, acc.accent);
            px(ctx, lerp(sx, tx, f1), lerp(sy, ty, f1), 2, 2, acc.glow);
          }
          // sweeping scan bar across the changed digit
          var sweepY = 42 + ((Math.floor(t * 56 + d * 19) % 84));
          ctx.globalAlpha = 0.42 + 0.16 * Math.sin(t * 12 + d);
          px(ctx, tx - 24, sweepY, 48, 1, acc.accent);
          px(ctx, tx - 24, sweepY, 12, 1, acc.hot);
          // target brackets
          var br = 7;
          ctx.globalAlpha = 0.75;
          px(ctx, tx - br - 20, sweepY - br, br, 1, acc.glow); px(ctx, tx - br - 20, sweepY - br, 1, br, acc.glow);
          px(ctx, tx + 20, sweepY - br, br, 1, acc.glow); px(ctx, tx + 20, sweepY - br, 1, br, acc.glow);
          ctx.globalAlpha = 1;
        }
      }
    }
  };

  // ---------------------------------------------------------------------------
  // Method A (RC2): cached static base + dirty-region idle dynamic layer
  // ---------------------------------------------------------------------------
  MockupRenderer.prototype.drawStaticBase = function (ctx) {
    var s = this.settings, st = this.styleCfg, art = this.art;
    var acc = PALETTE_ACCENTS[s.palette] || PALETTE_ACCENTS.bridge_amber;
    var anim = s.animation !== 'off';
    var speed = Number(s.animation_speed) || 1;
    var calm = s.animation === 'calm';
    ctx.imageSmoothingEnabled = false;
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, W, H);
    if (!this.ready || !this.images.bg) {
      px(ctx, 0, 0, W, H, st.bg);
      textC(ctx, 'LOADING ' + st.title.toUpperCase(), W / 2, H / 2 - 4, 2, st.frame);
      return false;
    }
    var scene = {
      idle: true, transition: false, phase: null, phaseLabel: 'STANDBY',
      kind: null, style: null, props: [], actors: [], pieces: [], idleCrew: [],
      sparks: 0, scans: 0, dateText: this.dateText, visualDigits: this.visualDigits.slice(),
      artStyle: art, assetsReady: this.ready, drones: [], bayPolish: art === 'bay',
      eyeCores: art === 'bay' ? 2 : 0
    };
    ctx.drawImage(this.images.bg, 0, 0);
    // Cached ambient backdrop at a deterministic phase. This preserves Bay 07's
    // baked artwork and light treatment without repainting it every idle frame.
    this.drawBackdropFx(ctx, scene, 0, 0, anim, speed, calm, acc);
    this._drawSprite(ctx, 'gantry_beam', 48, 15);
    // header (idle STANDBY label)
    px(ctx, 0, 0, W, 15, rgba(st.panel, 0.86));
    px(ctx, 0, 15, W, 1, rgba(st.panelEdge, 0.9));
    if (art === 'bay') {
      for (var hi = 0; hi < 10; hi++) px(ctx, 12 + hi * 48, 5, 3, 3, rgba(acc.accent, 0.55));
    } else if (art === 'horology') {
      for (var hj = 0; hj < 12; hj++) { px(ctx, 4 + hj * 41, 4, 2, 2, st.frameLo); px(ctx, 4 + hj * 41, 8, 2, 2, st.frameLo); }
    } else {
      for (var hk = 0; hk < 16; hk++) px(ctx, 8 + hk * 30, 11, 12, 1, rgba(st.dim, 0.5));
    }
    text(ctx, st.header, 8, 4, 1, st.date);
    text(ctx, 'STANDBY', W - textW('STANDBY', 1) - 8, 4, 1, st.badge);
    if (s.show_temperature) this.drawCard(ctx, 'TEMP', s.temperature_f + '°F', 8, 44, 'thermo', acc);
    if (s.show_humidity) this.drawCard(ctx, 'HUM', s.humidity_pct + '%', 392, 44, 'drop', acc);
    // Static panel treatment (digits/date are drawn on the transparent overlay).
    this.drawPanelFx(ctx, null, 0, 0, false, acc);
    this.drawSetDressing(ctx, scene, 0, 0, false, acc, null);
    if (this.images.fg) ctx.drawImage(this.images.fg, 0, 16, W, 196, 0, 16, W, 196);
    // Footer captions + style trim. Transition footer is drawn by the full
    // renderer during a change; this is the idle footer.
    px(ctx, 0, 213, W, 27, rgba(st.shadow, 0.62));
    px(ctx, 0, 212, W, 1, rgba(st.panelEdge, 0.85));
    text(ctx, st.offText, 8, 217, 1, st.date);
    text(ctx, 'STANDBY', W - textW('STANDBY', 1) - 8, 217, 1, st.badge);
    if (art === 'horology') {
      px(ctx, 0, 235, W, 5, st.frameLo);
      for (var fx = 0; fx < W; fx += 16) { px(ctx, fx + 2, 236, 6, 2, st.frame); px(ctx, fx + 2, 236, 2, 1, st.frameHi); }
    } else if (art === 'bay') {
      px(ctx, 0, 235, W, 5, '#0b1117');
      for (var bx = 0; bx < W; bx += 18) { px(ctx, bx, 236, 10, 3, st.hazard); px(ctx, bx + 10, 236, 8, 3, '#1c2a3b'); }
      for (var lx = 6; lx < W; lx += 60) px(ctx, lx, 232, 4, 1, rgba(acc.accent, 0.9));
    } else {
      px(ctx, 0, 235, W, 5, st.panelEdge);
      for (var ix = 4; ix < W; ix += 12) px(ctx, ix, 236, 6, 3, st.frame);
      px(ctx, 0, 234, W, 1, '#0b1626');
    }
    scene.meridiem = this.meridiem;
    this.scene = scene;
    return true;
  };

  MockupRenderer.prototype.drawIdleDynamic = function (ctx, elapsedMs) {
    var s = this.settings, art = this.art;
    var acc = PALETTE_ACCENTS[s.palette] || PALETTE_ACCENTS.bridge_amber;
    var anim = s.animation !== 'off';
    var speed = Number(s.animation_speed) || 1;
    var calm = s.animation === 'calm';
    var t = elapsedMs / 1000;
    var scene = {
      idle: true, transition: false, phase: null, phaseLabel: 'STANDBY',
      kind: null, style: null, props: [], actors: [], pieces: [], idleCrew: [],
      sparks: 0, scans: 0, dateText: this.dateText, visualDigits: this.visualDigits.slice(),
      artStyle: art, assetsReady: this.ready, drones: [], bayPolish: art === 'bay',
      eyeCores: art === 'bay' ? 2 : 0
    };
    // Only moving sprites: gantry trolley/cable/lamp (beam is in the base),
    // robot arms, idle crew and maintenance drones. Backdrop FX stays in the
    // cached base; transitions still animate the complete scene.
    this.drawGantry(ctx, scene, elapsedMs, t, anim, speed, acc, null, { skipBeam: true });
    this.drawRobotArms(ctx, scene, elapsedMs, t, anim, null, acc);
    if (anim) this.drawIdleCrew(ctx, scene, t, speed, calm, acc);
    this.drawDrones(ctx, scene, elapsedMs, t, anim, speed, acc, null);
    scene.meridiem = this.meridiem;
    this.scene = scene;
  };


  // ---------------------------------------------------------------------------
  // Method B (RC3): optimized transition layers
  // Cached static transition base + transparent dynamic FX layer + digit-region
  // overlay. Only moving crew, equipment, pieces, drones, effects, phase rail,
  // changed digit regions and the date plate are redrawn during a transition.
  // ---------------------------------------------------------------------------
  MockupRenderer.prototype.drawTransitionBase = function (ctx, tr) {
    var s = this.settings, st = this.styleCfg, art = this.art;
    var acc = PALETTE_ACCENTS[s.palette] || PALETTE_ACCENTS.bridge_amber;
    var anim = s.animation !== 'off';
    var speed = Number(s.animation_speed) || 1;
    var calm = s.animation === 'calm';
    if (!tr) return false;
    ctx.imageSmoothingEnabled = false;
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, W, H);
    if (!this.ready || !this.images.bg) return false;
    var scene = {
      idle: false, transition: true, phase: null, phaseLabel: 'STANDBY',
      kind: tr.kind, style: tr.style, props: [], actors: [], pieces: [], idleCrew: [],
      sparks: 0, scans: 0, dateText: this.dateText, visualDigits: this.visualDigits.slice(),
      artStyle: art, assetsReady: this.ready, drones: [], bayPolish: art === 'bay',
      eyeCores: art === 'bay' ? 2 : 0
    };
    ctx.drawImage(this.images.bg, 0, 0);
    // Cached ambient backdrop (glowing reactors, light, gauges) at a fixed phase.
    this.drawBackdropFx(ctx, scene, 0, 0, anim, speed, calm, acc);
    this._drawSprite(ctx, 'gantry_beam', 48, 15);

    // header background + decorations + title (phase label/rail stay dynamic)
    px(ctx, 0, 0, W, 15, rgba(st.panel, 0.86));
    px(ctx, 0, 15, W, 1, rgba(st.panelEdge, 0.9));
    if (art === 'bay') {
      for (var hi = 0; hi < 10; hi++) px(ctx, 12 + hi * 48, 5, 3, 3, rgba(acc.accent, 0.55));
    } else if (art === 'horology') {
      for (var hj = 0; hj < 12; hj++) { px(ctx, 4 + hj * 41, 4, 2, 2, st.frameLo); px(ctx, 4 + hj * 41, 8, 2, 2, st.frameLo); }
    } else {
      for (var hk = 0; hk < 16; hk++) px(ctx, 8 + hk * 30, 11, 12, 1, rgba(st.dim, 0.5));
    }
    text(ctx, st.header, 8, 4, 1, st.date);

    if (s.show_temperature) this.drawCard(ctx, 'TEMP', s.temperature_f + '°F', 8, 44, 'thermo', acc);
    if (s.show_humidity) this.drawCard(ctx, 'HUM', s.humidity_pct + '%', 392, 44, 'drop', acc);

    // static panel treatment + static set dressing (scrap pile is dynamic)
    this.drawPanelFx(ctx, tr, 0, 0, false, acc);
    this.drawSetDressing(ctx, scene, 0, 0, false, acc, null);
    if (this.images.fg) ctx.drawImage(this.images.fg, 0, 16, W, 196, 0, 16, W, 196);

    // transition footer captions + style trim (constant for the whole change)
    var bottomLeft = 'STYLE: ' + tr.style.replace(/_/g, ' ').toUpperCase();
    var bottomRight = tr.kind === 'midnight' ? 'WATCH CHANGE' : (tr.kind === 'hour' ? 'SHIFT CHANGE' : 'MINUTE CHANGE');
    px(ctx, 0, 213, W, 27, rgba(st.shadow, 0.62));
    px(ctx, 0, 212, W, 1, rgba(st.panelEdge, 0.85));
    text(ctx, bottomLeft, 8, 217, 1, st.date);
    text(ctx, bottomRight, W - textW(bottomRight, 1) - 8, 217, 1, st.badge);
    if (art === 'horology') {
      px(ctx, 0, 235, W, 5, st.frameLo);
      for (var fx = 0; fx < W; fx += 16) { px(ctx, fx + 2, 236, 6, 2, st.frame); px(ctx, fx + 2, 236, 2, 1, st.frameHi); }
    } else if (art === 'bay') {
      px(ctx, 0, 235, W, 5, '#0b1117');
      for (var bx = 0; bx < W; bx += 18) { px(ctx, bx, 236, 10, 3, st.hazard); px(ctx, bx + 10, 236, 8, 3, '#1c2a3b'); }
      for (var lx = 6; lx < W; lx += 60) px(ctx, lx, 232, 4, 1, rgba(acc.accent, 0.9));
    } else {
      px(ctx, 0, 235, W, 5, st.panelEdge);
      for (var ix = 4; ix < W; ix += 12) px(ctx, ix, 236, 6, 3, st.frame);
      px(ctx, 0, 234, W, 1, '#0b1626');
    }
    this.scene = scene;
    return true;
  };

  MockupRenderer.prototype.drawTransitionDynamic = function (ctx, elapsedMs) {
    var tr = this.transition;
    if (!tr) return;
    var s = this.settings, st = this.styleCfg, art = this.art;
    var acc = PALETTE_ACCENTS[s.palette] || PALETTE_ACCENTS.bridge_amber;
    var anim = s.animation !== 'off';
    var speed = Number(s.animation_speed) || 1;
    var calm = s.animation === 'calm';
    var t = elapsedMs / 1000;
    var scene = {
      idle: false, transition: true, phase: null, phaseLabel: 'STANDBY',
      kind: tr.kind, style: tr.style, props: [], actors: [], pieces: [], idleCrew: [],
      sparks: 0, scans: 0, dateText: this.dateText, visualDigits: this.visualDigits.slice(),
      artStyle: art, assetsReady: this.ready, drones: [], bayPolish: art === 'bay',
      eyeCores: art === 'bay' ? 2 : 0
    };
    // moving gantry trolley/lamp (beam is in the cached base)
    this.drawGantry(ctx, scene, elapsedMs, t, anim, speed, acc, tr, { skipBeam: true });
    this.drawRobotArms(ctx, scene, elapsedMs, t, anim, tr, acc);
    // scrap pile growth (static set dressing is in the cached base)
    var pile = 0;
    for (var i = 0; i < tr.ops.length; i++) {
      if (tr.ops[i].action === 'remove' && elapsedMs >= tr.ops[i].scrapAtMs) pile++;
    }
    for (var q = 0; q < Math.min(pile, 8); q++) {
      var col = q % 3 === 0 ? st.hazard : (q % 3 === 1 ? acc.on : st.frame);
      px(ctx, LAYOUT.SCRAP.x - 9 + (q % 4) * 5, FLOOR_Y - 2 - Math.floor(q / 4) * 3, 4, 2, col);
    }
    this.drawProps(ctx, scene, elapsedMs, acc);
    if (anim) this.drawActors(ctx, scene, elapsedMs, t, speed, calm, acc);
    this.drawPieces(ctx, scene, elapsedMs, t, acc);
    this.drawDrones(ctx, scene, elapsedMs, t, anim, speed, acc, tr);
    if (anim) this.drawEffects(ctx, scene, elapsedMs, t, anim, speed, acc, calm);

    // dynamic header phase label + Bay phase rail
    var phaseLabel = 'PACK UP';
    var ph = tr.phases;
    if (elapsedMs < ph.arriveEndMs) phaseLabel = 'ARRIVE';
    else if (elapsedMs < ph.setupEndMs) phaseLabel = 'SET UP';
    else if (elapsedMs < ph.removalsEndMs) phaseLabel = 'REMOVE';
    else if (elapsedMs < ph.installsEndMs) phaseLabel = 'INSTALL';
    else if (elapsedMs < ph.inspectEndMs) phaseLabel = 'INSPECT';
    scene.phase = phaseLabel;
    scene.phaseLabel = phaseLabel;
    text(ctx, phaseLabel, W - textW(phaseLabel, 1) - 8, 4, 1, acc.on);
    if (art === 'bay') {
      var prog = clamp01(elapsedMs / Math.max(1, tr.totalDurationMs));
      px(ctx, 0, 14, W, 1, rgba(st.panelEdge, 0.4));
      px(ctx, 0, 14, Math.round(W * prog), 1, acc.accent);
      px(ctx, Math.round(W * prog) - 2, 13, 3, 3, acc.hot);
    }
    scene.meridiem = this.meridiem;
    this.scene = scene;
  };

  // Draw one digit only (used by the transition digit-region overlay).
  MockupRenderer.prototype.drawDigit = function (ctx, di, elapsedMs, t, anim, acc, st) {
    var art = this.art;
    var activeSegs = this.visualSegments || [];
    var active = activeSegs[di] || [];
    for (var si = 0; si < Engine.ALL_SEGMENTS.length; si++) {
      var seg = Engine.ALL_SEGMENTS[si];
      var on = active.indexOf(seg) !== -1;
      var r = SEG_RECT[seg];
      if (!r) continue;
      var x = DIGIT_X[di] + r[0], y = DIGIT_Y + r[1], w = r[2], h = r[3];
      var vertical = h > w;
      this._drawSprite(ctx, vertical ? 'seg_v' : 'seg_h', x - 2, y - 2);
      if (on) {
        if (art === 'bay') {
          ctx.globalAlpha = anim ? 0.16 + 0.04 * Math.sin(t * 5 + di + si) : 0.16;
          px(ctx, x - 4, y - 4, w + 8, h + 8, acc.glow);
          ctx.globalAlpha = 1;
        }
        px(ctx, x, y, w, h, acc.on);
        if (vertical) {
          px(ctx, x + 1, y + 1, 2, h - 2, acc.hot);
          px(ctx, x + w - 2, y + 1, 1, h - 2, acc.glow);
          px(ctx, x + 2, y + 2, 1, h - 5, acc.glow);
        } else {
          px(ctx, x + 1, y + 1, w - 2, 2, acc.hot);
          px(ctx, x + 1, y + h - 2, w - 2, 1, acc.glow);
          px(ctx, x + 2, y + 1, 1, h - 3, acc.hot);
        }
        if (art === 'horology') {
          px(ctx, x + (vertical ? 4 : 4), y + (vertical ? 4 : 3), 1, 1, st.frameLo);
          px(ctx, x + w - 5, y + h - 4, 1, 1, st.frameLo);
        } else if (art === 'iso') {
          px(ctx, x + 2, y + 2, 2, 1, st.frameHi);
        }
      } else {
        px(ctx, x, y, w, h, art === 'bay' ? '#0b1a24' : st.coreOff);
        px(ctx, x, y, w, 1, rgba('#000000', 0.35));
        if (art === 'horology') px(ctx, x + 1, y + 1, w - 2, 1, '#38271c');
        if (art === 'iso') px(ctx, x + 1, y + 1, w - 2, 1, '#23364f');
      }
    }
  };

  MockupRenderer.prototype.digitRegion = function (di) {
    return { x: DIGIT_X[di] - 8, y: DIGIT_Y - 8, w: 56, h: 98 };
  };

  MockupRenderer.prototype.dateRegion = function () {
    return { x: 92, y: 124, w: 296, h: 34 };
  };

  function createRenderer(canvas, art) {
    var key = STYLES[art] ? art : 'bay';
    return new MockupRenderer(canvas, key);
  }

  return {
    STYLES: STYLES,
    STYLE_ORDER: ['horology', 'bay', 'iso'],
    PALETTE_ACCENTS: PALETTE_ACCENTS,
    MockupRenderer: MockupRenderer,
    createRenderer: createRenderer,
    isoProj: isoProj
  };
});
