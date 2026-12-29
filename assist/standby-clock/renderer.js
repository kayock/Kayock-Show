/* Kayock Show v0.7 Engineering Clock - crisp pixel-art canvas renderer.
 * Original pixel art only: no images, no fonts, no network, no AI.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./engine.js'));
  else root.KayockClockRenderer = factory(root.KayockClockEngine);
})(typeof self !== 'undefined' ? self : this, function (Engine) {
  'use strict';

  var W = 480;
  var H = 240;
  var DIGIT_X = [126, 186, 254, 314];
  var DIGIT_Y = 36;
  var DIGIT_W = 40;
  var DIGIT_H = 82;
  var FLOOR_Y = 204;
  var HATCH_X = 240;
  var FLAG_RED = '#ff5a4a';

  var PALETTES = {
    bridge_amber: {
      bg: '#07111a', panel: '#0c1b28', hull: '#163044', hullDark: '#0d2130',
      grid: '#1e4057', dim: '#2c5a73', segmentOn: '#ffb347', segmentOff: '#132533',
      glow: '#ffe0a3', spark: '#fff2c9', worker: '#f2c14e', worker2: '#d8753c',
      helmet: '#e8f4ff', visor: '#123247', accent: '#7fe3ff', text: '#e8f4ff',
      date: '#9fc7dd', card: '#0e2433', star: '#b9d9ee', hazard: '#e09a3e', badge: '#39b7a5'
    },
    starfleet_teal: {
      bg: '#031214', panel: '#062127', hull: '#0c3740', hullDark: '#07252c',
      grid: '#0f4c57', dim: '#176b78', segmentOn: '#41f0d0', segmentOff: '#0a262d',
      glow: '#c7fff4', spark: '#e6fffb', worker: '#f4d35e', worker2: '#e07a5f',
      helmet: '#eafffb', visor: '#0b3340', accent: '#9bf6ff', text: '#e6fffa',
      date: '#88d8d0', card: '#072b33', star: '#b5ece8', hazard: '#f4d35e', badge: '#ff9f6e'
    },
    crimson_alert: {
      bg: '#150608', panel: '#250c10', hull: '#43141b', hullDark: '#2d0c11',
      grid: '#5c1c25', dim: '#7d2a35', segmentOn: '#ff6b5e', segmentOff: '#2e1116',
      glow: '#ffd3c9', spark: '#fff0e8', worker: '#ffd166', worker2: '#ff9f43',
      helmet: '#ffe9e4', visor: '#451018', accent: '#ffb199', text: '#fff1ec',
      date: '#e7a9a3', card: '#2a1015', star: '#f2c7c2', hazard: '#ffd166', badge: '#5ad1c8'
    },
    mono_green: {
      bg: '#031008', panel: '#071c10', hull: '#0e2e1a', hullDark: '#092113',
      grid: '#154026', dim: '#1f5a35', segmentOn: '#7dff8a', segmentOff: '#0b2114',
      glow: '#d2ffd8', spark: '#effff2', worker: '#b6ff9e', worker2: '#4fd37a',
      helmet: '#eaffea', visor: '#0b2b16', accent: '#b9ffb0', text: '#e9ffec',
      date: '#8fd9a0', card: '#082414', star: '#b4e8bf', hazard: '#5ecf7d', badge: '#9dff7a'
    },
    night_blue: {
      bg: '#040817', panel: '#0a1230', hull: '#13204a', hullDark: '#0b1533',
      grid: '#1c2f66', dim: '#2b458c', segmentOn: '#a8c2ff', segmentOff: '#121d40',
      glow: '#e0e9ff', spark: '#f4f7ff', worker: '#ffd98a', worker2: '#ff9d7a',
      helmet: '#eef3ff', visor: '#111d47', accent: '#8fe6ff', text: '#eff4ff',
      date: '#9eb6e6', card: '#0c1838', star: '#c6d6ff', hazard: '#ffc76b', badge: '#6fe0d2'
    }
  };

  var FONT = {
    ' ': ['00000','00000','00000','00000','00000','00000','00000'],
    '0': ['01110','10001','10011','10101','11001','10001','01110'],
    '1': ['00100','01100','00100','00100','00100','00100','01110'],
    '2': ['01110','10001','00001','00110','01000','10000','11111'],
    '3': ['11110','00001','00001','01110','00001','00001','11110'],
    '4': ['00010','00110','01010','10010','11111','00010','00010'],
    '5': ['11111','10000','10000','11110','00001','00001','11110'],
    '6': ['01110','10000','10000','11110','10001','10001','01110'],
    '7': ['11111','00001','00010','00100','01000','01000','01000'],
    '8': ['01110','10001','10001','01110','10001','10001','01110'],
    '9': ['01110','10001','10001','01111','00001','00001','01110'],
    'A': ['01110','10001','10001','11111','10001','10001','10001'],
    'B': ['11110','10001','10001','11110','10001','10001','11110'],
    'C': ['01110','10001','10000','10000','10000','10001','01110'],
    'D': ['11100','10010','10001','10001','10001','10010','11100'],
    'E': ['11111','10000','10000','11110','10000','10000','11111'],
    'F': ['11111','10000','10000','11110','10000','10000','10000'],
    'G': ['01110','10001','10000','10111','10001','10001','01111'],
    'H': ['10001','10001','10001','11111','10001','10001','10001'],
    'I': ['01110','00100','00100','00100','00100','00100','01110'],
    'J': ['00111','00010','00010','00010','00010','10010','01100'],
    'K': ['10001','10010','10100','11000','10100','10010','10001'],
    'L': ['10000','10000','10000','10000','10000','10000','11111'],
    'M': ['10001','11011','10101','10101','10001','10001','10001'],
    'N': ['10001','11001','10101','10011','10001','10001','10001'],
    'O': ['01110','10001','10001','10001','10001','10001','01110'],
    'P': ['11110','10001','10001','11110','10000','10000','10000'],
    'Q': ['01110','10001','10001','10001','10101','10010','01101'],
    'R': ['11110','10001','10001','11110','10100','10010','10001'],
    'S': ['01111','10000','10000','01110','00001','00001','11110'],
    'T': ['11111','00100','00100','00100','00100','00100','00100'],
    'U': ['10001','10001','10001','10001','10001','10001','01110'],
    'V': ['10001','10001','10001','10001','10001','01010','00100'],
    'W': ['10001','10001','10001','10101','10101','10101','01010'],
    'X': ['10001','10001','01010','00100','01010','10001','10001'],
    'Y': ['10001','10001','01010','00100','00100','00100','00100'],
    'Z': ['11111','00001','00010','00100','01000','10000','11111'],
    '%': ['11001','11010','00010','00100','01000','01011','10011'],
    '°': ['01100','10010','10010','01100','00000','00000','00000'],
    '.': ['00000','00000','00000','00000','00000','01100','01100'],
    '-': ['00000','00000','00000','11111','00000','00000','00000'],
    '/': ['00001','00010','00010','00100','01000','01000','10000'],
    ':': ['00000','01100','01100','00000','01100','01100','00000'],
    '·': ['00000','00000','00000','00100','00000','00000','00000'],
    '>': ['01000','00100','00010','00001','00010','00100','01000']
  };

  var SEG_RECT = {
    a: [3, 0, 34, 9],
    b: [31, 3, 9, 31],
    c: [31, 42, 9, 31],
    d: [3, 73, 34, 9],
    e: [0, 42, 9, 31],
    f: [0, 3, 9, 31],
    g: [3, 34, 34, 8]
  };
  var SEG_CENTER_Y = { a: 4, b: 18, c: 57, d: 77, e: 57, f: 18, g: 38 };
  var SEG_VERTICAL = { a: false, b: true, c: true, d: false, e: true, f: true, g: false };

  var WEEKDAYS = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
  var MONTHS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];

  var STARS = (function () {
    var out = [];
    var seed = 90210;
    function rnd() { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; }
    for (var i = 0; i < 46; i++) {
      out.push({
        x: Math.floor(rnd() * (W - 16)) + 8,
        y: 18 + Math.floor(rnd() * 28) + (i % 3) * 6,
        phase: rnd() * 6.28,
        size: rnd() < 0.2 ? 2 : 1
      });
    }
    return out;
  })();

  function px(ctx, x, y, w, h, color) {
    ctx.fillStyle = color;
    ctx.fillRect(Math.round(x), Math.round(y), Math.max(1, Math.round(w)), Math.max(1, Math.round(h)));
  }

  function drawText(ctx, text, x, y, scale, color) {
    ctx.fillStyle = color;
    var cx = Math.round(x);
    for (var i = 0; i < text.length; i++) {
      var glyph = FONT[text.charAt(i)] || FONT['?'] || FONT[' '];
      for (var r = 0; r < 7; r++) {
        var row = glyph[r];
        for (var c = 0; c < 5; c++) {
          if (row.charAt(c) === '1') {
            ctx.fillRect(cx + c * scale, Math.round(y) + r * scale, scale, scale);
          }
        }
      }
      cx += 6 * scale;
    }
  }

  function textWidth(text, scale) { return text.length * 6 * scale - scale; }

  function drawTextCentered(ctx, text, cx, y, scale, color) {
    drawText(ctx, text, Math.round(cx - textWidth(text, scale) / 2), y, scale, color);
  }

  function drawDigitSegment(ctx, digitX, digitY, seg, color) {
    var r = SEG_RECT[seg];
    if (!r) return;
    px(ctx, digitX + r[0], digitY + r[1], r[2], r[3], color);
  }

  function paletteFor(name) { return PALETTES[name] || PALETTES.bridge_amber; }

  function clamp01(n) { return Math.max(0, Math.min(1, n)); }

  function Renderer(canvas) {
    this.canvas = canvas;
    this.canvas.width = W;
    this.canvas.height = H;
    this.ctx = canvas.getContext('2d', { alpha: false });
    this.ctx.imageSmoothingEnabled = false;
    this.settings = Engine ? Engine.defaultSettings() : {};
    this.palette = paletteFor('bridge_amber');
    this.snapshot = null;
    this.visualDigits = [' ', ' ', ' ', ' '];
    this.visualSegments = [[], [], [], []];
    this.dateText = '';
    this.meridiem = '';
    this.transition = null;
    this.transitionStartPerf = 0;
    this.transitionElapsed = 0;
    this.dateSwapped = false;
    this.nowPerf = 0;
    this._nextMeridiem = '';
    this.scene = null;
    this.debug = { frames: 0, drawMsTotal: 0, drawMsMax: 0, lastDrawMs: 0 };
  }

  Renderer.prototype.setSettings = function (settings) {
    this.settings = settings;
    this.palette = paletteFor(settings.palette);
    this.redraw(0);
  };

  Renderer.prototype.setSnapshot = function (snapshot) {
    if (!snapshot) return;
    this.snapshot = snapshot;
    if (!this.transition) {
      this.visualDigits = snapshot.digits.slice();
      this.visualSegments = snapshot.digits.map(Engine.digitSegments);
      this.dateText = formatDate(snapshot);
      this.meridiem = snapshot.meridiem;
    }
    this.redraw(0);
  };

  function formatDate(snapshot) {
    var d = snapshot.date;
    if (!d) return '';
    return WEEKDAYS[d.getDay()] + ' · ' + MONTHS[d.getMonth()] + ' ' + Engine.pad2(d.getDate()) + ' · ' + d.getFullYear();
  }

  function formatDateKey(key) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(key || ''));
    if (!m) return '';
    var d = new Date(+m[1], +m[2] - 1, +m[3]);
    return WEEKDAYS[d.getDay()] + ' · ' + MONTHS[d.getMonth()] + ' ' + Engine.pad2(d.getDate()) + ' · ' + d.getFullYear();
  }

  Renderer.prototype.startTransition = function (transition, startPerf, snapshot) {
    if (!transition) return;
    if (this.settings.animation === 'off') {
      if (snapshot) {
        this.snapshot = snapshot;
        this.visualDigits = snapshot.digits.slice();
        this.visualSegments = snapshot.digits.map(Engine.digitSegments);
        this.dateText = formatDate(snapshot);
        this.meridiem = snapshot.meridiem;
      }
      this.transition = null;
      this.redraw(0);
      return;
    }
    if (snapshot) { this.snapshot = snapshot; this._nextMeridiem = snapshot.meridiem; }
    this.transition = transition;
    this.transitionStartPerf = startPerf;
    this.transitionElapsed = 0;
    this.dateSwapped = false;
    this.visualDigits = transition.prevDigits.slice();
    this.visualSegments = transition.nextSegments
      ? transition.prevSegments.map(function (segs) { return segs.slice(); })
      : transition.prevDigits.map(Engine.digitSegments);
    this.dateText = formatDateKey(transition.dateFrom) || this.dateText;
    this.previewDateFrom = transition.dateFrom;
    this.redraw(0);
  };

  Renderer.prototype.updateTransition = function (elapsedMs) {
    var tr = this.transition;
    if (!tr) return false;
    this.transitionElapsed = elapsedMs;
    var segs = Engine.segmentsAt(tr, elapsedMs);
    for (var i = 0; i < 4; i++) {
      this.visualSegments[i] = segs[i].slice();
      var m = Engine.segmentsToDigit(segs[i]);
      if (m !== null) this.visualDigits[i] = m;
    }
    if (tr.dateChanged && !this.dateSwapped && elapsedMs >= tr.dateSwapAtMs) {
      this.dateSwapped = true;
      this.dateText = formatDateKey(tr.dateTo);
    }
    if (elapsedMs >= tr.totalDurationMs) {
      this.visualDigits = tr.nextDigits.slice();
      this.visualSegments = tr.nextSegments.map(function (segs) { return segs.slice(); });
      if (this.snapshot) {
        this.dateText = formatDate(this.snapshot);
        this.meridiem = this._nextMeridiem !== undefined ? this._nextMeridiem : this.snapshot.meridiem;
      } else if (tr.dateChanged) {
        this.dateText = formatDateKey(tr.dateTo);
      }
      this.transition = null;
      this.transitionElapsed = 0;
      return false;
    }
    return true;
  };

  Renderer.prototype.isAnimating = function () {
    return !!this.transition || (this.settings.animation !== 'off' && this.settings.animation !== undefined);
  };

  Renderer.prototype.redraw = function (elapsedMs) {
    var t0 = (typeof performance !== 'undefined' ? performance.now() : Date.now());
    this.draw(elapsedMs || 0);
    var dt = (typeof performance !== 'undefined' ? performance.now() : Date.now()) - t0;
    this.debug.frames++;
    this.debug.lastDrawMs = dt;
    this.debug.drawMsTotal += dt;
    if (dt > this.debug.drawMsMax) this.debug.drawMsMax = dt;
  };

  Renderer.prototype.drawLegacy = function (elapsedMs) {
    elapsedMs = elapsedMs || 0;
    var ctx = this.ctx;
    var p = this.palette;
    var s = this.settings;
    var t = elapsedMs / 1000;
    ctx.imageSmoothingEnabled = false;
    px(ctx, 0, 0, W, H, p.bg);

    // Back hull and starfield
    px(ctx, 0, 0, W, 14, p.hull);
    px(ctx, 0, 14, W, 2, p.hullDark);
    for (var i = 0; i < 8; i++) px(ctx, 6 + i * 64, 5, 3, 3, p.dim);
    drawText(ctx, 'STARSHIP KAYOCK // STANDBY', 8, 4, 1, p.date);
    var innerW = textWidth('STANDBY', 1);
    drawText(ctx, 'STANDBY', W - innerW - 8, 4, 1, p.accent);
    // side rivets
    for (var ry = 22; ry < 210; ry += 22) {
      px(ctx, 3, ry, 2, 2, p.dim);
      px(ctx, W - 5, ry, 2, 2, p.dim);
    }

    // Stars (lightweight deterministic twinkle, only when animation is on)
    var starOn = s.animation !== 'off';
    for (var st = 0; st < STARS.length; st++) {
      var star = STARS[st];
      var alpha = starOn ? (0.45 + 0.35 * Math.sin(t * 1.3 + star.phase)) : 0.55;
      if (starOn && Math.sin(t * 0.7 + star.phase * 2.0) > 0.94) continue;
      ctx.globalAlpha = alpha;
      px(ctx, star.x, star.y, star.size, star.size, p.star);
    }
    ctx.globalAlpha = 1;

    // Optional temperature / humidity cards
    if (s.show_temperature) this.drawCard('TEMP', s.temperature_f + '°F', 8, 46, 'thermo');
    if (s.show_humidity) this.drawCard('HUM', s.humidity_pct + '%', 392, 46, 'drop');

    // Ladders
    this.drawLadders();

    // Colon
    var colonOn = !starOn || (this.snapshot && this.snapshot.seconds < 60);
    px(ctx, 237, 66, 8, 8, colonOn ? p.segmentOn : p.segmentOff);
    px(ctx, 237, 96, 8, 8, colonOn ? p.segmentOn : p.segmentOff);

    // Digits (7-segment pixel blocks)
    for (var di = 0; di < 4; di++) {
      var ch = this.visualDigits[di] || ' ';
      var active = (this.visualSegments && this.visualSegments[di]) || Engine.SEGMENTS[ch] || [];
      for (var si = 0; si < Engine.ALL_SEGMENTS.length; si++) {
        var seg = Engine.ALL_SEGMENTS[si];
        var on = active.indexOf(seg) !== -1;
        var color = on ? p.segmentOn : p.segmentOff;
        if (on && this.transition) {
          // gently highlight segments being worked on
          for (var j = 0; j < this.transition.jobs.length; j++) {
            var job = this.transition.jobs[j];
            if (job.digitIndex === di && job.segment === seg && !job._applied && elapsedMs >= job.startMs) {
              color = p.glow;
              break;
            }
          }
        }
        drawDigitSegment(ctx, DIGIT_X[di], DIGIT_Y, seg, color);
      }
    }

    // Meridiem for 12-hour mode
    if (this.meridiem) {
      drawText(ctx, this.meridiem, 362, 106, 2, p.accent);
    }

    // Date line on a small hull sign plate (keeps ladders behind the plate clean)
    if (s.show_date && this.dateText) {
      var dw = textWidth(this.dateText, 2);
      var plateX = Math.round(W / 2 - dw / 2 - 8);
      px(ctx, plateX, 146, dw + 16, 22, p.bg);
      px(ctx, plateX, 146, dw + 16, 1, p.grid);
      px(ctx, plateX, 167, dw + 16, 1, p.grid);
      px(ctx, plateX, 146, 1, 22, p.grid);
      px(ctx, plateX + dw + 15, 146, 1, 22, p.grid);
      drawTextCentered(ctx, this.dateText, W / 2, 150, 2, p.date);
    }

    // Bottom deck/hull
    px(ctx, 0, DECK_Y, W, H - DECK_Y, p.hull);
    px(ctx, 0, DECK_Y, W, 2, p.dim);
    for (var gx = 16; gx < W; gx += 32) px(ctx, gx, DECK_Y + 4, 1, 18, p.hullDark);
    for (var gx2 = 0; gx2 < W; gx2 += 16) px(ctx, gx2, H - 6, 8, 6, p.hazard);
    // crates and tool rack
    px(ctx, 14, DECK_Y + 6, 18, 12, p.hullDark);
    px(ctx, 16, DECK_Y + 8, 14, 2, p.dim);
    px(ctx, W - 34, DECK_Y + 6, 20, 12, p.hullDark);
    px(ctx, W - 32, DECK_Y + 8, 16, 2, p.dim);
    px(ctx, 76, DECK_Y + 8, 6, 10, p.worker2);
    px(ctx, 84, DECK_Y + 10, 4, 8, p.worker);

    // Workers / transitions
    if (this.transition) {
      this.drawTransition(t, elapsedMs);
    } else if (s.animation !== 'off') {
      // Two tiny idle deck engineers doing maintenance rounds in standby.
      this.drawIdleCrew(t);
    }

    // Midnight date flash
    if (this.transition && this.transition.kind === 'midnight') {
      var flash = Math.sin(clamp01(elapsedMs / this.transition.totalDurationMs) * Math.PI) * 0.25;
      if (flash > 0.02) {
        ctx.globalAlpha = flash;
        px(ctx, 0, 0, W, H, p.accent);
        ctx.globalAlpha = 1;
      }
    }
  };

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

  function drawSegBlock(ctx, dx, dy, seg, color, on, p) {
    var r = SEG_RECT[seg];
    if (!r) return;
    var x = dx + r[0], y = dy + r[1], w = r[2], h = r[3];
    px(ctx, x, y, w, h, color);
    if (on) {
      if (w >= h) {
        px(ctx, x + 1, y + 1, w - 2, 1, p.glow);
        px(ctx, x + 1, y + h - 2, w - 2, 1, color);
      } else {
        px(ctx, x + 1, y + 1, 1, h - 2, p.glow);
        px(ctx, x + w - 2, y + 1, 1, h - 2, color);
      }
    } else {
      px(ctx, x, y, w, 1, p.hullDark);
      px(ctx, x, y, 1, h, p.hullDark);
    }
  }

  Renderer.prototype.draw = function (elapsedMs) {
    elapsedMs = elapsedMs || 0;
    var ctx = this.ctx, p = this.palette, s = this.settings;
    var tr = this.transition;
    var t = elapsedMs / 1000;
    ctx.imageSmoothingEnabled = false;
    ctx.globalAlpha = 1;
    px(ctx, 0, 0, W, H, p.bg);
    var scene = {
      idle: !tr, transition: !!tr, phase: null, phaseLabel: tr ? '' : 'STANDBY',
      kind: tr ? tr.kind : null, style: tr ? tr.style : null,
      props: [], actors: [], pieces: [], idleCrew: [], sparks: 0, scans: 0,
      dateText: this.dateText, visualDigits: this.visualDigits.slice()
    };

    // header
    px(ctx, 0, 0, W, 14, p.hull);
    px(ctx, 0, 14, W, 2, p.hullDark);
    for (var i = 0; i < 8; i++) px(ctx, 6 + i * 64, 5, 3, 3, p.dim);
    drawText(ctx, 'STARSHIP KAYOCK // STANDBY', 8, 4, 1, p.date);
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
    drawText(ctx, phaseLabel, W - textWidth(phaseLabel, 1) - 8, 4, 1, tr ? p.segmentOn : p.accent);
    for (var ry = 22; ry < FLOOR_Y - 5; ry += 22) { px(ctx, 3, ry, 2, 2, p.dim); px(ctx, W - 5, ry, 2, 2, p.dim); }

    // stars and wall grid
    var starOn = s.animation !== 'off';
    for (var st = 0; st < STARS.length; st++) {
      var star = STARS[st];
      var alpha = starOn ? (0.45 + 0.35 * Math.sin(t * 1.3 + star.phase)) : 0.55;
      if (starOn && Math.sin(t * 0.7 + star.phase * 2.0) > 0.94) continue;
      ctx.globalAlpha = alpha;
      px(ctx, star.x, star.y, star.size, star.size, p.star);
    }
    ctx.globalAlpha = 1;
    px(ctx, 100, 20, 280, 104, p.panel);
    px(ctx, 100, 20, 280, 1, p.grid);
    px(ctx, 100, 123, 280, 1, p.grid);
    px(ctx, 100, 20, 1, 104, p.grid);
    px(ctx, 379, 20, 1, 104, p.grid);
    for (var gx = 116; gx < 380; gx += 20) px(ctx, gx, 22, 1, 100, p.hullDark);
    for (var gy = 34; gy < 122; gy += 20) px(ctx, 102, gy, 276, 1, p.hullDark);

    if (s.show_temperature) this.drawCard('TEMP', s.temperature_f + '°F', 8, 46, 'thermo');
    if (s.show_humidity) this.drawCard('HUM', s.humidity_pct + '%', 392, 46, 'drop');

    // colon
    var colonOn = !starOn || !!tr || !this.snapshot || (this.snapshot.seconds % 2 === 0);
    px(ctx, 234, 58, 8, 8, colonOn ? p.segmentOn : p.segmentOff);
    px(ctx, 234, 92, 8, 8, colonOn ? p.segmentOn : p.segmentOff);

    // digits: physical segment state from the engine
    var activeSegs = this.visualSegments || [];
    for (var di = 0; di < 4; di++) {
      var active = activeSegs[di] || [];
      for (var si = 0; si < Engine.ALL_SEGMENTS.length; si++) {
        var seg = Engine.ALL_SEGMENTS[si];
        var on = active.indexOf(seg) !== -1;
        drawSegBlock(ctx, DIGIT_X[di], DIGIT_Y, seg, on ? p.segmentOn : p.segmentOff, on, p);
      }
    }
    if (this.meridiem) drawText(ctx, this.meridiem, 362, 108, 2, p.accent);

    // date plate
    if (s.show_date && this.dateText) {
      var dw = textWidth(this.dateText, 2);
      var plateX = Math.round(W / 2 - dw / 2 - 8);
      px(ctx, plateX, 128, dw + 16, 22, p.hullDark);
      px(ctx, plateX, 128, dw + 16, 1, p.grid);
      px(ctx, plateX, 149, dw + 16, 1, p.grid);
      px(ctx, plateX, 128, 1, 22, p.grid);
      px(ctx, plateX + dw + 15, 128, 1, 22, p.grid);
      drawTextCentered(ctx, this.dateText, W / 2, 132, 2, p.date);
    }

    this.drawFloor(ctx, scene, elapsedMs);
    if (tr) this.drawProps(ctx, scene, elapsedMs);
    if (tr && s.animation !== 'off') this.drawActors(ctx, scene, elapsedMs);
    else if (!tr && s.animation !== 'off') this.drawIdleCrew(ctx, scene, t, s);
    if (tr) this.drawPieces(ctx, scene, elapsedMs);
    if (tr) this.drawEffects(ctx, scene, elapsedMs, t);

    var bottomLeft, bottomRight;
    if (tr) {
      bottomLeft = 'STYLE: ' + tr.style.replace(/_/g, ' ').toUpperCase();
      bottomRight = tr.kind === 'midnight' ? 'WATCH CHANGE' : (tr.kind === 'hour' ? 'SHIFT CHANGE' : 'MINUTE CHANGE');
    } else {
      bottomLeft = 'ALL PROPS STOWED · CREW ON ROUNDS';
      bottomRight = 'STANDBY';
    }
    drawText(ctx, bottomLeft, 8, 218, 1, p.date);
    drawText(ctx, bottomRight, W - textWidth(bottomRight, 1) - 8, 218, 1, p.badge);
    for (var hx = 0; hx < W; hx += 16) px(ctx, hx, H - 5, 8, 5, p.hazard);

    if (tr && tr.kind === 'midnight') {
      var flash = Math.sin(clamp01(elapsedMs / tr.totalDurationMs) * Math.PI) * 0.16;
      if (flash > 0.02) { ctx.globalAlpha = flash; px(ctx, 0, 0, W, H, p.accent); ctx.globalAlpha = 1; }
    }
    scene.meridiem = this.meridiem;
    this.scene = scene;
  };

  Renderer.prototype.drawFloor = function (ctx, scene, elapsedMs) {
    var p = this.palette;
    px(ctx, 0, FLOOR_Y, W, H - FLOOR_Y, p.hull);
    px(ctx, 0, FLOOR_Y, W, 2, p.dim);
    px(ctx, 0, FLOOR_Y + 2, W, 1, p.hullDark);
    for (var gx = 0; gx < W; gx += 28) px(ctx, gx, FLOOR_Y + 4, 1, 22, p.hullDark);
    for (var pn = 0; pn < W; pn += 60) px(ctx, pn, FLOOR_Y + 4, 28, 1, p.hullDark);
    [70, 410].forEach(function (dx) {
      px(ctx, dx - 16, FLOOR_Y - 1, 32, 2, p.grid);
      px(ctx, dx - 14, FLOOR_Y + 1, 28, 2, p.hullDark);
      for (var i = 0; i < 4; i++) px(ctx, dx - 14 + i * 8, FLOOR_Y, 4, 2, p.hazard);
    });
    this.drawRack(ctx, Engine.LAYOUT.RACK_LEFT.x, p);
    this.drawRack(ctx, Engine.LAYOUT.RACK_RIGHT.x, p);
    // center floor hatch (crew exit)
    px(ctx, HATCH_X - 12, FLOOR_Y - 2, 24, 4, p.hullDark);
    px(ctx, HATCH_X - 12, FLOOR_Y - 2, 24, 1, p.dim);
    px(ctx, HATCH_X - 1, FLOOR_Y - 2, 2, 4, p.grid);
    for (var hi = 0; hi < 4; hi++) px(ctx, HATCH_X - 10 + hi * 5, FLOOR_Y, 2, 2, p.hazard);
    // scrap bin
    var sx = Engine.LAYOUT.SCRAP.x, sy = Engine.LAYOUT.SCRAP.y;
    px(ctx, sx - 10, sy, 20, FLOOR_Y - sy, p.hullDark);
    px(ctx, sx - 10, sy, 20, 2, p.dim);
    px(ctx, sx - 12, sy - 2, 4, 8, p.hullDark);
    px(ctx, sx + 8, sy - 2, 4, 8, p.hullDark);
    px(ctx, sx - 6, sy + 3, 12, 1, p.grid);
    drawText(ctx, 'SCRAP', sx - 12, sy + 6, 1, p.date);
    var pile = 0;
    if (this.transition) {
      for (var i = 0; i < this.transition.ops.length; i++) {
        var op = this.transition.ops[i];
        if (op.action === 'remove' && elapsedMs >= op.scrapAtMs) pile++;
      }
    }
    for (var q = 0; q < Math.min(pile, 8); q++) {
      px(ctx, sx - 7 + (q % 4) * 4, sy - 1 - Math.floor(q / 4) * 2, 4, 2, p.hazard);
    }
    // far corner crates
    px(ctx, 2, FLOOR_Y - 8, 10, 8, p.hullDark); px(ctx, 2, FLOOR_Y - 8, 10, 1, p.dim);
    px(ctx, 4, FLOOR_Y - 12, 6, 4, p.hullDark);
    px(ctx, W - 12, FLOOR_Y - 8, 10, 8, p.hullDark); px(ctx, W - 12, FLOOR_Y - 8, 10, 1, p.dim);
  };

  Renderer.prototype.drawRack = function (ctx, x, p) {
    px(ctx, x - 10, FLOOR_Y - 26, 20, 26, p.hullDark);
    px(ctx, x - 10, FLOOR_Y - 26, 20, 1, p.dim);
    px(ctx, x - 10, FLOOR_Y - 18, 20, 1, p.grid);
    px(ctx, x - 10, FLOOR_Y - 10, 20, 1, p.grid);
    px(ctx, x - 6, FLOOR_Y - 24, 8, 4, p.segmentOn);
    px(ctx, x + 1, FLOOR_Y - 15, 6, 3, p.accent);
    px(ctx, x - 5, FLOOR_Y - 7, 4, 5, p.hazard);
    px(ctx, x + 1, FLOOR_Y - 8, 6, 2, p.segmentOff);
    drawText(ctx, 'RACK', x - 11, FLOOR_Y - 33, 1, p.date);
  };

  function propExtent(tr, prop, elapsedMs) {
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
  function drawPiece(ctx, p, seg, cx, cy, install) {
    var r = SEG_RECT[seg];
    if (!r) return;
    var w = r[2], h = r[3];
    cx = Math.round(cx); cy = Math.round(cy);
    var x = Math.round(cx - w / 2), y = Math.round(cy - h / 2);
    px(ctx, x - 1, y - 1, w + 2, h + 2, p.hullDark);
    px(ctx, x, y, w, h, install ? p.glow : p.hazard);
    if (w >= h) {
      px(ctx, x + 1, y + 1, w - 2, 2, install ? p.spark : p.glow);
      px(ctx, x + 1, y + h - 3, w - 2, 2, install ? p.segmentOn : (p.worker2 || p.dim));
    } else {
      px(ctx, x + 1, y + 1, 2, h - 2, install ? p.spark : p.glow);
      px(ctx, x + w - 3, y + 1, 2, h - 2, install ? p.segmentOn : (p.worker2 || p.dim));
    }
  }

  Renderer.prototype.drawProps = function (ctx, scene, elapsedMs) {
    var tr = this.transition, p = this.palette;
    for (var i = 0; i < tr.props.length; i++) {
      var prop = tr.props[i];
      if (elapsedMs < prop.deployStartMs || elapsedMs > prop.stowEndMs) continue;
      var pos = trackAt(prop.track, elapsedMs);
      var extent = propExtent(tr, prop, elapsedMs);
      var workerActor = findActor(tr, 'worker-' + prop.id);
      var ws = workerActor ? sampleActor(workerActor, elapsedMs) : null;
      var active = elapsedMs >= prop.setupStartMs && elapsedMs <= prop.foldStartMs;
      var blink = (Math.floor(elapsedMs / 260 + i) % 2) === 0;
      scene.props.push({ id: prop.id, type: prop.type, digitIndex: prop.digitIndex, x: Math.round(pos.x), y: Math.round(pos.y), extent: Math.round(extent * 100) / 100, folded: extent < 0.02, visible: true });
      if (extent < 0.02) { this.drawFoldedProp(ctx, p, prop, pos.x, pos.y); continue; }
      if (prop.type === 'ladder') this.drawLadderProp(ctx, p, pos.x, pos.y, extent, active, blink);
      else if (prop.type === 'scaffold') this.drawScaffoldProp(ctx, p, prop, pos.x, pos.y, extent, ws, active, blink);
      else if (prop.type === 'lift') this.drawLiftProp(ctx, p, prop, pos.x, pos.y, extent, ws, active, blink);
      else this.drawCraneProp(ctx, p, prop, pos.x, pos.y, extent, ws, active, blink);
    }
  };

  Renderer.prototype.drawFoldedProp = function (ctx, p, prop, x, y) {
    x = Math.round(x); y = Math.round(y);
    if (prop.type === 'ladder' || prop.type === 'scaffold') {
      px(ctx, x - 12, y - 16, 24, 3, p.dim);
      px(ctx, x - 12, y - 12, 24, 2, p.hazard);
      px(ctx, x - 9, y - 8, 18, 2, p.dim);
      px(ctx, x - 11, y - 16, 2, 11, p.hullDark);
      px(ctx, x + 9, y - 16, 2, 11, p.hullDark);
    } else {
      px(ctx, x - 11, y - 12, 22, 8, p.hullDark);
      px(ctx, x - 11, y - 12, 22, 1, p.dim);
      px(ctx, x - 8, y - 16, 16, 4, p.dim);
      px(ctx, x - 6, y - 15, 12, 1, p.badge);
      px(ctx, x - 11, y - 4, 22, 2, p.hazard);
      px(ctx, x - 10, y - 2, 4, 4, p.hullDark); px(ctx, x + 6, y - 2, 4, 4, p.hullDark);
      px(ctx, x - 8, y - 2, 2, 2, p.dim); px(ctx, x + 8, y - 2, 2, 2, p.dim);
    }
  };

  Renderer.prototype.drawLadderProp = function (ctx, p, x, y, extent, active, blink) {
    x = Math.round(x); y = Math.round(y);
    var topY = Math.round(y - (y - 44) * extent);
    px(ctx, x - 8, y - 2, 16, 2, p.hullDark);
    px(ctx, x - 8, topY, 2, y - topY, p.dim);
    px(ctx, x + 6, topY, 2, y - topY, p.dim);
    px(ctx, x - 8, topY, 2, 2, p.hazard); px(ctx, x + 6, topY, 2, 2, p.hazard);
    for (var ry = y - 10; ry > topY + 2; ry -= 9) px(ctx, x - 6, ry, 12, 2, p.grid);
    if (active && blink) px(ctx, x + 7, topY - 2, 2, 2, p.segmentOn);
  };

  Renderer.prototype.drawScaffoldProp = function (ctx, p, prop, x, y, extent, ws, active, blink) {
    x = Math.round(x); y = Math.round(y);
    var topY = Math.round(y - (y - 44) * extent);
    var lx = x - 11, rx = x + 11;
    px(ctx, lx - 2, y - 2, 6, 2, p.hullDark); px(ctx, rx - 4, y - 2, 6, 2, p.hullDark);
    px(ctx, lx, topY, 2, y - topY, p.dim); px(ctx, rx, topY, 2, y - topY, p.dim);
    px(ctx, lx, topY, 18, 2, p.hazard);
    for (var by = y - 18; by > topY + 8; by -= 20) {
      px(ctx, lx + 2, by, rx - lx - 4, 1, p.grid);
      px(ctx, lx + 2, by - 2, 6, 1, p.grid); px(ctx, rx - 8, by + 2, 6, 1, p.grid);
    }
    if (extent > 0.98 && ws && ws.x > x - 26 && ws.x < x + 28 && ws.y < y - 2) {
      var deckY = Math.round(ws.y);
      px(ctx, lx - 4, deckY, 28, 3, p.hullDark);
      px(ctx, lx - 4, deckY, 28, 1, p.worker2 || p.hazard);
      px(ctx, lx - 4, deckY + 3, 2, 2, p.dim); px(ctx, rx + 4, deckY + 3, 2, 2, p.dim);
    }
    if (active && blink) px(ctx, rx + 1, topY - 3, 2, 2, p.segmentOn);
  };

  Renderer.prototype.drawLiftProp = function (ctx, p, prop, x, y, extent, ws, active, blink) {
    x = Math.round(x); y = Math.round(y);
    var baseTop = y - 8;
    px(ctx, x - 12, baseTop, 24, 6, p.hullDark);
    px(ctx, x - 12, baseTop, 24, 1, p.dim);
    px(ctx, x - 12, y - 4, 24, 2, p.hazard);
    px(ctx, x - 10, y - 2, 4, 4, p.hullDark); px(ctx, x + 6, y - 2, 4, 4, p.hullDark);
    px(ctx, x - 8, y - 2, 2, 2, p.dim); px(ctx, x + 8, y - 2, 2, 2, p.dim);
    px(ctx, x + 8, baseTop - 5, 2, 5, p.worker2 || p.dim);
    px(ctx, x + 7, baseTop - 7, 4, 2, p.segmentOn);
    var platY = Math.round(y - (y - 50) * extent);
    if (extent > 0.98 && ws && ws.x > x - 26 && ws.x < x + 30 && ws.y < y - 6) platY = Math.round(ws.y);
    var steps = 4;
    for (var s = 0; s < steps; s++) {
      var y0 = baseTop - ((baseTop - (platY + 4)) * s / steps);
      var y1 = baseTop - ((baseTop - (platY + 4)) * (s + 1) / steps);
      px(ctx, x - 6, Math.round((y0 + y1) / 2), 12, 1, p.dim);
      px(ctx, x - 5, Math.round(y0), 1, Math.max(1, Math.round(y0 - y1)), p.grid);
      px(ctx, x + 4, Math.round(y0), 1, Math.max(1, Math.round(y0 - y1)), p.grid);
    }
    px(ctx, x - 11, platY, 22, 4, p.hullDark);
    px(ctx, x - 11, platY, 22, 1, p.worker2 || p.hazard);
    px(ctx, x - 11, platY - 4, 1, 4, p.dim); px(ctx, x + 10, platY - 4, 1, 4, p.dim);
    if (active && blink) px(ctx, x - 10, baseTop - 3, 2, 2, p.segmentOn);
  };

  Renderer.prototype.drawCraneProp = function (ctx, p, prop, x, y, extent, ws, active, blink) {
    x = Math.round(x); y = Math.round(y);
    px(ctx, x - 13, y - 4, 26, 4, p.hullDark);
    px(ctx, x - 13, y - 4, 26, 1, p.dim);
    px(ctx, x - 13, y - 2, 26, 2, p.hazard);
    px(ctx, x - 11, y, 4, 2, p.hullDark); px(ctx, x + 7, y, 4, 2, p.hullDark);
    var topY = Math.round(y - (y - 28) * extent);
    px(ctx, x - 3, topY, 6, y - topY, p.hullDark);
    for (var ty = y - 8; ty > topY + 4; ty -= 8) px(ctx, x - 2, ty, 4, 1, p.grid);
    var bx = x + 40;
    if (extent > 0.98 && ws) bx = Math.max(x - 20, Math.min(x + 130, ws.x));
    var jibY = topY;
    px(ctx, x - 18, jibY, Math.round(bx - x) + 22, 2, p.dim);
    px(ctx, x - 16, jibY - 4, 6, 4, p.hullDark);
    px(ctx, x - 3, topY - 6, 6, 6, p.hullDark);
    px(ctx, x, topY - 8, 2, 4, p.dim);
    var tx = Math.round(bx), basketY = Math.round(y - 22);
    if (extent > 0.98 && ws) basketY = Math.round(ws.y);
    px(ctx, tx - 3, jibY + 2, 6, 3, p.hazard);
    px(ctx, tx, jibY + 5, 1, Math.max(2, basketY - 6 - (jibY + 5)), p.dim);
    px(ctx, tx - 1, basketY - 6, 3, 3, p.dim);
    px(ctx, tx - 9, basketY, 18, 4, p.hullDark);
    px(ctx, tx - 9, basketY, 18, 1, p.worker2 || p.hazard);
    px(ctx, tx - 9, basketY - 5, 1, 5, p.dim); px(ctx, tx + 8, basketY - 5, 1, 5, p.dim);
    if (active && blink) px(ctx, x + 3, topY - 5, 2, 2, p.segmentOn);
  };

  Renderer.prototype.drawPieces = function (ctx, scene, elapsedMs) {
    var tr = this.transition, p = this.palette;
    for (var i = 0; i < tr.ops.length; i++) {
      var op = tr.ops[i];
      var t0 = op.action === 'remove' ? op.detachAtMs : op.pickupAtMs;
      var t1 = op.action === 'remove' ? op.scrapAtMs : op.attachAtMs;
      if (elapsedMs < t0 || elapsedMs >= t1) continue;
      var pos = trackAt(op.segmentTrack, elapsedMs);
      drawPiece(ctx, p, op.segment, pos.x, pos.y, op.action === 'install');
      scene.pieces.push({ id: op.id, action: op.action, digitIndex: op.digitIndex, segment: op.segment, x: Math.round(pos.x), y: Math.round(pos.y), propId: op.propId });
    }
  };

  var ROLE_STYLE = {
    porter: { suit: 'worker2', hat: 'helmet', trim: 'worker' },
    rigger: { suit: 'worker', hat: 'hazard', trim: 'worker2' },
    welder: { suit: 'badge', hat: 'helmet', trim: 'accent' },
    technician: { suit: 'accent', hat: 'helmet', trim: 'worker' },
    operator: { suit: 'worker2', hat: 'hazard', trim: 'worker' },
    foreman: { suit: 'helmet', hat: 'accent', trim: 'worker' },
    inspector: { suit: 'date', hat: 'helmet', trim: 'accent' },
    hauler: { suit: 'dim', hat: 'hazard', trim: 'worker' },
    helper: { suit: 'worker2', hat: 'helmet', trim: 'worker' },
    sweeper: { suit: 'worker2', hat: 'helmet', trim: 'worker' },
    tech: { suit: 'worker', hat: 'helmet', trim: 'badge' }
  };
  function col(p, key) { return p[key] || p.dim; }

  function drawWorkerSprite(ctx, p, x, y, o) {
    var style = ROLE_STYLE[o.role] || ROLE_STYLE.helper;
    var suit = col(p, style.suit), hat = col(p, style.hat), trim = col(p, style.trim);
    var facing = o.facing || 1;
    var pose = o.pose || 'idle';
    var f = o.frame || 0;
    var bob = (pose === 'idle' || pose === 'operate' || pose === 'signal' || pose === 'inspect' || pose === 'work' || pose === 'weld') ? (f % 2) : 0;
    var cx = Math.round(x), fy = Math.round(y) - bob;
    var bx = cx - 4, top = fy - 15;
    ctx.globalAlpha = 0.35; px(ctx, cx - 4, Math.round(y) + 1, 9, 1, '#000000'); ctx.globalAlpha = 1;
    if (pose === 'climb') {
      px(ctx, bx + 1, fy - 4, 2, 4 + (f % 2 ? 1 : 0), trim);
      px(ctx, bx + 5, fy - 4, 2, 4 + (f % 2 ? 0 : 1), trim);
    } else if (pose === 'ride') {
      px(ctx, bx + 1, fy - 4, 2, 4, trim); px(ctx, bx + 5, fy - 4, 2, 4, trim);
    } else if (pose === 'walk' || pose === 'carry' || pose === 'push') {
      if (f % 2 === 0) { px(ctx, bx + 1, fy - 4, 2, 4, trim); px(ctx, bx + 5, fy - 3, 2, 3, trim); px(ctx, bx + 6, fy - 1, 2, 1, trim); }
      else { px(ctx, bx + 2, fy - 3, 2, 3, trim); px(ctx, bx + 5, fy - 4, 2, 4, trim); px(ctx, bx, fy - 1, 2, 1, trim); }
    } else {
      px(ctx, bx + 1, fy - 4, 2, 4, trim); px(ctx, bx + 5, fy - 4, 2, 4, trim);
    }
    px(ctx, facing > 0 ? bx : bx + 7, fy - 12, 1, 4, trim);
    px(ctx, bx + 1, fy - 12, 6, 8, suit);
    px(ctx, bx + 1, fy - 12, 6, 1, p.glow);
    px(ctx, bx + 1, fy - 8, 6, 1, trim);
    px(ctx, bx + 1, top, 6, 3, hat);
    px(ctx, bx, top + 1, 8, 1, hat);
    px(ctx, facing > 0 ? bx + 4 : bx, top + 1, 3, 2, p.visor);
    px(ctx, bx + 2, top + 3, 4, 1, suit);
    var spark = false;
    if (pose === 'carry') {
      px(ctx, bx - 1, fy - 13, 2, 4, suit); px(ctx, bx + 7, fy - 13, 2, 4, suit);
      if (o.role !== 'hauler') {
        px(ctx, bx + 1, top - 4, 6, 4, p.hullDark);
        px(ctx, bx + 1, top - 4, 6, 1, p.hazard);
        px(ctx, bx + 2, top - 2, 4, 1, p.dim);
      }
    } else if (pose === 'push') {
      px(ctx, bx + (facing > 0 ? 7 : -3), fy - 10, 3, 2, suit);
      px(ctx, bx + (facing > 0 ? 7 : -2), fy - 12, 2, 2, trim);
    } else if (pose === 'climb') {
      px(ctx, bx - 1, fy - 14 + (f % 2 ? 2 : 0), 2, 4, suit);
      px(ctx, bx + 7, fy - 14 + (f % 2 ? 0 : 2), 2, 4, suit);
    } else if (pose === 'ride') {
      px(ctx, bx + 7, fy - 13, 2, 5, suit);
      px(ctx, bx - 1, fy - 10, 2, 3, suit);
    } else if (pose === 'weld' || pose === 'work') {
      var armY = fy - 11 + (f % 2 ? 1 : 0);
      px(ctx, facing > 0 ? bx + 7 : bx - 2, armY, 3, 2, suit);
      px(ctx, facing > 0 ? bx + 9 : bx - 3, armY - 1, 2, 2, pose === 'weld' ? p.spark : (p.worker2 || trim));
      if (pose === 'weld' || (o.role === 'rigger' && f % 2 === 0)) spark = true;
    } else if (pose === 'signal') {
      px(ctx, bx + 2, fy - 13, 2, 5, suit);
      px(ctx, bx + 3, top - 6, 1, 8, p.dim);
      var wave = (f % 2) * 2;
      px(ctx, bx + 4, top - 6 + wave, 6, 4, FLAG_RED);
      px(ctx, bx + 4, top - 6 + wave, 6, 1, p.glow);
    } else if (pose === 'inspect') {
      px(ctx, facing > 0 ? bx + 7 : bx - 3, fy - 11, 3, 2, suit);
      px(ctx, facing > 0 ? bx + 8 : bx - 5, fy - 13, 4, 3, p.hullDark);
      px(ctx, facing > 0 ? bx + 9 : bx - 4, fy - 12, 2, 1, p.accent);
    } else if (pose === 'operate') {
      px(ctx, facing > 0 ? bx + 7 : bx - 3, fy - 10 + (f % 2), 3, 2, suit);
    } else if (pose === 'cheer') {
      px(ctx, bx - 1, fy - 15, 2, 4, suit); px(ctx, bx + 7, fy - 15, 2, 4, suit);
    } else {
      px(ctx, bx - 1, fy - 11, 2, 4, suit); px(ctx, bx + 7, fy - 11, 2, 4, suit);
    }
    if (o.role === 'inspector' && pose === 'inspect') px(ctx, facing > 0 ? bx + 10 : bx - 6, fy - 14, 1, 2, p.accent);
    if (o.role === 'hauler' && pose === 'carry') {
      px(ctx, bx + 3, top - 3, 2, 2, p.accent);
      px(ctx, bx + 3, top - 8, 2, 5, p.spark);
    }
    if (spark) {
      px(ctx, cx + (facing > 0 ? 10 : -10), fy - 13, 2, 2, p.spark);
      px(ctx, cx + (facing > 0 ? 12 : -12), fy - 10 - (f % 2) * 2, 1, 1, p.glow);
    }
  }

  Renderer.prototype.drawActors = function (ctx, scene, elapsedMs) {
    var tr = this.transition, p = this.palette;
    var list = [];
    for (var i = 0; i < tr.actors.length; i++) {
      var actor = tr.actors[i];
      var smp = sampleActor(actor, elapsedMs);
      if (!smp) continue;
      list.push({ actor: actor, smp: smp });
    }
    list.sort(function (a, b) { return a.smp.y - b.smp.y; });
    for (var j = 0; j < list.length; j++) {
      var a = list[j].actor, sp = list[j].smp;
      var frame = Math.floor(elapsedMs / 110 + (a.id.length * 3) % 5) % 4;
      drawWorkerSprite(ctx, p, sp.x, sp.y, { role: a.role, pose: sp.pose, facing: sp.facing, frame: frame });
      scene.actors.push({ id: a.id, role: a.role, pose: sp.pose, x: Math.round(sp.x), y: Math.round(sp.y), propId: a.propId, opId: a.opId || null });
    }
  };

  Renderer.prototype.drawIdleCrew = function (ctx, scene, t, s) {
    var p = this.palette;
    var sp = s.animation === 'calm' ? 0.55 : 1;
    function loopPos(period, phase, span, start) {
      var cyc = ((t * sp / period) + phase) % 1;
      if (cyc < 0) cyc += 1;
      var tri = cyc < 0.5 ? cyc * 2 : (1 - cyc) * 2;
      return { x: start + tri * span, facing: cyc < 0.5 ? 1 : -1 };
    }
    var crew = [];
    var pos = loopPos(16, 0.0, 200, 120);
    crew.push({ id: 'sweeper', role: 'sweeper', pose: 'work', x: pos.x, y: FLOOR_Y, facing: pos.facing, broom: true });
    pos = loopPos(22, 0.35, 150, 150);
    crew.push({ id: 'cart-hauler', role: 'helper', pose: 'push', x: pos.x, y: FLOOR_Y, facing: pos.facing, crate: true });
    pos = loopPos(19, 0.62, 130, 180);
    crew.push({ id: 'patrol-foreman', role: 'foreman', pose: Math.sin(t * 0.5 * sp) > 0.3 ? 'signal' : 'walk', x: pos.x, y: FLOOR_Y, facing: pos.facing });
    crew.push({ id: 'rack-tech-left', role: 'tech', pose: 'work', x: 42, y: FLOOR_Y, facing: 1 });
    crew.push({ id: 'rack-tech-right', role: 'inspector', pose: 'inspect', x: 438, y: FLOOR_Y, facing: -1 });
    crew.push({ id: 'roving-tech', role: 'technician', pose: 'inspect', x: 300 + Math.round(Math.sin(t * sp * 0.25) * 30), y: FLOOR_Y, facing: Math.sin(t * sp * 0.25) > 0 ? 1 : -1 });
    for (var i = 0; i < crew.length; i++) {
      var c = crew[i];
      var frame = Math.floor(t * sp * 7 + i * 2) % 4;
      drawWorkerSprite(ctx, p, c.x, c.y, { role: c.role, pose: c.pose, facing: c.facing, frame: frame });
      var cx = Math.round(c.x);
      if (c.broom) { px(ctx, cx + c.facing * 6, FLOOR_Y - 6, 2, 6, p.dim); px(ctx, cx + c.facing * 5, FLOOR_Y - 1, 6, 1, p.hazard); }
      if (c.crate) { px(ctx, cx + c.facing * 8 - (c.facing < 0 ? 8 : 0), FLOOR_Y - 8, 8, 6, p.hullDark); px(ctx, cx + c.facing * 8 - (c.facing < 0 ? 8 : 0), FLOOR_Y - 8, 8, 1, p.hazard); px(ctx, cx + c.facing * 8 - (c.facing < 0 ? 6 : -2), FLOOR_Y - 6, 4, 2, p.dim); }
      scene.idleCrew.push({ id: c.id, role: c.role, pose: c.pose, x: cx, y: c.y });
    }
  };

  Renderer.prototype.drawEffects = function (ctx, scene, elapsedMs, t) {
    var tr = this.transition, p = this.palette;
    var dur = Math.max(120, 220 * tr.phases.totalDurationMs / tr.requestedDurationMs);
    for (var i = 0; i < tr.events.length; i++) {
      var ev = tr.events[i];
      var dt = elapsedMs - ev.t;
      if (dt < 0 || dt > dur) continue;
      var f = dt / dur;
      var a = 1 - f;
      if (ev.type === 'cut' || ev.type === 'weld') {
        scene.sparks++;
        var spread = 3 + f * 7;
        ctx.globalAlpha = a;
        px(ctx, ev.x - spread, ev.y - 2, 3, 2, p.spark);
        px(ctx, ev.x + spread, ev.y - 3, 2, 2, p.spark);
        px(ctx, ev.x, ev.y - 4 - spread, 2, 2, p.spark);
        px(ctx, ev.x - 2, ev.y + spread * 0.5, 2, 2, ev.type === 'weld' ? p.segmentOn : p.hazard);
        ctx.globalAlpha = (1 - f) * 0.4;
        px(ctx, ev.x - 10, ev.y - 5, 20, 10, ev.type === 'weld' ? p.glow : p.spark);
        ctx.globalAlpha = 1;
      } else if (ev.type === 'scrap') {
        ctx.globalAlpha = a * 0.8;
        px(ctx, ev.x - 6 - f * 4, ev.y - 2 - f * 6, 3, 3, p.hazard);
        ctx.globalAlpha = 1;
      } else if (ev.type === 'pickup') {
        ctx.globalAlpha = a * 0.8;
        px(ctx, ev.x - 8, ev.y - 8 - f * 4, 16, 1, p.accent);
        ctx.globalAlpha = 1;
      }
    }
    var ph = tr.phases;
    if (elapsedMs >= ph.inspectStartMs && elapsedMs <= ph.inspectEndMs) {
      var insp = null;
      for (var j = 0; j < tr.actors.length; j++) {
        if (tr.actors[j].role === 'inspector') { insp = sampleActor(tr.actors[j], elapsedMs); break; }
      }
      if (insp) {
        for (var k = 0; k < tr.changedDigits.length; k++) {
          var di = tr.changedDigits[k];
          var cx = DIGIT_X[di] + DIGIT_W / 2, cy = 78;
          scene.scans++;
          ctx.globalAlpha = 0.4 + 0.15 * Math.sin(t * 12 + k);
          ctx.strokeStyle = p.accent;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(insp.x, insp.y - 13);
          ctx.lineTo(cx, cy);
          ctx.stroke();
          px(ctx, Math.round(cx - 22), Math.round(cy + ((Math.floor(t * 40 + k * 7) % 80) - 40)), 44, 1, p.accent);
          ctx.globalAlpha = 1;
        }
      }
    }
  };

  Renderer.prototype.getScene = function () { return this.scene; };

  Renderer.prototype.drawCard = function (label, value, x, y, icon) {
    var ctx = this.ctx;
    var p = this.palette;
    px(ctx, x, y, 80, 42, p.card);
    px(ctx, x, y, 80, 2, p.dim);
    px(ctx, x, y + 40, 80, 2, p.dim);
    px(ctx, x, y, 2, 42, p.dim);
    px(ctx, x + 78, y, 2, 42, p.dim);
    drawText(ctx, label, x + 18, y + 5, 1, p.date);
    if (icon === 'thermo') {
      px(ctx, x + 7, y + 9, 3, 12, p.accent);
      px(ctx, x + 6, y + 20, 5, 5, p.segmentOn);
      px(ctx, x + 8, y + 12, 1, 9, p.bg);
    } else if (icon === 'drop') {
      px(ctx, x + 8, y + 10, 3, 4, p.accent);
      px(ctx, x + 6, y + 14, 7, 7, p.accent);
      px(ctx, x + 7, y + 21, 5, 2, p.accent);
      px(ctx, x + 7, y + 22, 3, 2, p.bg);
    }
    drawText(ctx, value, x + 16, y + 22, 2, p.segmentOn);
  };

  Renderer.prototype.drawLaddersLegacy = function () {
    var ctx = this.ctx;
    var p = this.palette;
    for (var i = 0; i < LADDER_X.length; i++) {
      var x = LADDER_X[i];
      px(ctx, x, 126, 2, 88, p.dim);
      px(ctx, x + 8, 126, 2, 88, p.dim);
      for (var y = 132; y < 212; y += 8) px(ctx, x + 2, y, 6, 2, p.grid);
      px(ctx, x - 2, 124, 14, 3, p.hullDark);
    }
  };

  Renderer.prototype.drawWorkerLegacy = function (x, y, frame, facing, carrying, carriedVertical, carryingColor) {
    var ctx = this.ctx;
    var p = this.palette;
    x = Math.round(x);
    y = Math.round(y);
    // helmet + visor
    px(ctx, x + 1, y, 6, 3, p.helmet);
    px(ctx, x + (facing < 0 ? 0 : 3), y + 1, 4, 2, p.visor);
    // body suit + backpack
    px(ctx, x + 1, y + 3, 6, 4, p.worker);
    px(ctx, x + (facing < 0 ? 0 : 6), y + 3, 2, 3, p.worker2);
    // legs (two-frame walk)
    if (frame % 2 === 0) {
      px(ctx, x + 1, y + 7, 2, 3, p.worker2);
      px(ctx, x + 5, y + 7, 2, 2, p.worker2);
      px(ctx, x + 6, y + 9, 2, 2, p.worker2);
    } else {
      px(ctx, x + 3, y + 7, 2, 3, p.worker2);
      px(ctx, x + 6, y + 6, 2, 2, p.worker2);
      px(ctx, x, y + 8, 2, 2, p.worker2);
    }
    // arm holding the carried digit segment
    px(ctx, x + (facing < 0 ? -1 : 7), y + 4, 2, 2, p.worker);
    if (carrying) {
      var col = carryingColor || p.glow;
      if (carriedVertical) {
        px(ctx, x + (facing < 0 ? -4 : 8), y - 1, 2, 9, col);
        px(ctx, x + (facing < 0 ? -5 : 8), y, 1, 7, col);
      } else {
        px(ctx, x + (facing < 0 ? -5 : 3), y - 2, 11, 3, col);
        px(ctx, x + (facing < 0 ? -4 : 4), y - 3, 9, 1, col);
      }
    }
  };

  Renderer.prototype.drawTransitionLegacy = function (t, elapsedMs) {
    var tr = this.transition;
    var ctx = this.ctx;
    var p = this.palette;
    var s = this.settings;
    var calm = s.animation === 'calm';
    var dur = Math.max(1, tr.durationMs || tr.totalDurationMs || 1);
    var progress = clamp01(elapsedMs / dur);
    var speedFactor = (s.animation_speed || 1);

    for (var i = 0; i < tr.jobs.length; i++) {
      var job = tr.jobs[i];
      if (elapsedMs < job.startMs || elapsedMs > job.endMs) continue;
      var pRaw = (elapsedMs - job.startMs) / job.durationMs;
      var ladderX = LADDER_X[job.ladder % LADDER_X.length];
      var digitX = DIGIT_X[job.digitIndex];
      var targetY = DIGIT_Y + SEG_CENTER_Y[job.segment];
      var vertical = SEG_VERTICAL[job.segment];
      var frame = Math.floor((elapsedMs / (calm ? 280 : 180)) + i);
      var climberX = ladderX + 1;
      var x, y, facing = 1, carrying = false, carriedVertical = vertical;
      var applied = elapsedMs >= job.applyAtMs;
      if (job.action === 'install') {
        carrying = !applied;
      } else {
        carrying = applied;
      }
      var carryColor = job.action === 'install' ? p.glow : p.segmentOff;
      // Phase: climb up 0..0.40, work 0.40..0.54, climb down 0.54..0.88, exit 0.88..1
      if (pRaw < 0.40) {
        var q = pRaw / 0.40;
        y = DECK_Y - 9 - q * (DECK_Y - 9 - targetY + 4);
        x = climberX;
        frame = Math.floor(elapsedMs / (calm ? 300 : 200));
      } else if (pRaw < 0.54) {
        y = targetY - 4;
        x = climberX;
        frame = Math.floor(elapsedMs / (calm ? 160 : 100));
      } else if (pRaw < 0.88) {
        var q2 = (pRaw - 0.54) / 0.34;
        y = targetY - 4 + q2 * (DECK_Y - 9 - (targetY - 4));
        x = climberX;
        frame = Math.floor(elapsedMs / (calm ? 300 : 200));
      } else {
        var q3 = (pRaw - 0.88) / 0.12;
        y = DECK_Y - 9;
        var side = digitX < 240 ? -1 : 1;
        x = climberX + side * q3 * 26;
        facing = side;
        frame = Math.floor(elapsedMs / (calm ? 220 : 140));
        carrying = false;
      }
      if (pRaw >= 0.40 && pRaw < 0.54) {
        // worker at the digit slot; segment snaps in at applyAtMs
        facing = digitX < x ? -1 : 1;
      }
      this.drawWorker(x, y, frame, facing, carrying, carriedVertical, carryColor);
      // Spark burst at the segment slot when it is installed/removed.
      if (applied && elapsedMs - job.applyAtMs < (calm ? 180 : 260)) {
        var sx = digitX + (vertical ? 35 : 20);
        var sy = targetY;
        var sp = (elapsedMs - job.applyAtMs) / (calm ? 180 : 260);
        ctx.globalAlpha = 1 - sp;
        px(ctx, sx - 4 - sp * 4, sy - 2, 3, 3, p.spark);
        px(ctx, sx + 4 + sp * 4, sy - 4, 2, 2, p.spark);
        px(ctx, sx, sy - 8 - sp * 4, 2, 2, p.spark);
        ctx.globalAlpha = 1;
      }
      // carried segment glides from ladder to slot during work phase
      if (pRaw >= 0.40 && pRaw < 0.47 && job.action === 'install') {
        var g = (pRaw - 0.40) / 0.07;
        var barX = ladderX + 4 + (digitX - ladderX) * g;
        var barY = targetY;
        if (vertical) px(ctx, barX, barY - 6, 2, 10, p.glow);
        else px(ctx, barX - 4, barY, 10, 2, p.glow);
      }
    }
    // Larger crew for hour and midnight
    if (tr.extraCrew > 0) {
      for (var e = 0; e < tr.extraCrew; e++) {
        var dir = e % 2 === 0 ? 1 : -1;
        var baseX = dir > 0 ? (30 + ((elapsedMs * 0.035 * speedFactor * (1 + e * 0.07)) % (W - 60)))
          : (W - 42 - ((elapsedMs * 0.032 * speedFactor * (1 + e * 0.05)) % (W - 60)));
        var ey = DECK_Y - 10;
        var ef = Math.floor(elapsedMs / 160 + e);
        var carryingExtra = e % 2 === 0;
        this.drawWorker(baseX, ey, ef, dir, carryingExtra, e % 3 === 0,
          tr.kind === 'midnight' ? p.accent : p.glow);
      }
      // Midnight: extra crew on the upper gantry
      if (tr.kind === 'midnight') {
        var gantryY = 28;
        for (var g2 = 0; g2 < 4; g2++) {
          var gx = 40 + g2 * 110 + ((elapsedMs * 0.025) % 40);
          this.drawWorker(gx, gantryY, Math.floor(elapsedMs / 150 + g2), g2 % 2 ? -1 : 1, g2 % 2 === 0, false, p.spark);
        }
        // spotlight sweep
        ctx.globalAlpha = 0.12;
        px(ctx, (elapsedMs * 0.06) % W, 0, 60, H, p.accent);
        ctx.globalAlpha = 1;
      }
      // crew scale badge during hour/midnight for clarity
      drawText(ctx, tr.kind === 'midnight' ? 'WATCH CHANGE' : 'SHIFT CHANGE', 8, DECK_Y - 12, 1, p.badge);
    }
  };

  Renderer.prototype.drawIdleCrewLegacy = function (t) {
    var p = this.palette;
    var s = this.settings;
    // Two tiny engineers on routine rounds at the bottom deck.
    var x1 = 130 + ((t * 14 * (s.animation_speed || 1)) % 200);
    var x2 = 340 - ((t * 11 * (s.animation_speed || 1)) % 180);
    var frame = Math.floor(t * 4);
    this.drawWorker(x1, DECK_Y - 10, frame, 1, false, false, p.glow);
    this.drawWorker(x2, DECK_Y - 10, frame + 1, -1, true, false, p.accent);
  };

  Renderer.prototype.drawNow = function (perfNowMs) {
    this.nowPerf = perfNowMs;
    var elapsed = this.transition ? (perfNowMs - this.transitionStartPerf) : 0;
    if (this.transition) this.updateTransition(elapsed);
    this.redraw(elapsed);
    return !!this.transition;
  };

  Renderer.prototype.getVisualDigits = function () { return this.visualDigits.slice(); };

  return {
    W: W,
    H: H,
    PALETTES: PALETTES,
    FONT: FONT,
    Renderer: Renderer,
    paletteFor: paletteFor,
    drawText: drawText
  };
});
