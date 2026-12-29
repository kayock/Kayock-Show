/* Kayock Show v0.7.0 Engineering Clock - standby release candidate page controller.
 * Local only. Talks only to the same-origin local hub (/api/standby/*) and stores
 * settings in localStorage plus the hub's mode-0600 JSON file. No AI, no external URLs.
 */
(function () {
  'use strict';

  var E = window.KayockClockEngine;
  var RR = window.KayockClockRenderer;
  var MR = window.KayockMockupRenderers || null;
  var q = new URLSearchParams(window.location.search);
  var STORAGE_KEY = 'kayock.standbyClock.settings.v1';
  var ART_KEY = 'kayock.standbyClock.art.v1';
  var ART_VALID = ['bay', 'horology', 'iso', 'classic'];
  var ART_DEFAULT = 'bay';
  var kioskParam = String(q.get('kiosk') || '').toLowerCase();
  var IS_KIOSK = kioskParam === '1' || kioskParam === 'true' || kioskParam === 'yes';

  function artFromQuery() {
    var a = (q.get('art') || '').toLowerCase();
    if (ART_VALID.indexOf(a) !== -1) return a;
    try {
      var saved = String(window.localStorage.getItem(ART_KEY) || '').toLowerCase();
      if (ART_VALID.indexOf(saved) !== -1) return saved;
    } catch (e) { /* private mode */ }
    return ART_DEFAULT;
  }
  var artStyle = artFromQuery();

  var body = document.body;
  var canvas = document.getElementById('clock');
  var digitsLayer = document.getElementById('digits-layer');
  var overlayCtx = digitsLayer ? digitsLayer.getContext('2d') : null;
  var fxLayer = document.getElementById('fx-layer');
  var fxCtx = fxLayer ? fxLayer.getContext('2d') : null;
  var priorityScreen = document.getElementById('priority-screen');
  var priorityTitle = document.getElementById('priority-title');
  var priorityDetail = document.getElementById('priority-detail');
  var priorityActions = document.getElementById('priority-actions');
  var panel = document.getElementById('settings-panel');
  var toggle = document.getElementById('preview-toggle');
  var statusBox = document.getElementById('status');

  var ACTIVITY_LABELS = {
    wake_word: 'Wake word',
    touch: 'Touchscreen touch',
    voice_response: 'Voice response',
    story: 'Story playback',
    audiobook: 'Audiobook playback',
    timer: 'Timer ringing',
    stop_button: 'Red STOP button'
  };

  function parseLocalDateTime(s) {
    if (typeof s === 'number') return s;
    var m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3}))?)?$/.exec(String(s || ''));
    if (m) {
      return new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] || 0), +(m[7] || 0)).getTime();
    }
    var parsed = Date.parse(String(s));
    return isNaN(parsed) ? Date.now() : parsed;
  }

  function boolParam(name, fallback) {
    if (!q.has(name)) return fallback;
    var v = String(q.get(name)).toLowerCase();
    return v === '1' || v === 'true' || v === 'yes' || v === 'on';
  }

  function loadInitialSettings() {
    var s = E.defaultSettings();
    try {
      var saved = JSON.parse(window.localStorage.getItem(STORAGE_KEY) || 'null');
      if (saved && typeof saved === 'object') s = Object.assign(s, saved);
    } catch (e) { /* private mode or empty storage */ }

    if (q.has('standby')) s.standby_mode = q.get('standby');
    if (q.has('use24h')) s.use_24h = boolParam('use24h', false);
    if (q.has('palette')) s.palette = q.get('palette');
    if (q.has('brightness')) s.brightness = Number(q.get('brightness'));
    if (q.has('animation')) s.animation = q.get('animation');
    if (q.has('speed')) s.animation_speed = Number(q.get('speed'));
    if (q.has('show_date')) s.show_date = boolParam('show_date', true);
    if (q.has('cards')) {
      var cardsOn = boolParam('cards', false);
      s.show_temperature = cardsOn;
      s.show_humidity = cardsOn;
      s.temperature_f = 72;
      s.humidity_pct = 38;
    }
    if (q.has('temp')) { s.show_temperature = true; s.temperature_f = Number(q.get('temp')); }
    if (q.has('humidity')) { s.show_humidity = true; s.humidity_pct = Number(q.get('humidity')); }
    if (q.has('show_temperature')) s.show_temperature = boolParam('show_temperature', false);
    if (q.has('show_humidity')) s.show_humidity = boolParam('show_humidity', false);
    // A Kiosk page is opened by the hub only when Engineering Clock is the
    // selected standby mode. Start in that mode so no native-face flash occurs
    // while the local settings file is fetched.
    if (IS_KIOSK) s.standby_mode = 'engineering_clock';
    return E.normalizeSettings(s);
  }

  var settings = loadInitialSettings();
  var kiosk = IS_KIOSK;
  if (kiosk) body.classList.add('kiosk');

  var clockSource;
  var simParam = q.get('sim');
  if (simParam) {
    clockSource = new E.SimClock(parseLocalDateTime(simParam), Number(q.get('simSpeed') || 1) || 1);
  } else {
    clockSource = new E.ClockSync(Date.now, function () { return performance.now(); }, 60000);
  }

  function makeRenderer() {
    if (artStyle !== 'classic' && MR && MR.STYLES && MR.STYLES[artStyle]) {
      return MR.createRenderer(canvas, artStyle);
    }
    if (artStyle !== 'classic') artStyle = 'classic';
    return new RR.Renderer(canvas);
  }
  var renderer = makeRenderer();
  renderer.setSettings(settings);

  // ---------------- Method A (RC2): cached base + dirty-region idle ----------
  // Layout: the visible canvas holds the cached static base plus only changed
  // sprite regions; a transparent overlay draws digits/date only when they
  // change. RC3 adds Method B for transitions: cached transition base on the
  // main canvas, changed digit regions on the digit overlay, and only moving
  // crew/equipment/effects on a transparent FX layer. Classic keeps the
  // original full renderer.
  var IDLE_FPS = 4;
  var CLASSIC_IDLE_FPS = 3;
  var TRANSITION_FPS_CHOICES = [15, 20, 24];
  var requestedTransitionFps = Number(q.get('transitionFps') || 0);
  // Real-Show benchmark (RC3): 20 fps target gave the lowest frame-interval
  // jitter and delivered ~19.8 fps; 15 and 24 fps showed more pacing jitter.
  var TRANSITION_FPS = TRANSITION_FPS_CHOICES.indexOf(requestedTransitionFps) !== -1 ? requestedTransitionFps : 20;
  var CALM_TRANSITION_FPS = 12;
  var baseCanvas = document.createElement('canvas');
  baseCanvas.width = 480; baseCanvas.height = 240;
  var baseCtx = baseCanvas.getContext('2d');
  var transBaseCanvas = document.createElement('canvas');
  transBaseCanvas.width = 480; transBaseCanvas.height = 240;
  var transBaseCtx = transBaseCanvas.getContext('2d');
  var transLayer = {
    active: false, transition: null, baseReady: false, lastDirty: [], rects: [],
    frames: 0, fullFrames: 0, dirtyRects: 0, dirtyArea: 0, maxDirtyArea: 0,
    totalDirtyArea: 0, digitRedraws: 0, dateRedraws: 0, overlayRedraws: 0,
    digitKeys: ['', '', '', ''], dateText: '', lastElapsed: -1, durations: []
  };
  var layer = {
    baseValid: false, lastDirty: [], dirtyArea: 0, dirtyRects: 0,
    idleFrames: 0, fullFrames: 0, maxDirtyArea: 0, overlayRedraws: 0,
    overlayKey: '', elapsedMs: 0, tracking: false, rects: []
  };
  var tracker = {
    ctx: null, m: { a: 1, b: 0, c: 0, d: 1, e: 0, f: 0 }, stack: [], path: []
  };
  function clampRect(x0, y0, x1, y1) {
    var x = Math.max(0, Math.floor(Math.min(x0, x1)) - 2);
    var y = Math.max(0, Math.floor(Math.min(y0, y1)) - 2);
    var r = Math.min(480, Math.ceil(Math.max(x0, x1)) + 2);
    var b = Math.min(240, Math.ceil(Math.max(y0, y1)) + 2);
    if (r <= x || b <= y) return null;
    return { x: x, y: y, w: r - x, h: b - y };
  }
  function trackPoint(x, y) {
    var m = tracker.m;
    return [m.a * x + m.c * y + m.e, m.b * x + m.d * y + m.f];
  }
  function trackRect(x0, y0, x1, y1) {
    if (!layer.tracking) return;
    var r = clampRect(x0, y0, x1, y1);
    if (r) layer.rects.push(r);
  }
  function trackPathPoint(x, y) {
    if (!layer.tracking) return;
    tracker.path.push(trackPoint(x, y));
  }
  function trackPathBox() {
    if (!layer.tracking || !tracker.path.length) return;
    var minx = 1e9, miny = 1e9, maxx = -1e9, maxy = -1e9;
    for (var i = 0; i < tracker.path.length; i++) {
      if (tracker.path[i][0] < minx) minx = tracker.path[i][0];
      if (tracker.path[i][1] < miny) miny = tracker.path[i][1];
      if (tracker.path[i][0] > maxx) maxx = tracker.path[i][0];
      if (tracker.path[i][1] > maxy) maxy = tracker.path[i][1];
    }
    trackRect(minx, miny, maxx, maxy);
  }
  function installTracker(ctx) {
    if (!ctx || tracker.ctx === ctx) return;
    tracker.ctx = ctx; tracker.stack = []; tracker.path = [];
    tracker.m = { a: 1, b: 0, c: 0, d: 1, e: 0, f: 0 };
    var orig = {};
    ['save', 'restore', 'translate', 'scale', 'fillRect', 'drawImage', 'beginPath',
     'moveTo', 'lineTo', 'closePath', 'fill', 'arc', 'clearRect'].forEach(function (n) {
      orig[n] = ctx[n].bind(ctx);
    });
    ctx.save = function () {
      tracker.stack.push({ a: tracker.m.a, b: tracker.m.b, c: tracker.m.c, d: tracker.m.d, e: tracker.m.e, f: tracker.m.f });
      return orig.save();
    };
    ctx.restore = function () {
      var st = tracker.stack.pop();
      if (st) tracker.m = st;
      return orig.restore();
    };
    ctx.translate = function (x, y) {
      var m = tracker.m;
      m.e += m.a * x + m.c * y; m.f += m.b * x + m.d * y;
      return orig.translate(x, y);
    };
    ctx.scale = function (x, y) {
      var m = tracker.m;
      m.a *= x; m.b *= x; m.c *= y; m.d *= y;
      return orig.scale(x, y);
    };
    ctx.fillRect = function (x, y, w, h) {
      if (layer.tracking) {
        var p0 = trackPoint(x, y), p1 = trackPoint(x + w, y + h);
        trackRect(Math.min(p0[0], p1[0]), Math.min(p0[1], p1[1]), Math.max(p0[0], p1[0]), Math.max(p0[1], p1[1]));
      }
      return orig.fillRect(x, y, w, h);
    };
    ctx.drawImage = function (img, a, b, c, d, e, f, g, h) {
      if (layer.tracking) {
        var dx, dy, dw, dh;
        if (arguments.length <= 3) { dx = a; dy = b; dw = img.width; dh = img.height; }
        else if (arguments.length <= 5) { dx = a; dy = b; dw = c; dh = d; }
        else { dx = e; dy = f; dw = g; dh = h; }
        var q0 = trackPoint(dx, dy), q1 = trackPoint(dx + dw, dy + dh);
        trackRect(Math.min(q0[0], q1[0]), Math.min(q0[1], q1[1]), Math.max(q0[0], q1[0]), Math.max(q0[1], q1[1]));
      }
      return orig.drawImage.apply(null, arguments);
    };
    ctx.beginPath = function () { tracker.path = []; return orig.beginPath(); };
    ctx.moveTo = function (x, y) { trackPathPoint(x, y); return orig.moveTo(x, y); };
    ctx.lineTo = function (x, y) { trackPathPoint(x, y); return orig.lineTo(x, y); };
    ctx.closePath = function () { trackPathBox(); return orig.closePath(); };
    ctx.arc = function (x, y, r, s0, s1, ccw) {
      if (layer.tracking) {
        var sx = Math.sqrt(tracker.m.a * tracker.m.a + tracker.m.b * tracker.m.b);
        var sy = Math.sqrt(tracker.m.c * tracker.m.c + tracker.m.d * tracker.m.d);
        var c = trackPoint(x, y);
        trackRect(c[0] - r * sx, c[1] - r * sy, c[0] + r * sx, c[1] + r * sy);
      }
      return orig.arc(x, y, r, s0, s1, ccw);
    };
    ctx.fill = function () { trackPathBox(); return orig.fill(); };
  }
  function resetTracker() {
    tracker.m.a = 1; tracker.m.b = 0; tracker.m.c = 0; tracker.m.d = 1; tracker.m.e = 0; tracker.m.f = 0;
    tracker.stack.length = 0; tracker.path.length = 0;
  }
  function mergeRects(rects, gap) {
    if (gap === undefined) gap = 6;
    var out = [];
    for (var i = 0; i < rects.length; i++) {
      var r = rects[i], merged = true;
      while (merged) {
        merged = false;
        for (var j = 0; j < out.length; j++) {
          var o = out[j];
          if (!(r.x > o.x + o.w + gap || r.x + r.w + gap < o.x || r.y > o.y + o.h + gap || r.y + r.h + gap < o.y)) {
            var x0 = Math.min(r.x, o.x), y0 = Math.min(r.y, o.y);
            var x1 = Math.max(r.x + r.w, o.x + o.w), y1 = Math.max(r.y + r.h, o.y + o.h);
            r = { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
            out.splice(j, 1);
            merged = true;
            break;
          }
        }
      }
      out.push(r);
    }
    return out;
  }
  function mergeRectsSparse(rects, gap) {
    // Merge only when the union bounding box is close to the sum of the parts,
    // so a chain of small effects never turns into a near-full-canvas clear.
    if (gap === undefined) gap = 2;
    var out = [];
    for (var i = 0; i < rects.length; i++) {
      var r = { x: rects[i].x, y: rects[i].y, w: rects[i].w, h: rects[i].h };
      var merged = true;
      while (merged) {
        merged = false;
        var best = -1, bestArea = 0;
        var rArea = r.w * r.h;
        for (var j = 0; j < out.length; j++) {
          var o = out[j];
          if (r.x > o.x + o.w + gap || r.x + r.w + gap < o.x || r.y > o.y + o.h + gap || r.y + r.h + gap < o.y) continue;
          var x0 = Math.min(r.x, o.x), y0 = Math.min(r.y, o.y);
          var x1 = Math.max(r.x + r.w, o.x + o.w), y1 = Math.max(r.y + r.h, o.y + o.h);
          var area = (x1 - x0) * (y1 - y0);
          if (area <= (rArea + o.w * o.h) * 1.45 + 48 && (best === -1 || area < bestArea)) {
            best = j; bestArea = area;
          }
        }
        if (best !== -1) {
          var b = out[best];
          var nx0 = Math.min(r.x, b.x), ny0 = Math.min(r.y, b.y);
          var nx1 = Math.max(r.x + r.w, b.x + b.w), ny1 = Math.max(r.y + r.h, b.y + b.h);
          r = { x: nx0, y: ny0, w: nx1 - nx0, h: ny1 - ny0 };
          out.splice(best, 1);
          merged = true;
        }
      }
      out.push(r);
    }
    return out;
  }
  function layerEligible() {
    return artStyle !== 'classic' && renderer && typeof renderer.drawStaticBase === 'function' &&
      typeof renderer.drawIdleDynamic === 'function' && !!baseCtx;
  }
  function invalidateBase() {
    layer.baseValid = false; layer.lastDirty = []; layer.overlayKey = '';
  }
  function clearDigitsLayer() {
    if (overlayCtx) overlayCtx.clearRect(0, 0, 480, 240);
    if (digitsLayer) digitsLayer.hidden = true;
  }
  function paletteAccent() {
    var map = (window.KayockMockupRenderers && window.KayockMockupRenderers.PALETTE_ACCENTS) || {};
    return map[settings.palette] || map.bridge_amber || { accent: '#ffb84d', glow: '#ffd88a', hot: '#fff1c2', on: '#ffb84d' };
  }
  function drawDigitsOverlay(force) {
    if (!overlayCtx || !layerEligible() || settings.animation === 'off') return;
    var tr = renderer.transition;
    if (tr) { clearDigitsLayer(); return; }
    var key = (renderer.visualSegments ? JSON.stringify(renderer.visualSegments) : '') + '|' +
      (renderer.getVisualDigits ? renderer.getVisualDigits().join('') : '') + '|' +
      (renderer.dateText || '') + '|' + (renderer.meridiem || '') + '|' +
      (renderer.snapshot ? (renderer.snapshot.seconds % 2) : 0) + '|' +
      settings.show_date + '|' + settings.palette + '|' + settings.use_24h + '|' + artStyle;
    if (!force && key === layer.overlayKey) return;
    layer.overlayKey = key;
    layer.overlayRedraws++;
    overlayCtx.clearRect(0, 0, 480, 240);
    overlayCtx.imageSmoothingEnabled = false;
    overlayCtx.globalAlpha = 1;
    var acc = paletteAccent();
    var st = renderer.styleCfg;
    var t = layer.elapsedMs / 1000;
    if (typeof renderer.drawDigits === 'function') renderer.drawDigits(overlayCtx, layer.elapsedMs, t, true, acc, st);
    if (settings.show_date && renderer.dateText && typeof renderer.drawDatePlate === 'function') renderer.drawDatePlate(overlayCtx, st, acc);
    if (digitsLayer) digitsLayer.hidden = false;
  }
  function drawIdleComposite(r, elapsedMs) {
    if (!layerEligible() || settings.animation === 'off') {
      clearDigitsLayer();
      layer.fullFrames++;
      return r.__origRedraw(elapsedMs);
    }
    if (!layer.baseValid) {
      var ok = r.drawStaticBase(baseCtx);
      if (ok === false) { clearDigitsLayer(); layer.fullFrames++; return r.__origRedraw(elapsedMs); }
      layer.baseValid = true; layer.lastDirty = []; layer.overlayKey = '';
      var ctx0 = r.ctx;
      ctx0.globalAlpha = 1; ctx0.clearRect(0, 0, 480, 240);
      ctx0.drawImage(baseCanvas, 0, 0);
    }
    var ctx = r.ctx;
    // Restore only the previous frame's changed sprite regions from the base.
    for (var i = 0; i < layer.lastDirty.length; i++) {
      var d = layer.lastDirty[i];
      ctx.drawImage(baseCanvas, d.x, d.y, d.w, d.h, d.x, d.y, d.w, d.h);
    }
    layer.rects.length = 0; layer.tracking = true; resetTracker();
    r.drawIdleDynamic(ctx, elapsedMs);
    layer.tracking = false;
    layer.lastDirty = mergeRects(layer.rects);
    var area = 0;
    for (var k = 0; k < layer.lastDirty.length; k++) area += layer.lastDirty[k].w * layer.lastDirty[k].h;
    layer.dirtyArea = area; layer.dirtyRects = layer.lastDirty.length;
    if (area > layer.maxDirtyArea) layer.maxDirtyArea = area;
    layer.elapsedMs = elapsedMs; layer.idleFrames++; animationFrames++;
    if (digitsLayer && digitsLayer.hidden) layer.overlayKey = '';
    drawDigitsOverlay(false);
    return false;
  }
  function transitionLayerEligible(r) {
    return artStyle !== 'classic' && r && typeof r.drawTransitionBase === 'function' &&
      typeof r.drawTransitionDynamic === 'function' && typeof r.drawDigit === 'function' &&
      typeof r.digitRegion === 'function' && !!transBaseCtx && !!fxCtx;
  }
  function deactivateTransitionLayers() {
    transLayer.active = false; transLayer.transition = null; transLayer.baseReady = false;
    transLayer.lastDirty = []; transLayer.rects.length = 0; transLayer.lastElapsed = -1;
    layer.overlayKey = '';
    if (fxCtx) fxCtx.clearRect(0, 0, 480, 240);
    if (fxLayer) fxLayer.hidden = true;
  }
  function prepareTransitionLayers(r, tr, elapsedMs) {
    var ok = r.drawTransitionBase(transBaseCtx, tr);
    if (ok === false) return false;
    var ctx = r.ctx;
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, 480, 240);
    ctx.drawImage(transBaseCanvas, 0, 0);
    // full digits/date once at transition start, then only changed regions
    if (overlayCtx) {
      overlayCtx.clearRect(0, 0, 480, 240);
      overlayCtx.imageSmoothingEnabled = false;
      overlayCtx.globalAlpha = 1;
      var acc = paletteAccent(), st = r.styleCfg;
      var t = elapsedMs / 1000;
      if (typeof r.drawDigits === 'function') r.drawDigits(overlayCtx, elapsedMs, t, true, acc, st);
      if (settings.show_date && r.dateText && typeof r.drawDatePlate === 'function') r.drawDatePlate(overlayCtx, st, acc);
      transLayer.overlayRedraws++;
      for (var di = 0; di < 4; di++) {
        transLayer.digitKeys[di] = (r.visualSegments && r.visualSegments[di]) ? r.visualSegments[di].join(',') : '';
      }
      transLayer.dateText = r.dateText || '';
      if (digitsLayer) digitsLayer.hidden = false;
    }
    if (fxCtx) {
      fxCtx.clearRect(0, 0, 480, 240);
      fxCtx.globalAlpha = 1;
      fxCtx.imageSmoothingEnabled = false;
    }
    if (fxLayer) fxLayer.hidden = false;
    transLayer.active = true; transLayer.transition = tr; transLayer.baseReady = true;
    transLayer.lastDirty = []; transLayer.rects.length = 0; transLayer.lastElapsed = -1;
    return true;
  }
  function drawChangedDigitRegions(r, elapsedMs) {
    if (!overlayCtx || !r.visualSegments) return;
    var acc = paletteAccent(), st = r.styleCfg, t = elapsedMs / 1000;
    for (var di = 0; di < 4; di++) {
      var key = r.visualSegments[di] ? r.visualSegments[di].join(',') : '';
      if (key === transLayer.digitKeys[di]) continue;
      transLayer.digitKeys[di] = key;
      var reg = r.digitRegion(di);
      overlayCtx.save();
      overlayCtx.beginPath();
      overlayCtx.rect(reg.x, reg.y, reg.w, reg.h);
      overlayCtx.clip();
      overlayCtx.clearRect(reg.x, reg.y, reg.w, reg.h);
      overlayCtx.imageSmoothingEnabled = false;
      overlayCtx.globalAlpha = 1;
      r.drawDigit(overlayCtx, di, elapsedMs, t, true, acc, st);
      overlayCtx.restore();
      transLayer.digitRedraws++;
    }
    if (settings.show_date && r.dateText !== transLayer.dateText) {
      transLayer.dateText = r.dateText || '';
      var dr = typeof r.dateRegion === 'function' ? r.dateRegion() : { x: 92, y: 124, w: 296, h: 34 };
      overlayCtx.save();
      overlayCtx.beginPath();
      overlayCtx.rect(dr.x, dr.y, dr.w, dr.h);
      overlayCtx.clip();
      overlayCtx.clearRect(dr.x, dr.y, dr.w, dr.h);
      overlayCtx.imageSmoothingEnabled = false;
      overlayCtx.globalAlpha = 1;
      if (r.dateText && typeof r.drawDatePlate === 'function') r.drawDatePlate(overlayCtx, st, acc);
      overlayCtx.restore();
      transLayer.dateRedraws++;
    }
  }
  function drawTransitionComposite(r, elapsedMs) {
    var tr = r.transition;
    if (!tr || !transitionLayerEligible(r) || settings.animation === 'off' || !r.ready) {
      if (transLayer.active) deactivateTransitionLayers();
      clearDigitsLayer(); layer.fullFrames++;
      return r.__origRedraw(elapsedMs);
    }
    if (!transLayer.active || transLayer.transition !== tr || elapsedMs < transLayer.lastElapsed) {
      if (!prepareTransitionLayers(r, tr, elapsedMs)) {
        deactivateTransitionLayers(); clearDigitsLayer(); layer.fullFrames++;
        return r.__origRedraw(elapsedMs);
      }
    }
    drawChangedDigitRegions(r, elapsedMs);
    // Clear only the FX layer pixels that changed last frame, then redraw only
    // moving crew, equipment, pieces, drones, effects and the phase rail.
    if (fxCtx) {
      if (transLayer.lastDirty.length) {
        for (var di = 0; di < transLayer.lastDirty.length; di++) {
          var d = transLayer.lastDirty[di];
          fxCtx.clearRect(d.x, d.y, d.w, d.h);
        }
      }
      fxCtx.globalAlpha = 1;
      layer.rects.length = 0; layer.tracking = true; resetTracker();
      r.drawTransitionDynamic(fxCtx, elapsedMs);
      layer.tracking = false;
      transLayer.lastDirty = mergeRectsSparse(layer.rects, 2);
      var area = 0;
      for (var k = 0; k < transLayer.lastDirty.length; k++) area += transLayer.lastDirty[k].w * transLayer.lastDirty[k].h;
      transLayer.dirtyArea = area; transLayer.dirtyRects = transLayer.lastDirty.length;
      transLayer.totalDirtyArea += area;
      if (area > transLayer.maxDirtyArea) transLayer.maxDirtyArea = area;
    }
    transLayer.frames++; animationFrames++;
    transLayer.lastElapsed = elapsedMs; transLayer.durations.push(elapsedMs);
    if (transLayer.durations.length > 64) transLayer.durations.shift();
    layer.elapsedMs = elapsedMs;
    return false;
  }
  function installLayerHooks(r) {
    if (!r || r.__layerHooks) return;
    r.__layerHooks = true;
    r.__origRedraw = r.redraw.bind(r);
    r.redraw = function (elapsedMs) {
      if (r.transition) return drawTransitionComposite(r, elapsedMs);
      if (transLayer.active) deactivateTransitionLayers();
      if (!layerEligible() || settings.animation === 'off') {
        clearDigitsLayer(); layer.fullFrames++;
        return r.__origRedraw(elapsedMs);
      }
      return drawIdleComposite(r, elapsedMs);
    };
    var origSet = r.setSettings.bind(r);
    r.setSettings = function (next) {
      invalidateBase();
      if (transLayer.active) deactivateTransitionLayers();
      return origSet(next);
    };
    installTracker(r.ctx);
    if (fxCtx) installTracker(fxCtx);
  }
  installLayerHooks(renderer);

  var snapshot = null;
  var tickTimer = null;
  var rafId = null;
  var loopActive = false;
  var lastFrameTs = 0;
  var nextTransitionDue = 0;
  var idleOrigin = 0;
  var paused = false;
  var transitionsStarted = 0;
  var transitionsFinished = 0;
  var animationFrames = 0;
  var tickCount = 0;
  var lastPlan = null;

  function applyBrightness() {
    var factor = 0.2 + 0.8 * (settings.brightness / 100);
    canvas.style.filter = 'brightness(' + factor.toFixed(2) + ')';
    if (digitsLayer) digitsLayer.style.filter = 'brightness(' + factor.toFixed(2) + ')';
    if (fxLayer) fxLayer.style.filter = 'brightness(' + factor.toFixed(2) + ')';
  }
  applyBrightness();

  // ---------------- Local hub settings sync (same-origin only) ----------------
  var serverVersion = 0;
  var serverReachable = false;
  var serverApplying = false;
  var pushTimer = null;
  var localPriorityLatch = false;

  function mapServerSettings(srv) {
    if (!srv || typeof srv !== 'object') return null;
    var out = {
      standby_mode: srv.mode,
      art_style: srv.art_style,
      use_24h: srv.use_24h,
      palette: srv.palette,
      brightness: srv.brightness,
      animation: srv.animation,
      animation_speed: srv.animation_speed,
      show_date: srv.show_date,
      show_temperature: srv.show_temperature,
      show_humidity: srv.show_humidity,
      temperature_f: srv.temperature_f,
      humidity_pct: srv.humidity_pct
    };
    return out;
  }

  function pushSettings() {
    if (!serverReachable || serverApplying) return;
    if (pushTimer) clearTimeout(pushTimer);
    pushTimer = setTimeout(function () {
      pushTimer = null;
      var payload = Object.assign({}, settings, { art_style: artStyle });
      var body = JSON.stringify(payload);
      fetch('/api/standby/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body, cache: 'no-store' })
        .then(function (r) { return r.json(); })
        .then(function (data) {
          if (data && data.ok) {
            serverVersion = data.settings_version || serverVersion;
            if (data.runtime) syncRuntime(data.runtime);
          }
          updateStatus(controller.snapshot());
        })
        .catch(function () { serverReachable = false; });
    }, 140);
  }

  function pushInterrupt(source) {
    if (!serverReachable) return;
    fetch('/api/standby/interrupt', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ source: source }), cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (data) { if (data && data.status && data.status.runtime) syncRuntime(data.status.runtime); })
      .catch(function () { serverReachable = false; });
  }

  function syncRuntime(rt) {
    if (!rt || typeof rt !== 'object') return;
    if (settings.standby_mode !== 'engineering_clock') return;
    var snap = controller.snapshot();
    if (rt.visible === false && rt.blocker) {
      var src = rt.top_priority;
      var known = ['stop_button', 'wake_word', 'touch', 'voice_response', 'timer', 'story', 'audiobook'];
      if (known.indexOf(src) === -1) src = 'voice_response';
      localPriorityLatch = true;
      if (snap.active.indexOf(src) === -1) controller.interrupt(src);
    } else if (rt.visible === true && !rt.blocker && localPriorityLatch) {
      localPriorityLatch = false;
      controller.clearAll();
    }
  }

  function applyServerConfig(data) {
    if (!data || !data.ok || !data.settings) return;
    serverReachable = true;
    serverVersion = data.settings_version || serverVersion;
    var mapped = mapServerSettings(data.settings);
    serverApplying = true;
    try {
      applySettings(mapped || {});
      // An explicit ?art= query is a local review override and is not overwritten by the hub.
      if (!q.has('art') && mapped && mapped.art_style && mapped.art_style !== artStyle && ART_VALID.indexOf(mapped.art_style) !== -1) {
        applyArtStyle(mapped.art_style);
      }
    } finally {
      serverApplying = false;
    }
    var remoteMode = data.settings.mode;
    // Keep the controller in the hub's selected mode even when the local
    // preview parameters asked for something else before sync.
    if (!q.has('standby') && remoteMode && remoteMode !== settings.standby_mode) {
      settings.standby_mode = remoteMode;
      controller.selectMode(remoteMode);
      syncUI();
    }
    if (data.runtime) syncRuntime(data.runtime);
    updateStatus(controller.snapshot());
  }

  function pollServerConfig(initial) {
    fetch('/api/standby/config', { cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        serverReachable = true;
        var version = data.settings_version || 0;
        // Deterministic demo/freeze review frames are controlled by their query
        // and must not be reset by the periodic settings poll.
        if (q.has('demo') || boolParam('freeze', false)) {
          serverVersion = version;
          updateStatus(controller.snapshot());
          return;
        }
        if (initial || version !== serverVersion) {
          applyServerConfig(data);
        } else if (data.runtime) {
          syncRuntime(data.runtime);
          updateStatus(controller.snapshot());
        }
      })
      .catch(function () { serverReachable = false; updateStatus(controller.snapshot()); });
  }

  function stopLoops() {
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
    if (tickTimer !== null) {
      clearTimeout(tickTimer);
      tickTimer = null;
    }
    loopActive = false;
  }

  function scheduleTick(nowMs) {
    if (tickTimer !== null) clearTimeout(tickTimer);
    tickTimer = null;
    if (paused || !controller.snapshot().clockVisible) return;
    var delay = E.nextSecondDelay(nowMs);
    tickTimer = setTimeout(function () {
      tickTimer = null;
      tick();
    }, delay + 6);
  }

  function tick() {
    tickCount++;
    var nowMs = clockSource.now();
    var fmt = E.formatTime(new Date(nowMs), settings.use_24h);
    if (!snapshot) {
      snapshot = fmt;
      renderer.transition = null;
      renderer.setSnapshot(fmt);
    } else {
      var changed = fmt.digits.join('') !== snapshot.digits.join('') ||
        fmt.dateKey !== snapshot.dateKey || fmt.meridiem !== snapshot.meridiem ||
        fmt.use24h !== snapshot.use24h;
      if (changed) {
        var prev = snapshot;
        snapshot = fmt;
        var plan = E.planTransition(prev, fmt, {
          animationMode: settings.animation,
          speed: settings.animation_speed
        });
        lastPlan = plan;
        if (plan) {
          transitionsStarted++;
          renderer.startTransition(plan, performance.now(), fmt);
          ensureLoop();
        } else {
          renderer.setSnapshot(fmt);
        }
      } else {
        // Same minute: keep colon/seconds current with a cheap redraw only when
        // the animation loop is not already drawing.
        renderer.snapshot = fmt;
        if (!rafId) renderer.redraw(0);
      }
    }
    scheduleTick(nowMs);
  }

  function ensureLoop() {
    if (paused) return;
    if (settings.animation === 'off') return;
    if (!controller.snapshot().clockVisible) return;
    if (rafId !== null) return;
    lastFrameTs = 0; nextTransitionDue = 0;
    loopActive = true;
    rafId = requestAnimationFrame(frame);
  }

  function frame(ts) {
    rafId = null;
    if (paused || settings.animation === 'off' || !controller.snapshot().clockVisible) {
      loopActive = false;
      return;
    }
    // RC2 idle cadence: 4 fps for Method A themes (3 fps for the legacy
    // classic full redraw) while idle; transitions keep 24 fps (12 fps calm)
    // for full choreography and transition footer.
    var idleCadence = !renderer.transition && settings.animation !== 'off';
    var idleRate = artStyle === 'classic' ? CLASSIC_IDLE_FPS : IDLE_FPS;
    var activeRate = idleCadence ? idleRate : (settings.animation === 'calm' ? CALM_TRANSITION_FPS : TRANSITION_FPS);
    var minDelta = 1000 / activeRate;
    var drawNowFrame = false;
    if (idleCadence) {
      nextTransitionDue = 0;
      if (!lastFrameTs || (ts - lastFrameTs) >= (minDelta - 1.5)) {
        lastFrameTs = ts; drawNowFrame = true;
      }
    } else {
      // Evenly paced transition cadence: fixed deadline grid, with a small
      // catch allowance for rAF timestamp rounding. No drift chasing 60 fps.
      if (!nextTransitionDue || nextTransitionDue < ts - minDelta) nextTransitionDue = ts;
      if (ts + 2 >= nextTransitionDue) {
        lastFrameTs = ts; drawNowFrame = true;
        nextTransitionDue += minDelta;
        if (nextTransitionDue < ts + minDelta * 0.5) nextTransitionDue = ts + minDelta;
      }
    }
    if (drawNowFrame) {
      if (renderer.transition) {
        var perfNow = performance.now();
        var still = renderer.drawNow(perfNow);
        if (!still) transitionsFinished++;
        else animationFrames++;
      } else {
        renderer.redraw(performance.now() - idleOrigin);
      }
    }
    if (!paused && settings.animation !== 'off' && controller.snapshot().clockVisible) {
      rafId = requestAnimationFrame(frame);
    } else {
      loopActive = false;
    }
  }

  function updateStatus(st) {
    if (statusBox) {
      statusBox.textContent =
        'Standby mode: ' + st.standbyMode + '\n' +
        'Clock visible: ' + (st.clockVisible ? 'yes' : 'no') + '\n' +
        'Priority: ' + (st.topPriority || 'none') + '\n' +
        'Status: ' + st.reason + '\n' +
        'Animation: ' + settings.animation + ' / speed ' + settings.animation_speed + '\n' +
        'Palette: ' + settings.palette + ' / brightness ' + settings.brightness + '%\n' +
        'Time: ' + (snapshot ? snapshot.text + ' ' + snapshot.meridiem : '-') +
        ' / ' + (snapshot ? snapshot.dateKey : '-') + '\n' +
        'Frames drawn: ' + renderer.debug.frames + ' / loop ' + (loopActive ? 'on' : 'off');
    }
    var buttons = document.querySelectorAll('#simulator [data-activity]');
    for (var i = 0; i < buttons.length; i++) {
      var type = buttons[i].getAttribute('data-activity');
      buttons[i].classList.toggle('active', st.active.indexOf(type) !== -1);
    }
  }

  function applyStandby(st) {
    body.dataset.standbyMode = st.standbyMode;
    body.dataset.clockVisible = st.clockVisible ? 'true' : 'false';
    body.dataset.priority = st.topPriority || '';
    canvas.hidden = !st.clockVisible;
    if (!st.clockVisible) deactivateTransitionLayers();
    if (fxLayer) fxLayer.hidden = true;
    if (digitsLayer) digitsLayer.hidden = !st.clockVisible || !layerEligible();
    if (!st.clockVisible && overlayCtx) overlayCtx.clearRect(0, 0, 480, 240);
    priorityScreen.hidden = st.clockVisible;
    priorityScreen.classList.toggle('stop', st.topPriority === 'stop_button');
    if (st.clockVisible) {
      stopLoops();
      idleOrigin = performance.now();
      snapshot = null;
      renderer.transition = null;
      tick();
      ensureLoop();
    } else {
      stopLoops();
      if (st.topPriority === 'stop_button') {
        priorityTitle.textContent = 'STOP';
        priorityDetail.textContent = 'The red STOP button has highest priority. It stays latched until released.';
      } else if (st.topPriority) {
        priorityTitle.textContent = 'Expressive Eyes · priority';
        priorityDetail.textContent = (ACTIVITY_LABELS[st.topPriority] || st.topPriority) +
          ' takes immediate priority. The Engineering Clock is paused and will not draw.';
      } else if (st.standbyMode === 'expressive_eyes') {
        priorityTitle.textContent = 'Expressive Eyes';
        priorityDetail.textContent =         'The existing expressive eyes remain the default standby mode. Open Standby settings and select Engineering Clock to use the staged clock.';
      } else {
        priorityTitle.textContent = 'Expressive Eyes';
        priorityDetail.textContent = 'Standby clock is idle.';
      }
      if (priorityActions) priorityActions.style.display = kiosk ? 'none' : 'flex';
    }
    updateStatus(st);
  }

  var controller = new E.StandbyController({
    standbyMode: settings.standby_mode,
    onChange: applyStandby
  });

  // ---------------- Settings UI ----------------
  var fields = {
    standby_mode: document.getElementById('standby_mode'),
    use_24h: document.getElementById('use_24h'),
    palette: document.getElementById('palette'),
    brightness: document.getElementById('brightness'),
    animation: document.getElementById('animation'),
    animation_speed: document.getElementById('animation_speed'),
    show_date: document.getElementById('show_date'),
    show_temperature: document.getElementById('show_temperature'),
    temperature_f: document.getElementById('temperature_f'),
    show_humidity: document.getElementById('show_humidity'),
    humidity_pct: document.getElementById('humidity_pct'),
    art_style: document.getElementById('art_style')
  };

  function syncUI() {
    if (!fields.standby_mode) return;
    fields.standby_mode.value = settings.standby_mode;
    fields.use_24h.value = settings.use_24h ? '1' : '0';
    fields.palette.value = settings.palette;
    fields.brightness.value = settings.brightness;
    fields.animation.value = settings.animation;
    fields.animation_speed.value = settings.animation_speed;
    fields.show_date.checked = settings.show_date;
    fields.show_temperature.checked = settings.show_temperature;
    fields.temperature_f.value = settings.temperature_f;
    fields.show_humidity.checked = settings.show_humidity;
    fields.humidity_pct.value = settings.humidity_pct;
    if (fields.art_style) fields.art_style.value = artStyle;
    if (panel) toggle.textContent = panel.hidden ? (kiosk ? 'Show settings' : 'Preview settings') : 'Hide settings';
    toggle.setAttribute('aria-expanded', String(!!panel && !panel.hidden));
  }

  function saveSettings() {
    try { window.localStorage.setItem(STORAGE_KEY, JSON.stringify(settings)); } catch (e) {}
    if (!serverApplying) pushSettings();
  }

  function applySettings(patch) {
    var next = E.normalizeSettings(Object.assign({}, settings, patch || {}));
    settings = next;
    renderer.transition = null;
    renderer.setSettings(settings);
    applyBrightness();
    saveSettings();
    snapshot = null;
    stopLoops();
    var ok = controller.selectMode(settings.standby_mode);
    if (!ok) settings.standby_mode = controller.snapshot().standbyMode;
    syncUI();
    if (controller.snapshot().clockVisible) {
      idleOrigin = performance.now();
      tick();
      ensureLoop();
    } else {
      updateStatus(controller.snapshot());
    }
    return getState();
  }

  function applyArtStyle(next) {
    next = String(next || ART_DEFAULT).toLowerCase();
    if (ART_VALID.indexOf(next) === -1) next = ART_DEFAULT;
    if (next === artStyle) return getState();
    var old = renderer;
    artStyle = next;
    try { window.localStorage.setItem(ART_KEY, artStyle); } catch (e) {}
    var fresh = makeRenderer();
    fresh.setSettings(settings);
    fresh.snapshot = old.snapshot;
    fresh._nextMeridiem = old._nextMeridiem;
    fresh.transition = old.transition;
    fresh.transitionElapsed = old.transitionElapsed || 0;
    fresh.transitionStartPerf = performance.now() - fresh.transitionElapsed;
    fresh.dateSwapped = old.dateSwapped;
    fresh.visualDigits = (old.visualDigits || [' ', ' ', ' ', ' ']).slice();
    fresh.visualSegments = (old.visualSegments || [[], [], [], []]).map(function (seg) { return seg.slice(); });
    fresh.dateText = old.dateText || '';
    fresh.meridiem = old.meridiem || '';
    fresh.debug = old.debug;
    renderer = fresh;
    invalidateBase();
    installLayerHooks(fresh);
    if (fresh.transition) {
      fresh.updateTransition(fresh.transitionElapsed);
      fresh.redraw(fresh.transitionElapsed);
    } else {
      fresh.redraw(0);
    }
    syncUI();
    ensureLoop();
    updateStatus(controller.snapshot());
    if (!serverApplying) pushSettings();
    return getState();
  }

  function bindUI() {
    if (!fields.standby_mode) return;
    if (fields.art_style) fields.art_style.addEventListener('change', function () { applyArtStyle(fields.art_style.value); });
    fields.standby_mode.addEventListener('change', function () { applySettings({ standby_mode: fields.standby_mode.value }); });
    fields.use_24h.addEventListener('change', function () { applySettings({ use_24h: fields.use_24h.value === '1' }); });
    fields.palette.addEventListener('change', function () { applySettings({ palette: fields.palette.value }); });
    fields.brightness.addEventListener('input', function () { applySettings({ brightness: Number(fields.brightness.value) }); });
    fields.animation.addEventListener('change', function () { applySettings({ animation: fields.animation.value }); });
    fields.animation_speed.addEventListener('input', function () { applySettings({ animation_speed: Number(fields.animation_speed.value) }); });
    fields.show_date.addEventListener('change', function () { applySettings({ show_date: fields.show_date.checked }); });
    fields.show_temperature.addEventListener('change', function () { applySettings({ show_temperature: fields.show_temperature.checked }); });
    fields.temperature_f.addEventListener('change', function () { applySettings({ temperature_f: Number(fields.temperature_f.value) }); });
    fields.show_humidity.addEventListener('change', function () { applySettings({ show_humidity: fields.show_humidity.checked }); });
    fields.humidity_pct.addEventListener('change', function () { applySettings({ humidity_pct: Number(fields.humidity_pct.value) }); });

    var sim = document.getElementById('simulator');
    if (sim) {
      sim.addEventListener('click', function (ev) {
        var btn = ev.target.closest ? ev.target.closest('[data-activity]') : null;
        if (!btn) return;
        var type = btn.getAttribute('data-activity');
        var st = controller.snapshot();
        if (type === 'stop_button') controller.interrupt('stop_button');
        else if (st.active.indexOf(type) !== -1) controller.clearActivity(type);
        else controller.interrupt(type);
      });
    }
    var clearStop = document.getElementById('sim-clear-stop');
    if (clearStop) clearStop.addEventListener('click', function () { controller.clearStop(); });
    var clearAll = document.getElementById('sim-clear-all');
    if (clearAll) clearAll.addEventListener('click', function () { controller.clearAll(); });
    var ret = document.getElementById('priority-return');
    if (ret) ret.addEventListener('click', function () { controller.clearAll(); });
    function reportPanelState(open) {
      if (!kiosk) return;
      try {
        if (typeof fetch !== 'function') return;
        fetch('/api/standby/settings-state', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ open: !!open }), cache: 'no-store'
        }).catch(function () {});
      } catch (e) {}
    }
    function stopStagePropagation(el) {
      if (!el) return;
      ['pointerdown', 'touchstart'].forEach(function (type) {
        el.addEventListener(type, function (ev) { ev.stopPropagation(); }, { passive: true });
      });
    }
    if (toggle) {
      stopStagePropagation(toggle);
      toggle.addEventListener('click', function () {
        if (panel) panel.hidden = !panel.hidden;
        syncUI();
        reportPanelState(!!panel && !panel.hidden);
      });
    }
    var close = document.getElementById('panel-close');
    if (close) {
      stopStagePropagation(close);
      close.addEventListener('click', function () {
        if (panel) panel.hidden = true;
        syncUI();
        reportPanelState(false);
      });
    }
    if (panel) {
      stopStagePropagation(panel);
      panel.hidden = !(q.get('settings') === '1' || q.get('menu') === '1');
    }
    if (q.get('panel') === '0') {
      if (panel) panel.hidden = true;
      if (q.get('panel') === '0') {
        if (toggle) toggle.style.display = q.get('hide_menu') === '1' ? 'none' : '';
      }
      // Explicit panel=0 keeps the menu closed for qualification screenshots;
      // the menu button remains available unless hide_menu=1 was also asked.
    }
    reportPanelState(!!panel && !panel.hidden);
  }

  // Touch on the Show screen is an immediate priority interrupt. While the
  // existing settings panel is open, touches on the stage must not hide the
  // menu; the Back to clock button closes the panel and leaves the clock up.
  var stage = document.getElementById('stage');
  if (stage) {
    var touchHandler = function (ev) {
      if (panel && !panel.hidden) { ev.preventDefault(); return; }
      if (!controller.snapshot().clockVisible) return;
      ev.preventDefault();
      localPriorityLatch = true;
      controller.interrupt('touch');
      pushInterrupt('touch');
    };
    stage.addEventListener('pointerdown', touchHandler, { passive: false });
    stage.addEventListener('touchstart', touchHandler, { passive: false });
  }

  // ---------------- Debug / test API ----------------
  function snapshotState() {
    var st = controller.snapshot();
    var nowMs = clockSource.now();
    var fmt = E.formatTime(new Date(nowMs), settings.use_24h);
    var tr = renderer.transition;
    return {
      settings: Object.assign({}, settings),
      standby: st,
      clock: {
        epochMs: nowMs,
        text: fmt.text,
        digits: fmt.digits,
        dateKey: fmt.dateKey,
        meridiem: fmt.meridiem,
        seconds: fmt.seconds,
        use24h: fmt.use24h
      },
      visualDigits: renderer.getVisualDigits(),
      visualSegments: renderer.visualSegments ? renderer.visualSegments.map(function (s) { return s.slice(); }) : [],
      transition: tr ? {
        kind: tr.kind,
        style: tr.style,
        dateChanged: tr.dateChanged,
        ops: tr.ops.length,
        props: tr.props.length,
        actors: tr.actors.length,
        extraCrew: tr.extraCrew,
        crewScale: tr.crewScale,
        totalDurationMs: tr.totalDurationMs,
        elapsedMs: renderer.transitionElapsed,
        phases: tr.phases
      } : null,
      lastPlan: lastPlan ? {
        kind: lastPlan.kind,
        style: lastPlan.style,
        dateChanged: lastPlan.dateChanged,
        ops: lastPlan.ops.length,
        props: lastPlan.props.length,
        actors: lastPlan.actors.length,
        addOps: lastPlan.ops.filter(function (o) { return o.action === 'install'; }).length,
        removeOps: lastPlan.ops.filter(function (o) { return o.action === 'remove'; }).length,
        extraCrew: lastPlan.extraCrew,
        crewScale: lastPlan.crewScale,
        totalDurationMs: lastPlan.totalDurationMs,
        phases: lastPlan.phases,
        phasesTiming: lastPlan.phases
      } : null,
      scene: renderer.scene || null,
      artStyle: artStyle,
      server: { reachable: serverReachable, version: serverVersion, kiosk: kiosk },
      artTitle: (renderer.styleCfg && renderer.styleCfg.title) || 'Classic diorama',
      assetsReady: renderer.ready === undefined ? true : !!renderer.ready,
      debug: {
        frames: renderer.debug.frames,
        animationFrames: animationFrames,
        drawMsTotal: renderer.debug.drawMsTotal,
        drawMsMax: renderer.debug.drawMsMax,
        lastDrawMs: renderer.debug.lastDrawMs,
        loopActive: loopActive,
        rafActive: rafId !== null,
        paused: paused,
        tickCount: tickCount,
        transitionsStarted: transitionsStarted,
        transitionsFinished: transitionsFinished,
        layer: {
          active: layerEligible() && settings.animation !== 'off',
          baseValid: layer.baseValid,
          idleFps: IDLE_FPS,
          idleFrames: layer.idleFrames,
          fullFrames: layer.fullFrames,
          dirtyRects: layer.dirtyRects,
          dirtyArea: layer.dirtyArea,
          maxDirtyArea: layer.maxDirtyArea,
          overlayRedraws: layer.overlayRedraws,
          transitionFps: TRANSITION_FPS,
          transitionActive: transLayer.active,
          transitionFrames: transLayer.frames,
          transitionFullFrames: transLayer.fullFrames,
          transitionDirtyRects: transLayer.dirtyRects,
          transitionDirtyArea: transLayer.dirtyArea,
          transitionMaxDirtyArea: transLayer.maxDirtyArea,
          transitionDigitRedraws: transLayer.digitRedraws,
          transitionDateRedraws: transLayer.dateRedraws,
          transitionOverlayRedraws: transLayer.overlayRedraws,
          fxHidden: fxLayer ? fxLayer.hidden : null
        }
      },
      dom: {
        clockHidden: canvas.hidden,
        clockDisplay: window.getComputedStyle(canvas).display,
        digitsHidden: digitsLayer ? digitsLayer.hidden : null,
        fxHidden: fxLayer ? fxLayer.hidden : null,
        priorityHidden: priorityScreen.hidden,
        priorityTitle: priorityTitle.textContent,
        bodyClockVisible: body.dataset.clockVisible,
        bodyPriority: body.dataset.priority,
        canvasFilter: canvas.style.filter,
        panelHidden: panel ? panel.hidden : null
      }
    };
  }

  function getState() { return snapshotState(); }

  function debugPause() {
    paused = true;
    stopLoops();
    updateStatus(controller.snapshot());
    return getState();
  }

  function debugResume() {
    paused = false;
    if (controller.snapshot().clockVisible) {
      idleOrigin = performance.now();
      scheduleTick(clockSource.now());
      ensureLoop();
    }
    return getState();
  }

  function debugSetTime(value) {
    var ms = parseLocalDateTime(value);
    if (clockSource.setTime) clockSource.setTime(ms);
    else clockSource = new E.SimClock(ms, 1);
    stopLoops();
    tick();
    return getState();
  }

  function debugTransitionAt(ms) {
    if (renderer.transition) {
      renderer.transitionStartPerf = performance.now() - ms;
      renderer.updateTransition(ms);
      renderer.redraw(ms);
    }
    return getState();
  }

  /* Jump to a time without playing a transition (quiet idle reset for recording/tests). */
  function debugJumpTo(value) {
    var ms = parseLocalDateTime(value);
    stopLoops();
    clockSource = new E.SimClock(ms, 1);
    renderer.transition = null;
    renderer.transitionElapsed = 0;
    snapshot = null;
    lastPlan = null;
    var fmt = E.formatTime(new Date(ms), settings.use_24h);
    snapshot = fmt;
    renderer.setSnapshot(fmt);
    return getState();
  }

  /* Draw one deterministic frame at a given elapsed time for recording/tests. */
  function debugFrame(ms) {
    ms = Math.max(0, Number(ms) || 0);
    if (renderer.transition) {
      renderer.transitionStartPerf = performance.now() - ms;
      renderer.updateTransition(ms);
    }
    renderer.redraw(ms);
    return getState();
  }

  var demoRunning = false;
  var demoNames = { running: false, name: null };
  var DEMO_SEQUENCES = {
    minutes: ['2026-12-27T10:20:30', '2026-12-27T10:21:00', '2026-12-27T10:22:00', '2026-12-27T10:23:00', '2026-12-27T10:24:00'],
    hour: ['2026-12-27T10:59:30', '2026-12-27T11:00:00'],
    midnight: ['2026-12-27T23:59:30', '2026-12-28T00:00:00']
  };
  function runGuidedDemo(name) {
    var seq = DEMO_SEQUENCES[name];
    if (!seq || demoRunning) return false;
    demoRunning = true;
    demoNames.running = true;
    demoNames.name = name;
    (async function () {
      try {
        debugPause();
        if (settings.standby_mode !== 'engineering_clock') applySettings({ standby_mode: 'engineering_clock' });
        if (settings.animation === 'off') applySettings({ animation: 'full' });
        controller.clearAll();
        for (var i = 0; i < seq.length; i++) {
          debugPause();
          debugSetTime(seq[i]);
          if (i === 0) { debugFrame(0); await new Promise(function (r) { setTimeout(r, 500); }); continue; }
          var plan = lastPlan;
          debugResume();
          var waitMs = (plan && plan.totalDurationMs ? plan.totalDurationMs : 1500) + 900;
          await new Promise(function (r) { setTimeout(r, waitMs); });
        }
        debugPause();
      } finally {
        demoRunning = false;
        demoNames.running = false;
      }
    })();
    return true;
  }

  function compositeCanvas() {
    var tmp = document.createElement('canvas');
    tmp.width = canvas.width; tmp.height = canvas.height;
    var tc = tmp.getContext('2d');
    tc.drawImage(canvas, 0, 0);
    if (digitsLayer && !digitsLayer.hidden) tc.drawImage(digitsLayer, 0, 0);
    if (fxLayer && !fxLayer.hidden) tc.drawImage(fxLayer, 0, 0);
    return tmp;
  }

  function compositeDataURL() { return compositeCanvas().toDataURL('image/png'); }

  function canvasDigest() {
    var ctx = compositeCanvas().getContext('2d');
    var data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    var sum = 0, nonBg = 0, bright = 0;
    var bgR = data[0], bgG = data[1], bgB = data[2];
    for (var i = 0; i < data.length; i += 4) {
      var r = data[i], g = data[i + 1], b = data[i + 2];
      sum = (sum + r * 3 + g * 5 + b * 7) % 1000000007;
      if (r !== bgR || g !== bgG || b !== bgB) nonBg++;
      if (r + g + b > 360) bright++;
    }
    return {
      width: canvas.width, height: canvas.height,
      nonBackgroundPixels: nonBg,
      brightPixels: bright,
      digest: sum
    };
  }

  bindUI();
  syncUI();
  applyStandby(controller.snapshot());
  pollServerConfig(true);
  setInterval(function () { pollServerConfig(false); }, 1200);

  // Optional deterministic demo frame for screenshots / visual review.
  var demoKind = q.get('demo');
  if (demoKind && (demoKind === 'minute' || demoKind === 'hour' || demoKind === 'midnight')) {
    var demoDefaults = {
      minute: '2026-12-27T10:20:30',
      hour: '2026-12-27T10:59:30',
      midnight: '2026-12-27T23:59:30'
    };
    var baseMs = parseLocalDateTime(q.get('sim') || demoDefaults[demoKind]);
    var prev = E.formatTime(new Date(baseMs), settings.use_24h);
    var prevMinuteStart = new Date(baseMs);
    prevMinuteStart.setSeconds(0, 0);
    var nextMs = prevMinuteStart.getTime() + 60000;
    debugPause();
    clockSource = new E.SimClock(baseMs, 1);
    snapshot = null;
    renderer.transition = null;
    lastPlan = null;
    controller.clearAll();
    if (controller.snapshot().standbyMode !== 'engineering_clock') {
      settings.standby_mode = 'engineering_clock';
      controller.selectMode('engineering_clock');
      syncUI();
    }
    debugPause();
    clockSource.setTime(baseMs);
    tick();
    clockSource.setTime(nextMs);
    tick();
    var demoMs = Number(q.get('demoMs') || 1100);
    debugPause();
    if (renderer.transition) {
      renderer.transitionStartPerf = performance.now() - demoMs;
      renderer.drawNow(performance.now());
    }
  }

  if (boolParam('freeze', false)) debugPause();

  var demoButtons = { minutes: document.getElementById('demo-minutes'), hour: document.getElementById('demo-hour'), midnight: document.getElementById('demo-midnight') };
  Object.keys(demoButtons).forEach(function (name) {
    if (demoButtons[name]) demoButtons[name].addEventListener('click', function () { runGuidedDemo(name); });
  });

  window.__engineeringClock = {
    engine: E,
    renderer: renderer,
    controller: controller,
    getState: getState,
    applySettings: applySettings,
    debugPause: debugPause,
    debugResume: debugResume,
    debugSetTime: debugSetTime,
    debugJumpTo: debugJumpTo,
    debugTransitionAt: debugTransitionAt,
    debugFrame: debugFrame,
    whenReady: function () { return Promise.resolve(renderer.readyPromise || true); },
    applyArtStyle: applyArtStyle,
    getArtStyle: function () { return artStyle; },
    getPlan: function () { return lastPlan; },
    runGuidedDemo: runGuidedDemo,
    demo: demoNames,
    canvasDigest: canvasDigest,
    compositeDataURL: compositeDataURL,
    getLayerStats: function () {
      return { idleFps: IDLE_FPS, baseValid: layer.baseValid, idleFrames: layer.idleFrames,
        fullFrames: layer.fullFrames, dirtyRects: layer.dirtyRects, dirtyArea: layer.dirtyArea,
        maxDirtyArea: layer.maxDirtyArea, overlayRedraws: layer.overlayRedraws,
        active: layerEligible() && settings.animation !== 'off',
        transitionFps: TRANSITION_FPS, transitionFpsRequested: requestedTransitionFps || null,
        transitionActive: transLayer.active, transitionFrames: transLayer.frames,
        transitionDirtyRects: transLayer.dirtyRects, transitionDirtyArea: transLayer.dirtyArea,
        transitionMaxDirtyArea: transLayer.maxDirtyArea, transitionDigitRedraws: transLayer.digitRedraws,
        transitionDateRedraws: transLayer.dateRedraws, transitionOverlayRedraws: transLayer.overlayRedraws };
    },
    simulateTouch: function () { controller.interrupt('touch'); pushInterrupt('touch'); return getState(); },
    selectMode: function (mode) { return applySettings({ standby_mode: mode }); },
    pollServer: function () { pollServerConfig(false); },
    pushInterrupt: pushInterrupt
  };
})();
