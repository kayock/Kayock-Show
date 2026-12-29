/* Kayock Show v0.7.0 Show menu screens (local hub only).
 * - Display brightness writes the real Show backlight via /api/show/settings
 *   and displays the saved percentage.
 * - Volume uses the existing /api/volumes routes.
 * - Camera uses the existing single-snapshot /api/voice/what-is-this route.
 * No external URLs, no AI calls from this script, no continuous capture.
 */
(function () {
  'use strict';

  function $(id) { return document.getElementById(id); }
  var body = document.body;
  var panel = $('settings-panel');
  var toggle = $('preview-toggle');
  var screen = 'display';
  var settingsState = null;
  var volumesState = null;
  var brightnessTimer = null;

  function showError(el, message) {
    if (!el) return;
    el.textContent = message || '';
    el.hidden = !message;
  }

  function getJSON(url) {
    return fetch(url, { cache: 'no-store', credentials: 'same-origin' }).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
        if (!res.ok) {
          var msg = data && (data.error || data.message) ? (data.error || data.message) : ('HTTP ' + res.status);
          var err = new Error(msg);
          err.status = res.status;
          err.data = data;
          throw err;
        }
        return data;
      });
    });
  }

  function postJSON(url, payload) {
    return fetch(url, {
      method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    }).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
        if (!res.ok || !data || data.ok === false) {
          var msg = data && (data.error || data.message) ? (data.error || data.message) : ('HTTP ' + res.status);
          var err = new Error(msg);
          err.status = res.status;
          err.data = data;
          throw err;
        }
        return data;
      });
    });
  }

  // ---------------- Menu screens ----------------
  function selectScreen(name) {
    if (!panel) return;
    var buttons = panel.querySelectorAll('.nav-btn');
    var panes = panel.querySelectorAll('.panel-screen');
    var found = false;
    Array.prototype.forEach.call(buttons, function (b) {
      if (b.getAttribute('data-screen') === name) found = true;
    });
    if (!found) name = 'display';
    screen = name;
    Array.prototype.forEach.call(buttons, function (b) {
      var on = b.getAttribute('data-screen') === name;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', String(on));
    });
    Array.prototype.forEach.call(panes, function (p) {
      p.hidden = p.getAttribute('data-panel-screen') !== name;
    });
    if (name === 'volume') refreshVolumes();
    if (name === 'camera') refreshCamera();
    if (name === 'display') refreshShowSettings();
  }

  function wireNav() {
    if (!panel) return;
    Array.prototype.forEach.call(panel.querySelectorAll('.nav-btn'), function (b) {
      b.addEventListener('click', function () { selectScreen(b.getAttribute('data-screen')); });
    });
    selectScreen('display');
    if (toggle) toggle.addEventListener('click', function () {
      // standby-clock.js toggles panel.hidden first; refresh data after it opens.
      window.setTimeout(function () { if (!panel.hidden) refreshAll(); }, 0);
    });
    if (panel) {
      var obs = new MutationObserver(function () {
        if (!panel.hidden) refreshAll();
      });
      obs.observe(panel, { attributes: true, attributeFilter: ['hidden'] });
    }
  }

  // ---------------- Display settings ----------------
  function renderDisplay(data) {
    settingsState = data;
    var display = data && data.display ? data.display : {};
    var b = display.brightness || {};
    var slider = $('display-brightness');
    var out = $('display-brightness-value');
    var err = $('display-brightness-error');
    var adaptive = $('adaptive-brightness');
    var adaptiveErr = $('adaptive-brightness-error');
    if (slider && out) {
      if (typeof b.value === 'number' && b.value >= 1 && b.value <= 100) {
        slider.value = String(Math.round(b.value));
        var pct = Math.round(b.value) + '%';
        out.textContent = pct;
        slider.setAttribute('aria-valuetext', pct);
        slider.disabled = false;
        slider.dataset.lastGood = String(Math.round(b.value));
      } else {
        out.textContent = 'Unavailable';
        slider.disabled = true;
        slider.setAttribute('aria-valuetext', 'Unavailable');
      }
      if (b.available) {
        showError(err, '');
      } else if (b.error) {
        showError(err, 'Display brightness is not available from Home Assistant: ' + b.error);
      } else {
        showError(err, 'Display brightness is not available from Home Assistant.');
      }
    }
    if (adaptive) {
      if (typeof display.adaptive_brightness.on === 'boolean') {
        adaptive.checked = display.adaptive_brightness.on;
        adaptive.disabled = !display.adaptive_brightness.available;
      } else {
        adaptive.checked = false;
        adaptive.disabled = true;
      }
      adaptive.setAttribute('aria-checked', String(adaptive.checked));
      if (!display.adaptive_brightness.available) {
        showError(adaptiveErr, 'Adaptive brightness is not available from Home Assistant.');
      } else {
        showError(adaptiveErr, '');
      }
    }
  }

  function refreshShowSettings() {
    return getJSON('/api/show/settings').then(function (data) {
      renderDisplay(data);
      return data;
    }).catch(function (err) {
      var e = $('display-brightness-error');
      showError(e, 'Could not read display settings: ' + err.message);
      var slider = $('display-brightness');
      if (slider) slider.disabled = true;
      var adaptive = $('adaptive-brightness');
      if (adaptive) adaptive.disabled = true;
      return null;
    });
  }

  function wireDisplay() {
    var slider = $('display-brightness');
    var out = $('display-brightness-value');
    var err = $('display-brightness-error');
    var adaptive = $('adaptive-brightness');
    var adaptiveErr = $('adaptive-brightness-error');
    if (slider) {
      slider.addEventListener('input', function () {
        var pct = Math.round(Number(slider.value)) + '%';
        if (out) out.textContent = pct;
        slider.setAttribute('aria-valuetext', pct);
      });
      slider.addEventListener('change', function () {
        var value = Math.round(Number(slider.value));
        if (!(value >= 1 && value <= 100)) return;
        if (slider.dataset.lastGood === String(value)) return;
        if (out) out.textContent = value + '%';
        slider.setAttribute('aria-valuetext', value + '%');
        slider.disabled = true;
        showError(err, 'Applying ' + value + '% display brightness…');
        window.clearTimeout(brightnessTimer);
        brightnessTimer = window.setTimeout(function () {
          postJSON('/api/show/settings', { brightness: value }).then(function (data) {
            slider.disabled = false;
            renderDisplay(data);
            var b = data.display && data.display.brightness;
            if (b && b.value === value) showError(err, '');
          }).catch(function (e) {
            slider.disabled = false;
            showError(err, 'Display brightness was not changed: ' + e.message);
            // Return the control to the last confirmed value.
            if (slider.dataset.lastGood) {
              var good = Number(slider.dataset.lastGood);
              slider.value = String(good);
              if (out) out.textContent = good + '%';
              slider.setAttribute('aria-valuetext', good + '%');
            }
            refreshShowSettings();
          });
        }, 40);
      });
    }
    if (adaptive) {
      adaptive.addEventListener('change', function () {
        var on = !!adaptive.checked;
        adaptive.disabled = true;
        showError(adaptiveErr, 'Applying adaptive brightness…');
        postJSON('/api/show/settings', { adaptive_brightness: on }).then(function (data) {
          renderDisplay(data);
        }).catch(function (e) {
          adaptive.disabled = false;
          adaptive.checked = !on;
          showError(adaptiveErr, 'Adaptive brightness was not changed: ' + e.message);
        });
      });
    }
  }

  // ---------------- Volume (existing /api/volumes) ----------------
  function renderVolume() {
    var data = volumesState;
    var select = $('volume-target');
    var range = $('volume-value');
    var out = $('volume-value-readout');
    var note = $('volume-note');
    if (!select || !range || !out || !note) return;
    if (!data) {
      range.disabled = true;
      out.textContent = 'Unavailable';
      return;
    }
    var targets = Array.isArray(data.targets) && data.targets.length ? data.targets : ['assistant', 'sounds', 'timer', 'alarm', 'call', 'media'];
    var available = Array.isArray(data.available_targets) ? data.available_targets : [];
    var labels = { media: 'Media', assistant: 'Assistant', sounds: 'Sounds', timer: 'Timer', alarm: 'Alarm', call: 'Call' };
    var current = select.value && targets.indexOf(select.value) !== -1 ? select.value : null;
    if (!current) current = available[0] || null;
    select.innerHTML = '';
    targets.forEach(function (target) {
      var opt = document.createElement('option');
      opt.value = target;
      var isAvail = available.indexOf(target) !== -1;
      opt.textContent = (labels[target] || target) + (isAvail ? '' : ' (unavailable)');
      opt.disabled = !isAvail;
      select.appendChild(opt);
    });
    if (current) select.value = current;
    select.disabled = available.length === 0;
    var level = current && data.levels ? data.levels[current] : null;
    if (level && level.available && typeof level.value === 'number') {
      range.value = String(Math.max(0, Math.min(100, Math.round(level.value))));
      out.textContent = Math.round(level.value) + '%';
      range.setAttribute('aria-valuetext', Math.round(level.value) + '%');
      range.disabled = false;
      range.dataset.target = current;
    } else {
      out.textContent = 'Unavailable';
      range.setAttribute('aria-valuetext', 'Unavailable');
      range.disabled = true;
    }
    var missing = Array.isArray(data.unavailable_targets) ? data.unavailable_targets : [];
    if (!data.enabled) {
      note.textContent = 'Volume writes are disabled in hub config.';
    } else if (available.length === 0) {
      note.textContent = 'No volume controls are available from Home Assistant right now.';
    } else if (missing.length) {
      note.textContent = 'Available: ' + available.join(', ') + '. Unavailable on this Show: ' + missing.join(', ') + '.';
    } else {
      note.textContent = 'Available on this Show: ' + available.join(', ') + '.';
    }
  }

  function refreshVolumes() {
    return getJSON('/api/volumes').then(function (data) {
      volumesState = data;
      showError($('volume-error'), '');
      renderVolume();
      return data;
    }).catch(function (err) {
      showError($('volume-error'), 'Could not read volume controls: ' + err.message);
      var note = $('volume-note');
      if (note) note.textContent = 'Volume controls are unavailable.';
      return null;
    });
  }

  function wireVolume() {
    var select = $('volume-target');
    var range = $('volume-value');
    var out = $('volume-value-readout');
    var err = $('volume-error');
    if (select) {
      select.addEventListener('change', function () {
        renderVolume();
        if (select.value && volumesState) {
          var lv = volumesState.levels && volumesState.levels[select.value];
          if (lv && lv.available && typeof lv.value === 'number') {
            if (range) range.value = String(Math.round(lv.value));
          }
        }
      });
    }
    if (range) {
      range.addEventListener('input', function () {
        var pct = Math.round(Number(range.value)) + '%';
        if (out) out.textContent = pct;
        range.setAttribute('aria-valuetext', pct);
      });
      range.addEventListener('change', function () {
        var target = (select && select.value) || range.dataset.target;
        var value = Math.round(Number(range.value));
        if (!target || !(value >= 0 && value <= 100)) return;
        range.disabled = true;
        showError(err, 'Applying ' + target + ' volume ' + value + '%…');
        postJSON('/api/volumes/set', { target: target, value: value }).then(function () {
          showError(err, '');
          return refreshVolumes();
        }).catch(function (e) {
          range.disabled = false;
          showError(err, 'Volume was not changed: ' + e.message);
          refreshVolumes();
        });
      });
    }
  }

  // ---------------- Camera (existing single-snapshot route) ----------------
  function refreshCamera() {
    var box = $('camera-status');
    var enabled = $('camera-enabled');
    if (!box) return Promise.resolve(null);
    box.textContent = 'Loading camera status…';
    return Promise.all([
      getJSON('/api/vision/status').catch(function () { return null; }),
      getJSON('/api/show/settings').catch(function () { return null; })
    ]).then(function (res) {
      var vision = res[0];
      var show = res[1];
      if (show && show.camera && enabled) {
        enabled.checked = !!show.camera.enabled;
        enabled.dataset.configEnabled = show.camera.config_enabled ? '1' : '0';
      }
      if (!vision) {
        box.textContent = 'Camera status is unavailable from the local hub.';
        return null;
      }
      var lines = [];
      lines.push('Camera look: ' + (vision.enabled ? 'enabled' : 'off'));
      lines.push('Snapshot route: ' + (vision.capture_configured ? 'configured (one snapshot per request)' : 'not configured'));
      if (vision.vision_qualified === false) lines.push('Recognition: not yet qualified on this Show');
      if (vision.last_ok === false && vision.last_error) lines.push('Last attempt: ' + vision.last_error);
      else if (vision.last_error && vision.last_state) lines.push('Last attempt: ' + vision.last_error);
      box.textContent = lines.join('\n');
      return vision;
    }).catch(function (err) {
      box.textContent = 'Could not read camera status: ' + err.message;
      return null;
    });
  }

  function wireCamera() {
    var enabled = $('camera-enabled');
    var status = $('camera-status');
    var button = $('camera-snapshot');
    var result = $('camera-result');
    if (enabled) {
      enabled.addEventListener('change', function () {
        var on = !!enabled.checked;
        enabled.disabled = true;
        postJSON('/api/show/settings', { camera_enabled: on }).then(function () {
          enabled.disabled = false;
          refreshCamera();
        }).catch(function (err) {
          enabled.disabled = false;
          enabled.checked = !on;
          if (status) status.textContent = 'Camera setting was not changed: ' + err.message;
        });
      });
    }
    if (button) {
      button.addEventListener('click', function () {
        if (button.disabled) return;
        button.disabled = true;
        var oldLabel = button.textContent;
        button.textContent = 'Taking one snapshot…';
        if (result) {
          result.hidden = false;
          result.textContent = 'Taking one snapshot and asking the local vision helper…';
        }
        fetch('/api/voice/what-is-this', { cache: 'no-store', credentials: 'same-origin' })
          .then(function (res) {
            return res.text().then(function (text) {
              var reply = (text || '').trim();
              if (!res.ok) {
                throw new Error(reply || ('camera look failed with HTTP ' + res.status));
              }
              return reply || 'No reply from the camera look route.';
            });
          })
          .then(function (reply) {
            if (result) result.textContent = reply;
            return refreshCamera();
          })
          .catch(function (err) {
            if (result) result.textContent = 'Camera look could not complete: ' + err.message;
            return refreshCamera();
          })
          .then(function () {
            button.disabled = false;
            button.textContent = oldLabel;
          });
      });
    }
  }

  function refreshAll() {
    refreshShowSettings();
    if (screen === 'volume') refreshVolumes();
    if (screen === 'camera') refreshCamera();
  }

  // Wire everything once the DOM exists (this script is loaded at body end).
  wireNav();
  wireDisplay();
  wireVolume();
  wireCamera();
  refreshShowSettings();
  if (body && body.classList.contains('kiosk') === false) {
    // In preview mode the panel may start open via ?settings=1.
  }

  window.__showSettings = {
    refresh: refreshAll,
    refreshShowSettings: refreshShowSettings,
    refreshVolumes: refreshVolumes,
    refreshCamera: refreshCamera,
    selectScreen: selectScreen,
    getSpeedState: function () { return settingsState; },
    getVolumesState: function () { return volumesState; }
  };
})();
