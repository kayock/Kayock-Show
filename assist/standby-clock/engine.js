/* Kayock Show v0.7 Engineering Clock - pure engine (no DOM, no network).
 * Shared by the preview page and the isolated test harness.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.KayockClockEngine = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var SEGMENTS = {
    '0': ['a', 'b', 'c', 'd', 'e', 'f'],
    '1': ['b', 'c'],
    '2': ['a', 'b', 'd', 'e', 'g'],
    '3': ['a', 'b', 'c', 'd', 'g'],
    '4': ['b', 'c', 'f', 'g'],
    '5': ['a', 'c', 'd', 'f', 'g'],
    '6': ['a', 'c', 'd', 'e', 'f', 'g'],
    '7': ['a', 'b', 'c'],
    '8': ['a', 'b', 'c', 'd', 'e', 'f', 'g'],
    '9': ['a', 'b', 'c', 'd', 'f', 'g'],
    ' ': []
  };
  var ALL_SEGMENTS = ['a', 'b', 'c', 'd', 'e', 'f', 'g'];
  var PALETTES = ['bridge_amber', 'starfleet_teal', 'crimson_alert', 'mono_green', 'night_blue'];
  var ANIMATION_MODES = ['full', 'calm', 'off'];
  var STANDBY_MODES = ['expressive_eyes', 'engineering_clock'];
  var ACTIVITY_TYPES = ['wake_word', 'touch', 'voice_response', 'story', 'audiobook', 'timer', 'stop_button'];
  var ACTIVITY_PRIORITY = {
    stop_button: 100,
    wake_word: 80,
    touch: 80,
    voice_response: 70,
    timer: 65,
    story: 60,
    audiobook: 60
  };

  function pad2(n) { return n < 10 ? '0' + n : '' + n; }

  function sameDay(a, b) {
    return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
  }

  function dateKey(d) {
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }

  function formatTime(date, use24h) {
    var h = date.getHours();
    var m = date.getMinutes();
    var s = date.getSeconds();
    var hour12 = h % 12;
    if (hour12 === 0) hour12 = 12;
    var shownHour = use24h ? h : hour12;
    var hh = pad2(shownHour);
    var mm = pad2(m);
    var first = (use24h || shownHour >= 10) ? hh.charAt(0) : ' ';
    var digits = [first, hh.charAt(1), mm.charAt(0), mm.charAt(1)];
    return {
      epochMs: date.getTime(),
      hours24: h,
      minutes: m,
      seconds: s,
      hourText: hh,
      minuteText: mm,
      digits: digits,
      use24h: !!use24h,
      meridiem: use24h ? '' : (h < 12 ? 'AM' : 'PM'),
      text: (use24h ? hh : String(shownHour)) + ':' + mm,
      dateKey: dateKey(date),
      date: date
    };
  }

  function digitSegments(ch) {
    return (SEGMENTS[ch] || []).slice();
  }

  function segmentDiff(prevDigits, nextDigits) {
    var out = [];
    for (var i = 0; i < 4; i++) {
      var a = digitSegments(prevDigits[i]);
      var b = digitSegments(nextDigits[i]);
      var add = [];
      var remove = [];
      for (var j = 0; j < ALL_SEGMENTS.length; j++) {
        var seg = ALL_SEGMENTS[j];
        var inA = a.indexOf(seg) !== -1;
        var inB = b.indexOf(seg) !== -1;
        if (!inA && inB) add.push(seg);
        if (inA && !inB) remove.push(seg);
      }
      if (add.length || remove.length) {
        out.push({ digitIndex: i, add: add, remove: remove });
      }
    }
    return out;
  }

  function classifyTransition(prev, next) {
    if (!prev || !next) return null;
    if (prev.dateKey !== next.dateKey) return 'midnight';
    if (prev.hours24 !== next.hours24) return 'hour';
    if (prev.minutes !== next.minutes) return 'minute';
    return null;
  }

  function crewScaleFor(kind) {
    if (kind === 'midnight') return 3.0;
    if (kind === 'hour') return 1.8;
    return 1.0;
  }

  function transitionDurationMs(kind, animationMode, speed) {
    var base = kind === 'midnight' ? 14000 : (kind === 'hour' ? 11500 : 9500);
    var modeFactor = animationMode === 'calm' ? 1.35 : 1.0;
    var sp = Number(speed) > 0 ? Number(speed) : 1.0;
    return Math.round(base * modeFactor / sp);
  }

  var LAYOUT = {
    W: 480, H: 240,
    DIGIT_X: [126, 186, 254, 314], DIGIT_Y: 36, DIGIT_W: 40, DIGIT_H: 82,
    FLOOR_Y: 204,
    SCRAP: { x: 244, y: 190 },
    RACK_LEFT: { x: 56, y: 184 },
    RACK_RIGHT: { x: 420, y: 184 },
    DOCK_LEFT: { x: 70, y: 204 },
    DOCK_RIGHT: { x: 410, y: 204 },
    DOOR_LEFT: { x: 16, y: 204 },
    DOOR_RIGHT: { x: 464, y: 204 },
    HATCH: { x: 240, y: 204 }
  };
  var SEG_RECT = {
    a: [3, 0, 34, 9], b: [31, 3, 9, 31], c: [31, 42, 9, 31], d: [3, 73, 34, 9],
    e: [0, 42, 9, 31], f: [0, 3, 9, 31], g: [3, 34, 34, 8]
  };
  var MINUTE_STYLES = ['ladder_scaffold', 'lift_relay', 'crane_scaffold', 'ladder_lift'];
  var STYLE_PROPS = {
    ladder_scaffold: ['ladder', 'scaffold'],
    lift_relay: ['lift', 'ladder'],
    crane_scaffold: ['crane', 'scaffold'],
    ladder_lift: ['ladder', 'lift'],
    shift_change: ['ladder', 'scaffold'],
    watch_change: ['crane', 'scaffold']
  };
  var PROP_TYPES = ['ladder', 'scaffold', 'lift', 'crane'];
  var POSES = ['idle', 'walk', 'carry', 'push', 'climb', 'ride', 'work', 'weld', 'signal', 'inspect', 'operate', 'cheer'];
  var ACTOR_ROLES = ['foreman', 'inspector', 'porter', 'rigger', 'welder', 'technician', 'operator', 'hauler', 'helper'];

  function segmentRect(digitIndex, seg) {
    var r = SEG_RECT[seg];
    if (!r) return null;
    return { x: LAYOUT.DIGIT_X[digitIndex] + r[0], y: LAYOUT.DIGIT_Y + r[1], w: r[2], h: r[3] };
  }
  function segmentSlotPoint(digitIndex, seg) {
    var r = segmentRect(digitIndex, seg);
    return { x: r.x + r.w / 2, y: r.y + r.h / 2 };
  }
  function propSiteX(type, digitIndex) {
    var dx = LAYOUT.DIGIT_X[digitIndex];
    if (type === 'ladder') return dx - 10;
    if (type === 'scaffold') return dx + 22;
    if (type === 'lift') return dx + 50;
    return dx - 34;
  }
  function round1(n) { return Math.round(n * 10) / 10; }
  function pxDist(ax, ay, bx, by) { var dx = ax - bx, dy = ay - by; return Math.sqrt(dx * dx + dy * dy); }
  function nearestDockX(x) { return x < 240 ? LAYOUT.DOCK_LEFT.x : LAYOUT.DOCK_RIGHT.x; }
  function nearestDoorX(x) { return x < 240 ? LAYOUT.DOOR_LEFT.x : LAYOUT.DOOR_RIGHT.x; }
  function exitXFor(x) { return LAYOUT.HATCH.x; }
  function nearestExitForHaul(x) { return Math.abs(x - LAYOUT.HATCH.x) <= 160 ? LAYOUT.HATCH.x : nearestDoorX(x); }
  function nearestRack(slotX) { return slotX < 240 ? LAYOUT.RACK_LEFT : LAYOUT.RACK_RIGHT; }
  function polylineLength(points) {
    var total = 0;
    for (var i = 0; i < points.length - 1; i++) total += pxDist(points[i].x, points[i].y, points[i + 1].x, points[i + 1].y);
    return total;
  }
  function pointAtFraction(points, frac) {
    var total = polylineLength(points);
    if (total <= 0) return { x: points[0].x, y: points[0].y };
    var d = Math.max(0, Math.min(1, frac)) * total;
    for (var i = 0; i < points.length - 1; i++) {
      var segLen = pxDist(points[i].x, points[i].y, points[i + 1].x, points[i + 1].y);
      if (d <= segLen || i === points.length - 2) {
        var f = segLen > 0 ? Math.min(1, d / segLen) : 0;
        return { x: points[i].x + (points[i + 1].x - points[i].x) * f, y: points[i].y + (points[i + 1].y - points[i].y) * f };
      }
      d -= segLen;
    }
    return points[points.length - 1];
  }
  function samplePolyline(points, t0, t1) {
    t0 = Math.round(t0); t1 = Math.round(t1);
    var span = Math.max(1, t1 - t0);
    var n = Math.max(2, Math.min(Math.ceil(span / 80), span));
    var out = [];
    var lastT = t0 - 1;
    for (var k = 0; k <= n; k++) {
      var frac = k / n;
      var t = k === n ? t1 : Math.round(t0 + span * frac);
      if (t <= lastT) t = lastT + 1;
      if (t > t1) t = t1;
      if (t <= lastT) break;
      var p = pointAtFraction(points, frac);
      out.push({ t: t, x: round1(p.x), y: round1(p.y) });
      lastT = t;
    }
    return out;
  }
  function Track() { this.kf = []; }
  Track.prototype.at = function (t, x, y, pose, facing) {
    t = Math.round(t); x = round1(x); y = round1(y);
    var last = this.kf[this.kf.length - 1];
    if (last && t < last.t) t = last.t;
    if (last && t === last.t) {
      last.x = x; last.y = y; last.pose = pose;
      if (facing !== undefined) last.facing = facing;
      return this;
    }
    var k = { t: t, x: x, y: y, pose: pose };
    if (facing !== undefined) k.facing = facing;
    this.kf.push(k);
    return this;
  };
  Track.prototype.hold = function (t0, t1, x, y, pose, facing) {
    if (t1 < t0) return this;
    this.at(t0, x, y, pose, facing);
    this.at(t1, x, y, pose, facing);
    return this;
  };
  Track.prototype.move = function (t0, t1, x0, y0, x1, y1, pose, facing) {
    var f = facing !== undefined ? facing : (x1 >= x0 ? 1 : -1);
    if (t1 <= t0) { this.at(t0, x1, y1, pose, f); return this; }
    this.at(t0, x0, y0, pose, f);
    this.at(t1, x1, y1, pose, f);
    return this;
  };
  function workPosFor(prop, segment) {
    var s = segmentSlotPoint(prop.digitIndex, segment);
    if (prop.type === 'crane') return { x: s.x, y: s.y + 12 };
    if (prop.type === 'lift') return { x: prop.siteX + 2, y: s.y + 10 };
    if (prop.type === 'scaffold') return { x: prop.siteX + 4, y: s.y + 10 };
    return { x: prop.siteX + 5, y: s.y + 10 };
  }

  function ladderForDigit(digitIndex) {
    // Ladders sit beside the digit columns: left of digit 0, between 0/1, beside
    // the colon, between 2/3 and right of digit 3.
    var ladders = [0, 1, 2, 3];
    return ladders[digitIndex] || 0;
  }

  function planTransitionLegacy(prev, next, opts) {
    opts = opts || {};
    var kind = classifyTransition(prev, next);
    if (!kind) return null;
    var changes = segmentDiff(prev.digits, next.digits);
    var dateChanged = prev.dateKey !== next.dateKey;
    var animationMode = opts.animationMode || 'full';
    var speed = opts.speed || 1;
    var duration = transitionDurationMs(kind, animationMode, speed);
    var jobs = [];
    var seq = 0;
    var stagger = animationMode === 'calm' ? 260 : 170;
    for (var c = 0; c < changes.length; c++) {
      var ch = changes[c];
      for (var ri = 0; ri < ch.remove.length; ri++) {
        jobs.push({
          id: kind + '-' + (seq++),
          kind: kind,
          action: 'remove',
          digitIndex: ch.digitIndex,
          segment: ch.remove[ri],
          ladder: ladderForDigit(ch.digitIndex),
          startMs: 0,
          durationMs: duration,
          applyAtMs: 0,
          endMs: 0
        });
      }
      for (var ai = 0; ai < ch.add.length; ai++) {
        jobs.push({
          id: kind + '-' + (seq++),
          kind: kind,
          action: 'install',
          digitIndex: ch.digitIndex,
          segment: ch.add[ai],
          ladder: ladderForDigit(ch.digitIndex),
          startMs: 0,
          durationMs: duration,
          applyAtMs: 0,
          endMs: 0
        });
      }
    }
    // Stagger workers so they do not overlap exactly, but keep the total crew
    // on the ladders at the same time for the larger hour/midnight crew.
    var maxStagger = kind === 'minute' ? Math.min(jobs.length * stagger, 640)
      : Math.min(jobs.length * stagger, 900);
    for (var i = 0; i < jobs.length; i++) {
      var delay = jobs.length > 1 ? (i * (maxStagger / Math.max(1, jobs.length - 1))) : 0;
      jobs[i].startMs = Math.round(delay);
      jobs[i].applyAtMs = Math.round(delay + duration * 0.47);
      jobs[i].endMs = Math.round(delay + duration);
    }
    var extraCrew = kind === 'midnight' ? 6 : (kind === 'hour' ? 3 : 0);
    return {
      kind: kind,
      dateChanged: dateChanged,
      dateFrom: prev.dateKey,
      dateTo: next.dateKey,
      prevDigits: prev.digits.slice(),
      nextDigits: next.digits.slice(),
      prevSegments: prev.digits.map(digitSegments),
      nextSegments: next.digits.map(digitSegments),
      jobs: jobs,
      extraCrew: extraCrew,
      crewScale: crewScaleFor(kind),
      totalDurationMs: jobs.length ? Math.max.apply(null, jobs.map(function (j) { return j.endMs; })) : duration,
      dateSwapAtMs: Math.round(duration * 0.55),
      animationMode: animationMode
    };
  }

  function segmentsToDigit(segs) {
    if (!segs) return null;
    if (segs.length === 0) return ' ';
    for (var d = 0; d < 10; d++) {
      var ds = SEGMENTS[String(d)];
      if (ds.length === segs.length && ds.every(function (x) { return segs.indexOf(x) !== -1; })) {
        return String(d);
      }
    }
    return null;
  }

  /* Apply a finished job to a working set of per-digit segment arrays. */
  function applyJobToSegments(segmentState, job) {
    var segs = segmentState[job.digitIndex];
    if (!segs) return segmentState;
    var idx = segs.indexOf(job.segment);
    if (job.action === 'install') {
      if (idx === -1) segs.push(job.segment);
    } else if (idx !== -1) {
      segs.splice(idx, 1);
    }
    return segmentState;
  }

  /* Compatibility helper: apply one job to a digit-character array.  Use
   * applyJobToSegments for partial transitions, because a digit can pass
   * through shapes that are not a valid 0-9 glyph while workers swap pieces. */
  function applyJob(digits, job) {
    var segs = digitSegments(digits[job.digitIndex]);
    applyJobToSegments([segs], { digitIndex: 0, action: job.action, segment: job.segment });
    var match = segmentsToDigit(segs);
    if (match !== null) digits[job.digitIndex] = match;
    return digits;
  }

  /* Pure simulation helper: apply all jobs completed by elapsedMs. */
  function simulateTransitionLegacy(transition, elapsedMs) {
    var segs = transition.prevDigits.map(function (d) { return digitSegments(d); });
    for (var i = 0; i < transition.jobs.length; i++) {
      if (elapsedMs >= transition.jobs[i].applyAtMs) applyJobToSegments(segs, transition.jobs[i]);
    }
    return segs.map(function (s, i) {
      var m = segmentsToDigit(s);
      return m === null ? transition.prevDigits[i] : m;
    });
  }

  function nextSecondDelay(nowMs) {
    var rem = nowMs % 1000;
    if (rem < 0) rem += 1000;
    var d = 1000 - rem;
    return d < 40 ? d + 1000 : d;
  }

  function nextMinuteDelay(nowMs) {
    var rem = nowMs % 60000;
    if (rem < 0) rem += 60000;
    return 60000 - rem;
  }

  /* Monotonic drift-compensated local clock. Never calls the network. */
  function ClockSync(nowFn, perfFn, resyncMs) {
    this.nowFn = nowFn || function () { return Date.now(); };
    this.perfFn = perfFn || function () { return (typeof performance !== 'undefined' ? performance.now() : Date.now()); };
    this.resyncMs = resyncMs || 60000;
    this.anchorEpochMs = this.nowFn();
    this.anchorPerfMs = this.perfFn();
    this.lastResyncPerfMs = this.anchorPerfMs;
    this.resyncCount = 0;
  }
  ClockSync.prototype.resync = function () {
    this.anchorEpochMs = this.nowFn();
    this.anchorPerfMs = this.perfFn();
    this.lastResyncPerfMs = this.anchorPerfMs;
    this.resyncCount++;
    return this.anchorEpochMs;
  };
  ClockSync.prototype.now = function () {
    var p = this.perfFn();
    if (p - this.lastResyncPerfMs >= this.resyncMs) this.resync();
    return this.anchorEpochMs + (p - this.anchorPerfMs);
  };

  /* Local simulated clock used only by the isolated preview/testing. */
  function SimClock(startMs, speed) {
    this.startMs = startMs;
    this.speed = speed || 1;
    this.perf0 = (typeof performance !== 'undefined' ? performance.now() : Date.now());
    this.offsetMs = 0;
  }
  SimClock.prototype.now = function () {
    var p = (typeof performance !== 'undefined' ? performance.now() : Date.now());
    return this.startMs + this.offsetMs + (p - this.perf0) * this.speed;
  };
  SimClock.prototype.setTime = function (ms) {
    this.startMs = ms;
    this.offsetMs = 0;
    this.perf0 = (typeof performance !== 'undefined' ? performance.now() : Date.now());
  };
  SimClock.prototype.advance = function (ms) {
    this.startMs += ms;
  };

  /* Standby arbitration. Expressive eyes remain the default standby mode. */
  function StandbyController(opts) {
    opts = opts || {};
    this.standbyMode = STANDBY_MODES.indexOf(opts.standbyMode) !== -1 ? opts.standbyMode : 'expressive_eyes';
    this.active = {};
    this.stopLatched = false;
    this.history = [];
    this.onChange = typeof opts.onChange === 'function' ? opts.onChange : null;
  }
  StandbyController.prototype._emit = function () {
    if (this.onChange) this.onChange(this.snapshot());
  };
  StandbyController.prototype.selectMode = function (mode) {
    if (STANDBY_MODES.indexOf(mode) === -1) return false;
    this.standbyMode = mode;
    this._emit();
    return true;
  };
  StandbyController.prototype.setActivity = function (type, active) {
    if (ACTIVITY_TYPES.indexOf(type) === -1) return false;
    var on = !!active;
    if (type === 'stop_button') {
      if (on) {
        this.stopLatched = true;
        this.active.stop_button = true;
      }
      // STOP stays latched until an explicit clearStop().
    } else if (on) {
      this.active[type] = true;
    } else {
      delete this.active[type];
    }
    this.history.push({ type: type, active: on, at: this.now ? this.now() : 0 });
    if (this.history.length > 64) this.history.shift();
    this._emit();
    return true;
  };
  StandbyController.prototype.interrupt = function (type) {
    return this.setActivity(type, true);
  };
  StandbyController.prototype.clearActivity = function (type) {
    if (type === 'stop_button') return this.clearStop();
    return this.setActivity(type, false);
  };
  StandbyController.prototype.clearStop = function () {
    this.stopLatched = false;
    delete this.active.stop_button;
    this._emit();
    return true;
  };
  StandbyController.prototype.clearAll = function () {
    this.active = {};
    this.stopLatched = false;
    this._emit();
    return true;
  };
  StandbyController.prototype.snapshot = function () {
    var types = Object.keys(this.active);
    var top = null;
    var topPriority = -1;
    for (var i = 0; i < types.length; i++) {
      var p = ACTIVITY_PRIORITY[types[i]] || 0;
      if (p > topPriority) { topPriority = p; top = types[i]; }
    }
    if (this.stopLatched) { top = 'stop_button'; topPriority = ACTIVITY_PRIORITY.stop_button; }
    var idle = types.length === 0 && !this.stopLatched;
    var clockVisible = this.standbyMode === 'engineering_clock' && idle;
    return {
      standbyMode: this.standbyMode,
      stopLatched: this.stopLatched,
      active: types.slice(),
      topPriority: top,
      priorityRank: topPriority < 0 ? 0 : topPriority,
      idle: idle,
      clockMode: 'engineering_clock',
      clockVisible: clockVisible,
      expressiveEyesActive: !clockVisible,
      reason: clockVisible ? 'standby_engineering_clock'
        : (top ? ('priority_' + top) : (this.standbyMode === 'expressive_eyes' ? 'default_expressive_eyes' : 'engineering_clock_selected_idle'))
    };
  };

  function defaultSettings() {
    return {
      standby_mode: 'expressive_eyes',
      use_24h: false,
      palette: 'bridge_amber',
      brightness: 85,
      animation: 'full',
      animation_speed: 1.0,
      show_date: true,
      show_temperature: false,
      show_humidity: false,
      temperature_f: 72,
      humidity_pct: 38
    };
  }

  function clamp(n, lo, hi) {
    n = Number(n);
    if (!isFinite(n)) return lo;
    return Math.min(hi, Math.max(lo, n));
  }

  function normalizeSettings(input) {
    var base = defaultSettings();
    input = (input && typeof input === 'object') ? input : {};
    var out = {};
    out.standby_mode = STANDBY_MODES.indexOf(input.standby_mode) !== -1 ? input.standby_mode : base.standby_mode;
    out.use_24h = typeof input.use_24h === 'boolean' ? input.use_24h : base.use_24h;
    out.palette = PALETTES.indexOf(input.palette) !== -1 ? input.palette : base.palette;
    out.brightness = Math.round(clamp(input.brightness === undefined ? base.brightness : input.brightness, 15, 100));
    out.animation = ANIMATION_MODES.indexOf(input.animation) !== -1 ? input.animation : base.animation;
    out.animation_speed = Math.round(clamp(input.animation_speed === undefined ? base.animation_speed : input.animation_speed, 0.5, 2.0) * 20) / 20;
    out.show_date = typeof input.show_date === 'boolean' ? input.show_date : base.show_date;
    out.show_temperature = typeof input.show_temperature === 'boolean' ? input.show_temperature : base.show_temperature;
    out.show_humidity = typeof input.show_humidity === 'boolean' ? input.show_humidity : base.show_humidity;
    out.temperature_f = Math.round(clamp(input.temperature_f === undefined ? base.temperature_f : input.temperature_f, -40, 140));
    out.humidity_pct = Math.round(clamp(input.humidity_pct === undefined ? base.humidity_pct : input.humidity_pct, 0, 100));
    return out;
  }

  function planTransition(prev, next, opts) {
    opts = opts || {};
    var kind = classifyTransition(prev, next);
    if (!kind) return null;
    var animationMode = opts.animationMode || 'full';
    var speed = Number(opts.speed) > 0 ? Number(opts.speed) : 1;
    var calm = animationMode === 'calm';
    var D = transitionDurationMs(kind, animationMode, speed);
    var k = D / 10000;
    var actorSpeed = 0.20 * speed * (calm ? 0.85 : 1);
    var pieceSpeed = 0.11 * speed * (calm ? 0.85 : 1);
    var propSpeed = 0.18 * speed * (calm ? 0.85 : 1);
    var style = kind === 'midnight' ? 'watch_change' : (kind === 'hour' ? 'shift_change' : MINUTE_STYLES[((next.minutes % 4) + 4) % 4]);
    var changes = segmentDiff(prev.digits, next.digits);
    var arriveEndMs = Math.round(D * 0.18);
    var setupEndMs = Math.round(D * 0.26);
    var workStartMs = setupEndMs;
    var props = [], ops = [], propSeq = 0;

    // ---- per-digit props and balanced op queues ----
    for (var c = 0; c < changes.length; c++) {
      var ch = changes[c];
      var digitOps = [];
      ch.remove.forEach(function (seg) {
        digitOps.push({ id: kind + '-d' + ch.digitIndex + '-remove-' + seg, kind: kind, action: 'remove', digitIndex: ch.digitIndex, segment: seg });
      });
      ch.add.forEach(function (seg) {
        digitOps.push({ id: kind + '-d' + ch.digitIndex + '-install-' + seg, kind: kind, action: 'install', digitIndex: ch.digitIndex, segment: seg });
      });
      var types = STYLE_PROPS[style];
      var propTypes = (ch.remove.length && ch.add.length) ? [types[0], types[1]] : (ch.remove.length ? [types[0]] : [types[1]]);
      var queues = propTypes.map(function () { return []; });
      digitOps.forEach(function (op) {
        if (queues.length === 1) { queues[0].push(op); return; }
        var pref = op.action === 'remove' ? 0 : 1;
        var other = 1 - pref;
        var target = queues[pref].length <= queues[other].length ? pref : other;
        queues[target].push(op);
      });
      for (var qi = 0; qi < propTypes.length; qi++) {
        if (!queues[qi].length) continue;
        var type = propTypes[qi];
        var siteX = propSiteX(type, ch.digitIndex);
        var prop = {
          id: 'prop-d' + ch.digitIndex + '-' + type,
          type: type,
          digitIndex: ch.digitIndex,
          side: siteX < 240 ? 'left' : 'right',
          siteX: siteX,
          homeX: nearestDockX(siteX),
          opIds: queues[qi].map(function (o) { return o.id; }),
          order: propSeq++
        };
        queues[qi].forEach(function (op) { op.propId = prop.id; op.propType = prop.type; });
        props.push(prop);
      }
      digitOps.forEach(function (op) { ops.push(op); });
    }
    var opsById = {};
    ops.forEach(function (op) { opsById[op.id] = op; });

    // ---- props roll in from the depots and get set up ----
    for (var pi = 0; pi < props.length; pi++) {
      var pr = props[pi];
      var rollNeed = Math.abs(pr.homeX - pr.siteX) / propSpeed + 80 * k;
      var depEnd = arriveEndMs - (pi % 3) * Math.round(D * 0.008);
      var depStart = Math.max(0, Math.min(pi * Math.round(D * 0.008), depEnd - rollNeed));
      pr.deployStartMs = Math.round(depStart);
      pr.deployEndMs = Math.round(depEnd);
      pr.setupStartMs = arriveEndMs;
      pr.setupEndMs = setupEndMs;
      pr.ground = { x: pr.siteX + 12, y: LAYOUT.FLOOR_Y };
      pr._worker = { x: pr.siteX + 12, y: LAYOUT.FLOOR_Y, freeAt: workStartMs, lastWP: null };
    }

    // ---- removals first: actual pieces leave their exact slots ----
    var removalsEndMs = workStartMs;
    for (var p2 = 0; p2 < props.length; p2++) {
      (function (propR) {
        var prevDetach = null, prevWP = null;
        propR.opIds.forEach(function (opId) {
          var op = opsById[opId];
          if (op.action !== 'remove') return;
          var wp = workPosFor(propR, op.segment);
          var detach;
          if (prevDetach === null) {
            detach = workStartMs + pxDist(propR._worker.x, propR._worker.y, wp.x, wp.y) / actorSpeed + 170 * k;
          } else {
            detach = prevDetach + Math.max(340 * k, pxDist(prevWP.x, prevWP.y, wp.x, wp.y) / actorSpeed + 240 * k);
          }
          detach = Math.round(detach);
          var S = segmentSlotPoint(op.digitIndex, op.segment);
          var P = LAYOUT.SCRAP;
          var pts = [S, { x: (S.x + P.x) / 2, y: Math.min(S.y, P.y) - 10 }, P];
          var len = polylineLength(pts);
          var travelMs = Math.ceil(len / pieceSpeed) + Math.round(60 * k);
          op.detachAtMs = detach;
          op.applyAtMs = detach;
          op.scrapAtMs = detach + travelMs;
          op.segmentPathLength = Math.round(len * 10) / 10;
          op.segmentTrack = samplePolyline(pts, detach, op.scrapAtMs);
          prevDetach = detach;
          prevWP = wp;
          propR._worker = { x: wp.x, y: wp.y, freeAt: detach + Math.round(140 * k), lastWP: wp };
          var remEnd = detach + Math.round(180 * k);
          if (remEnd > removalsEndMs) removalsEndMs = remEnd;
        });
      })(props[p2]);
    }
    var hadRemoves = removalsEndMs > workStartMs;
    var hasAnyInstalls = ops.some(function (o) { return o.action === 'install'; });
    var installsStartMs = removalsEndMs + (hadRemoves && hasAnyInstalls ? Math.round(140 * k) : 0);

    // ---- replacements travel from the depot racks to the exact slots ----
    var installsEndMs = removalsEndMs;
    for (var p3 = 0; p3 < props.length; p3++) {
      (function (propI) {
        var w = propI._worker;
        propI.opIds.forEach(function (opId) {
          var op = opsById[opId];
          if (op.action !== 'install') return;
          var wp = workPosFor(propI, op.segment);
          var S = segmentSlotPoint(op.digitIndex, op.segment);
          var R = nearestRack(S.x);
          var pts = [R, { x: (R.x + S.x) / 2, y: Math.min(R.y, S.y) - 10 }, S];
          var len = polylineLength(pts);
          var travelMs = Math.ceil(len / pieceSpeed) + Math.round(60 * k);
          var workerReady = w.freeAt + pxDist(w.x, w.y, wp.x, wp.y) / actorSpeed + 140 * k;
          var attach = Math.round(Math.max(workerReady, installsStartMs + travelMs, installsStartMs + 100 * k));
          var pickup = attach - travelMs;
          if (pickup < installsStartMs) { pickup = installsStartMs; attach = Math.round(pickup + travelMs); }
          op.pickupAtMs = pickup;
          op.attachAtMs = attach;
          op.applyAtMs = attach;
          op.rack = { x: R.x, y: R.y };
          op.segmentPathLength = Math.round(len * 10) / 10;
          op.segmentTrack = samplePolyline(pts, pickup, attach);
          w = { x: wp.x, y: wp.y, freeAt: attach + Math.round(140 * k), lastWP: wp };
          var insEnd = attach + Math.round(180 * k);
          if (insEnd > installsEndMs) installsEndMs = insEnd;
        });
        propI._worker = w;
      })(props[p3]);
    }

    // ---- inspect, then pack up the props and roll them home ----
    var workEndMs = Math.max(removalsEndMs, installsEndMs);
    var inspectStartMs = workEndMs + Math.round(80 * k);
    var inspectEndMs = inspectStartMs + Math.round(D * 0.09);
    var packStartMs = inspectEndMs;
    var foldDur = Math.round(D * 0.05);
    var foldEndMs = packStartMs + foldDur;
    var maxStowEnd = foldEndMs;
    var maxPieceEnd = 0;
    ops.forEach(function (op) {
      var endT = op.action === 'remove' ? op.scrapAtMs : op.attachAtMs;
      if (endT > maxPieceEnd) maxPieceEnd = endT;
    });
    for (var p4 = 0; p4 < props.length; p4++) {
      var propS = props[p4];
      var homeTravel = Math.round(Math.abs(propS.siteX - propS.homeX) / propSpeed + 60 * k);
      propS.foldStartMs = packStartMs;
      propS.foldEndMs = foldEndMs;
      propS.stowStartMs = foldEndMs;
      propS.stowEndMs = foldEndMs + homeTravel;
      if (propS.stowEndMs > maxStowEnd) maxStowEnd = propS.stowEndMs;
    }
    var totalDurationMs = Math.max(maxStowEnd, maxPieceEnd) + Math.round(120 * k);
    for (var p5 = 0; p5 < props.length; p5++) {
      var propT = props[p5];
      propT.track = [
        { t: 0, x: propT.homeX, y: LAYOUT.FLOOR_Y },
        { t: propT.deployStartMs, x: propT.homeX, y: LAYOUT.FLOOR_Y },
        { t: propT.deployEndMs, x: propT.siteX, y: LAYOUT.FLOOR_Y },
        { t: propT.foldStartMs, x: propT.siteX, y: LAYOUT.FLOOR_Y },
        { t: propT.stowStartMs, x: propT.siteX, y: LAYOUT.FLOOR_Y },
        { t: propT.stowEndMs, x: propT.homeX, y: LAYOUT.FLOOR_Y },
        { t: totalDurationMs, x: propT.homeX, y: LAYOUT.FLOOR_Y }
      ];
    }
    var phases = {
      arriveStartMs: 0,
      arriveEndMs: arriveEndMs,
      setupStartMs: arriveEndMs,
      setupEndMs: setupEndMs,
      workStartMs: workStartMs,
      removalsEndMs: removalsEndMs,
      installsStartMs: installsStartMs,
      installsEndMs: installsEndMs,
      inspectStartMs: inspectStartMs,
      inspectEndMs: inspectEndMs,
      packStartMs: packStartMs,
      totalDurationMs: totalDurationMs
    };

    // ---- visible work events (sparks, picks, scrap drops) ----
    var events = [];
    ops.forEach(function (op) {
      var slot = segmentSlotPoint(op.digitIndex, op.segment);
      if (op.action === 'remove') {
        events.push({ t: op.detachAtMs, type: 'cut', opId: op.id, digitIndex: op.digitIndex, segment: op.segment, x: slot.x, y: slot.y });
        events.push({ t: op.scrapAtMs, type: 'scrap', opId: op.id, digitIndex: op.digitIndex, segment: op.segment, x: LAYOUT.SCRAP.x, y: LAYOUT.SCRAP.y });
      } else {
        events.push({ t: op.pickupAtMs, type: 'pickup', opId: op.id, digitIndex: op.digitIndex, segment: op.segment, x: op.rack.x, y: op.rack.y });
        events.push({ t: op.attachAtMs, type: 'weld', opId: op.id, digitIndex: op.digitIndex, segment: op.segment, x: slot.x, y: slot.y });
      }
    });
    events.sort(function (a, b) { return a.t - b.t; });

    var digitCenters = changes.map(function (c) { return LAYOUT.DIGIT_X[c.digitIndex] + LAYOUT.DIGIT_W / 2; });
    var minCX = Math.min.apply(null, digitCenters);
    var maxCX = Math.max.apply(null, digitCenters);
    var centerX = Math.round((minCX + maxCX) / 2);
    var foremanSpotX = clamp(centerX, 110, 370);
    var extraCrew = kind === 'midnight' ? 6 : (kind === 'hour' ? 3 : 0);
    var actors = [];
    function addActor(id, role, propId, track, digitIndex) {
      if (!track.kf.length) return;
      actors.push({ id: id, role: role, propId: propId || null, digitIndex: digitIndex === undefined ? null : digitIndex, track: track.kf });
    }
    function pushPose(type) { return (type === 'lift' || type === 'crane') ? 'push' : 'carry'; }
    // ---- crew per prop: two porters, one engineer, optional lift/crane operator ----
    props.forEach(function (prop) {
      var movePose = pushPose(prop.type);
      var homeSide = prop.siteX >= prop.homeX ? 1 : -1;
      [-1, 1].forEach(function (side, idx) {
        var tr = new Track();
        var off = side * 8;
        var home = { x: prop.homeX + off, y: LAYOUT.FLOOR_Y };
        var site = { x: prop.siteX + off, y: LAYOUT.FLOOR_Y };
        tr.hold(0, prop.deployStartMs, home.x, home.y, 'idle');
        tr.move(prop.deployStartMs, prop.deployEndMs, home.x, home.y, site.x, site.y, movePose);
        tr.hold(prop.deployEndMs, prop.setupStartMs, site.x, site.y, 'work');
        tr.hold(prop.setupStartMs, prop.setupEndMs, site.x, site.y, 'work');
        tr.hold(prop.setupEndMs, prop.foldStartMs, site.x, site.y, 'idle');
        tr.hold(prop.foldStartMs, prop.foldEndMs, site.x, site.y, 'work');
        tr.move(prop.foldEndMs, prop.stowEndMs, site.x, site.y, home.x, home.y, movePose);
        tr.hold(prop.stowEndMs, totalDurationMs, home.x, home.y, 'idle');
        addActor('porter-' + prop.id + '-' + (idx === 0 ? 'a' : 'b'), 'porter', prop.id, tr, prop.digitIndex);
      });

      var queueOps = prop.opIds.map(function (id) { return opsById[id]; });
      var hasRem = queueOps.some(function (o) { return o.action === 'remove'; });
      var hasIns = queueOps.some(function (o) { return o.action === 'install'; });
      var role = (hasRem && hasIns) ? 'technician' : (hasRem ? 'rigger' : 'welder');
      var climbPose = (prop.type === 'lift' || prop.type === 'crane') ? 'ride' : 'climb';
      var workPose = role === 'welder' ? 'weld' : 'work';
      var wt = new Track();
      var wHome = { x: prop.homeX + homeSide * 12, y: LAYOUT.FLOOR_Y };
      var wGround = { x: prop.siteX + 12, y: LAYOUT.FLOOR_Y };
      wt.hold(0, prop.deployStartMs, wHome.x, wHome.y, 'idle');
      wt.move(prop.deployStartMs, prop.deployEndMs, wHome.x, wHome.y, wGround.x, wGround.y, 'walk');
      wt.hold(prop.deployEndMs, prop.setupStartMs, wGround.x, wGround.y, 'work');
      wt.hold(prop.setupStartMs, prop.setupEndMs, wGround.x, wGround.y, 'work');
      var curX = wGround.x, curY = wGround.y, curT = prop.setupEndMs;
      queueOps.forEach(function (op) {
        var wp = workPosFor(prop, op.segment);
        var need = pxDist(curX, curY, wp.x, wp.y) / actorSpeed;
        var arriveBy = op.applyAtMs - 60 * k;
        var moveEnd = Math.max(curT + 1, Math.min(arriveBy, Math.round(curT + need + 10 * k)));
        if (moveEnd - curT < need) moveEnd = Math.round(curT + need + 1);
        if (pxDist(curX, curY, wp.x, wp.y) > 0.5) {
          wt.move(curT, moveEnd, curX, curY, wp.x, wp.y, climbPose, wp.x >= curX ? 1 : -1);
        } else {
          wt.at(curT, wp.x, wp.y, climbPose);
          moveEnd = curT;
        }
        wt.hold(moveEnd, op.applyAtMs, wp.x, wp.y, climbPose);
        var holdMs = Math.round(140 * k);
        wt.hold(op.applyAtMs, op.applyAtMs + holdMs, wp.x, wp.y, workPose);
        curT = op.applyAtMs + holdMs; curX = wp.x; curY = wp.y;
      });
      var descendDist = pxDist(curX, curY, wGround.x, wGround.y);
      var descendNeed = descendDist / actorSpeed;
      var descendEnd = Math.round(curT + descendNeed + 30 * k);
      if (descendDist > 0.5) {
        wt.move(curT, descendEnd, curX, curY, wGround.x, wGround.y, climbPose, wGround.x >= curX ? 1 : -1);
      } else {
        wt.at(curT, wGround.x, wGround.y, climbPose);
        descendEnd = curT;
      }
      if (descendEnd < prop.foldStartMs) wt.hold(descendEnd, prop.foldStartMs, wGround.x, wGround.y, 'inspect');
      if (prop.foldStartMs >= descendEnd) wt.hold(prop.foldStartMs, prop.foldEndMs, wGround.x, wGround.y, 'work');
      var wHomeX = prop.homeX + homeSide * 12;
      wt.move(prop.foldEndMs, prop.stowEndMs, wGround.x, wGround.y, wHomeX, LAYOUT.FLOOR_Y, movePose);
      wt.hold(prop.stowEndMs, totalDurationMs, wHomeX, LAYOUT.FLOOR_Y, 'idle');
      addActor('worker-' + prop.id, role, prop.id, wt, prop.digitIndex);

      if (prop.type === 'lift' || prop.type === 'crane') {
        var ot = new Track();
        var oHome = { x: prop.homeX - homeSide * 12, y: LAYOUT.FLOOR_Y };
        var oSite = { x: prop.siteX - homeSide * 12, y: LAYOUT.FLOOR_Y };
        ot.hold(0, prop.deployStartMs, oHome.x, oHome.y, 'idle');
        ot.move(prop.deployStartMs, prop.deployEndMs, oHome.x, oHome.y, oSite.x, oSite.y, 'push');
        ot.hold(prop.deployEndMs, prop.setupStartMs, oSite.x, oSite.y, 'work');
        ot.hold(prop.setupStartMs, prop.setupEndMs, oSite.x, oSite.y, 'work');
        ot.hold(prop.setupEndMs, inspectStartMs, oSite.x, oSite.y, 'operate');
        ot.hold(inspectStartMs, prop.foldStartMs, oSite.x, oSite.y, 'inspect');
        ot.hold(prop.foldStartMs, prop.foldEndMs, oSite.x, oSite.y, 'work');
        ot.move(prop.foldEndMs, prop.stowEndMs, oSite.x, oSite.y, oHome.x, oHome.y, 'push');
        ot.hold(prop.stowEndMs, totalDurationMs, oHome.x, oHome.y, 'idle');
        addActor('operator-' + prop.id, 'operator', prop.id, ot, prop.digitIndex);
      }
    });
    // ---- foreman with flag ----
    var fDoorX = exitXFor(foremanSpotX);
    var fTravelNeed = Math.abs(foremanSpotX - fDoorX) / actorSpeed;
    var ft = new Track();
    var fArrive = Math.min(arriveEndMs, Math.max(30, Math.round(fTravelNeed + 60 * k)));
    ft.move(0, fArrive, fDoorX, LAYOUT.FLOOR_Y, foremanSpotX, LAYOUT.FLOOR_Y, 'walk');
    ft.hold(fArrive, arriveEndMs, foremanSpotX, LAYOUT.FLOOR_Y, 'signal');
    ft.hold(arriveEndMs, setupEndMs, foremanSpotX, LAYOUT.FLOOR_Y, 'signal');
    ft.hold(setupEndMs, inspectStartMs, foremanSpotX, LAYOUT.FLOOR_Y, 'signal');
    ft.hold(inspectStartMs, inspectEndMs, foremanSpotX, LAYOUT.FLOOR_Y, 'inspect');
    var fReturnNeed = Math.abs(foremanSpotX - fDoorX) / actorSpeed + 20 * k;
    var fReturnStart = Math.max(inspectEndMs, totalDurationMs - Math.round(fReturnNeed));
    if (fReturnStart > inspectEndMs) ft.hold(inspectEndMs, fReturnStart, foremanSpotX, LAYOUT.FLOOR_Y, 'signal');
    ft.move(fReturnStart, totalDurationMs, foremanSpotX, LAYOUT.FLOOR_Y, fDoorX, LAYOUT.FLOOR_Y, 'walk');
    addActor('foreman-0', 'foreman', null, ft, null);

    // ---- inspector arrives for the final scan ----
    var iDoorX = exitXFor(foremanSpotX);
    var iSpotX = foremanSpotX < iDoorX ? foremanSpotX - 10 : foremanSpotX + 10;
    var iTravelNeed = Math.abs(iSpotX - iDoorX) / actorSpeed;
    var it = new Track();
    var iLeave = Math.max(0, Math.round(inspectStartMs - iTravelNeed - 100 * k));
    it.hold(0, iLeave, iDoorX, LAYOUT.FLOOR_Y, 'idle');
    var iArrive = Math.min(inspectStartMs, Math.round(iLeave + iTravelNeed + 40 * k));
    it.move(iLeave, iArrive, iDoorX, LAYOUT.FLOOR_Y, iSpotX, LAYOUT.FLOOR_Y, 'walk');
    it.hold(iArrive, inspectEndMs, iSpotX, LAYOUT.FLOOR_Y, 'inspect');
    var iReturnNeed = Math.abs(iSpotX - iDoorX) / actorSpeed + 20 * k;
    var iReturnStart = Math.max(inspectEndMs, totalDurationMs - Math.round(iReturnNeed));
    if (iReturnStart > inspectEndMs) it.hold(inspectEndMs, iReturnStart, iSpotX, LAYOUT.FLOOR_Y, 'inspect');
    it.move(iReturnStart, totalDurationMs, iSpotX, LAYOUT.FLOOR_Y, iDoorX, LAYOUT.FLOOR_Y, 'walk');
    addActor('inspector-0', 'inspector', null, it, null);

    // ---- one hauler per piece: carries removed pieces to the bin and new pieces from the rack ----
    ops.forEach(function (op) {
      var seg = op.segmentTrack;
      if (!seg || seg.length < 2) return;
      var startPt = seg[0], endPt = seg[seg.length - 1];
      var tr = new Track();
      var hDoorX = nearestExitForHaul(startPt.x);
      var approachNeed = Math.abs(startPt.x - hDoorX) / actorSpeed + 80 * k;
      var hLeave = Math.max(0, Math.round(startPt.t - approachNeed - 80 * k));
      tr.hold(0, hLeave, hDoorX, LAYOUT.FLOOR_Y, 'idle');
      var hArrive = Math.min(startPt.t, Math.round(hLeave + approachNeed));
      tr.move(hLeave, hArrive, hDoorX, LAYOUT.FLOOR_Y, startPt.x, LAYOUT.FLOOR_Y, 'walk');
      if (hArrive < startPt.t) tr.hold(hArrive, startPt.t, startPt.x, LAYOUT.FLOOR_Y, 'idle');
      for (var qk = 0; qk < seg.length; qk++) tr.at(seg[qk].t, seg[qk].x, LAYOUT.FLOOR_Y, 'carry');
      var endX = endPt.x;
      var retDoorX = nearestExitForHaul(endX);
      var retNeed = Math.abs(endX - retDoorX) / actorSpeed + 80 * k;
      var moveStart = Math.round(endPt.t + 50 * k);
      if (moveStart + retNeed <= totalDurationMs) {
        tr.hold(endPt.t, moveStart, endX, LAYOUT.FLOOR_Y, 'idle');
        var moveEnd = Math.round(moveStart + retNeed);
        tr.move(moveStart, moveEnd, endX, LAYOUT.FLOOR_Y, retDoorX, LAYOUT.FLOOR_Y, 'walk');
        if (moveEnd < totalDurationMs) tr.hold(moveEnd, totalDurationMs, retDoorX, LAYOUT.FLOOR_Y, 'idle');
      } else {
        tr.hold(endPt.t, totalDurationMs, endX, LAYOUT.FLOOR_Y, 'idle');
      }
      addActor('hauler-' + op.id, 'hauler', op.propId, tr, op.digitIndex);
      actors[actors.length - 1].opId = op.id;
    });

    // ---- extra crew for bigger shifts ----
    for (var e = 0; e < extraCrew; e++) {
      var hDoor = e % 2 === 0 ? LAYOUT.DOOR_LEFT.x : LAYOUT.DOOR_RIGHT.x;
      var trH = new Track();
      if (e < (kind === 'midnight' ? 2 : 1)) {
        var spot = hDoor === LAYOUT.DOOR_LEFT.x ? 116 : 364;
        var eArrive = Math.min(arriveEndMs, Math.round(Math.abs(spot - hDoor) / actorSpeed + 60 * k));
        trH.move(0, eArrive, hDoor, LAYOUT.FLOOR_Y, spot, LAYOUT.FLOOR_Y, 'walk');
        trH.hold(eArrive, arriveEndMs, spot, LAYOUT.FLOOR_Y, 'signal');
        var backNeed = Math.abs(spot - hDoor) / actorSpeed + 40 * k;
        var backStart = Math.max(inspectEndMs, totalDurationMs - Math.round(backNeed));
        if (backStart > eArrive) trH.hold(Math.max(arriveEndMs, eArrive), backStart, spot, LAYOUT.FLOOR_Y, 'signal');
        trH.move(backStart, totalDurationMs, spot, LAYOUT.FLOOR_Y, hDoor, LAYOUT.FLOOR_Y, 'walk');
        addActor('helper-' + e, 'foreman', null, trH, null);
      } else {
        var baseX = hDoor === LAYOUT.DOOR_LEFT.x ? 70 : 410;
        var dir = hDoor === LAYOUT.DOOR_LEFT.x ? 1 : -1;
        var s1 = baseX + dir * 26;
        var s2 = baseX - dir * 18;
        trH.move(0, arriveEndMs, hDoor, LAYOUT.FLOOR_Y, s1, LAYOUT.FLOOR_Y, 'carry');
        trH.hold(arriveEndMs, setupEndMs, s1, LAYOUT.FLOOR_Y, 'work');
        trH.move(setupEndMs, inspectStartMs, s1, LAYOUT.FLOOR_Y, s2, LAYOUT.FLOOR_Y, 'carry');
        trH.hold(inspectStartMs, inspectEndMs, s2, LAYOUT.FLOOR_Y, 'inspect');
        var helperBackNeed = Math.abs(s2 - hDoor) / actorSpeed + 40 * k;
        var helperBackStart = Math.max(inspectEndMs, totalDurationMs - Math.round(helperBackNeed));
        if (helperBackStart > inspectEndMs) trH.hold(inspectEndMs, helperBackStart, s2, LAYOUT.FLOOR_Y, 'idle');
        trH.move(helperBackStart, totalDurationMs, s2, LAYOUT.FLOOR_Y, hDoor, LAYOUT.FLOOR_Y, 'walk');
        addActor('helper-' + e, 'helper', null, trH, null);
      }
    }

    var dateChanged = prev.dateKey !== next.dateKey;
    return {
      kind: kind,
      style: style,
      animationMode: animationMode,
      speed: speed,
      dateChanged: dateChanged,
      dateFrom: prev.dateKey,
      dateTo: next.dateKey,
      prevDigits: prev.digits.slice(),
      nextDigits: next.digits.slice(),
      prevSegments: prev.digits.map(digitSegments),
      nextSegments: next.digits.map(digitSegments),
      changedDigits: changes.map(function (c) { return c.digitIndex; }),
      props: props,
      ops: ops,
      actors: actors,
      events: events,
      phases: phases,
      totalDurationMs: totalDurationMs,
      requestedDurationMs: D,
      dateSwapAtMs: dateChanged ? Math.round(inspectStartMs + (inspectEndMs - inspectStartMs) * 0.5) : null,
      crewScale: crewScaleFor(kind),
      extraCrew: extraCrew,
      maxSegmentSpeedPxPerMs: pieceSpeed,
      maxActorSpeedPxPerMs: actorSpeed,
      maxPropSpeedPxPerMs: propSpeed,
      chunkedByMinuteStyle: MINUTE_STYLES[((next.minutes % 4) + 4) % 4]
    };
  }

  function applyOpToSegments(segState, op) {
    var segs = segState[op.digitIndex];
    if (!segs) return segState;
    var idx = segs.indexOf(op.segment);
    if (op.action === 'install') {
      if (idx === -1) segs.push(op.segment);
    } else if (idx !== -1) {
      segs.splice(idx, 1);
    }
    return segState;
  }

  /* Physical segment state: a removed piece leaves its slot exactly at detachAtMs
   * and a replacement turns on exactly at attachAtMs. */
  function segmentsAt(transition, elapsedMs) {
    var segs = transition.prevDigits.map(function (d) { return digitSegments(d); });
    var ordered = transition.ops.slice().sort(function (a, b) { return a.applyAtMs - b.applyAtMs; });
    for (var i = 0; i < ordered.length; i++) {
      if (elapsedMs >= ordered[i].applyAtMs) applyOpToSegments(segs, ordered[i]);
    }
    return segs;
  }

  function simulateTransition(transition, elapsedMs) {
    var segs = segmentsAt(transition, elapsedMs);
    return segs.map(function (s, i) {
      var m = segmentsToDigit(s);
      return m === null ? transition.prevDigits[i] : m;
    });
  }

  /* Find the operation in flight for a prop at a moment (used by the renderer). */
  function propOpAt(transition, propId, elapsedMs) {
    var prop = null;
    for (var i = 0; i < transition.props.length; i++) if (transition.props[i].id === propId) prop = transition.props[i];
    if (!prop) return null;
    var best = null;
    for (var j = 0; j < transition.ops.length; j++) {
      var op = transition.ops[j];
      if (op.propId !== propId) continue;
      var from = op.action === 'remove' ? op.detachAtMs - 400 : op.pickupAtMs;
      var to = op.action === 'remove' ? op.detachAtMs + 400 : op.attachAtMs + 200;
      if (elapsedMs >= from && elapsedMs <= to) { best = op; break; }
      if (elapsedMs > to) best = op;
    }
    return { prop: prop, op: best };
  }

  return {
    SEGMENTS: SEGMENTS,
    ALL_SEGMENTS: ALL_SEGMENTS,
    LAYOUT: LAYOUT,
    SEG_RECT: SEG_RECT,
    MINUTE_STYLES: MINUTE_STYLES,
    STYLE_PROPS: STYLE_PROPS,
    PROP_TYPES: PROP_TYPES,
    POSES: POSES,
    ACTOR_ROLES: ACTOR_ROLES,
    segmentRect: segmentRect,
    segmentSlotPoint: segmentSlotPoint,
    propSiteX: propSiteX,
    PALETTES: PALETTES,
    ANIMATION_MODES: ANIMATION_MODES,
    STANDBY_MODES: STANDBY_MODES,
    ACTIVITY_TYPES: ACTIVITY_TYPES,
    ACTIVITY_PRIORITY: ACTIVITY_PRIORITY,
    pad2: pad2,
    sameDay: sameDay,
    formatTime: formatTime,
    digitSegments: digitSegments,
    segmentDiff: segmentDiff,
    classifyTransition: classifyTransition,
    crewScaleFor: crewScaleFor,
    transitionDurationMs: transitionDurationMs,
    planTransition: planTransition,
    applyJob: applyJob,
    applyJobToSegments: applyJobToSegments,
    segmentsToDigit: segmentsToDigit,
    segmentsAt: segmentsAt,
    propOpAt: propOpAt,
    simulateTransition: simulateTransition,
    nextSecondDelay: nextSecondDelay,
    nextMinuteDelay: nextMinuteDelay,
    ClockSync: ClockSync,
    SimClock: SimClock,
    StandbyController: StandbyController,
    defaultSettings: defaultSettings,
    normalizeSettings: normalizeSettings
  };
});
