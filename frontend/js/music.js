/* music.js — stage 11: tiny synthesised background music (no assets).
 *
 * Every note is generated with WebAudio oscillators so the game stays
 * fully offline and ships zero binary audio files.  A single AudioContext
 * is created lazily; the browser autoplay policy keeps it "suspended"
 * until the first pointerdown/keydown, so play() stores the requested
 * scene and starts it after unlock().
 *
 * API: setEnabled, setVolume, play(scene), stop, currentScene, unlock, init
 * Scenes: menu | lobby | game | shop | victory
 */
"use strict";

const Music = (function () {
  let ctx = null;
  let enabled = true;
  let volume = 0.35;           // 0..1, mirrors settings.music_volume / 100
  let wantedScene = null;      // scene requested but not started yet
  let activeScene = null;      // scene currently playing
  let loopTimer = null;
  let masterGain = null;
  let stepIndex = 0;
  let hidden = false;

  /* Per-scene musical recipes: a short arpeggio loop.  Frequencies are in
   * Hz; each entry is [note, duration_seconds].  The loops are deliberately
   * minimal so CPU stays low. */
  const SCENES = {
    menu: {
      type: "triangle", gain: 0.08, step: 0.42,
      notes: [261.63, 329.63, 392.00, 329.63, 293.66, 349.23, 440.00, 349.23],
    },
    lobby: {
      type: "sine", gain: 0.06, step: 0.5,
      notes: [220.00, 277.18, 329.63, 277.18, 246.94, 293.66, 369.99, 293.66],
    },
    game: {
      type: "square", gain: 0.045, step: 0.28,
      notes: [196.00, 233.08, 196.00, 261.63, 220.00, 246.94, 220.00, 293.66],
    },
    shop: {
      type: "triangle", gain: 0.06, step: 0.36,
      notes: [349.23, 440.00, 523.25, 440.00, 392.00, 493.88, 587.33, 493.88],
    },
    victory: {
      type: "square", gain: 0.07, step: 0.3,
      notes: [523.25, 659.25, 783.99, 1046.50, 783.99, 659.25, 523.25, 392.00],
    },
  };

  function ensureCtx() {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    if (!ctx) {
      try {
        ctx = new AC();
        masterGain = ctx.createGain();
        masterGain.gain.value = volume;
        masterGain.connect(ctx.destination);
      } catch (err) {
        ctx = null;
        masterGain = null;
      }
    }
    if (ctx && ctx.state === "suspended") {
      try { ctx.resume(); } catch (err) { /* ignore */ }
    }
    return ctx;
  }

  function isReady() {
    return ctx && ctx.state === "running" && masterGain;
  }

  function unlock() {
    ensureCtx();
    if (ctx && ctx.state === "suspended") {
      try { ctx.resume(); } catch (err) { /* ignore */ }
    }
    // a scene may have been requested before the gesture
    if (wantedScene && enabled && !hidden) {
      startScene(wantedScene);
    }
  }
  document.addEventListener("pointerdown", unlock, true);
  document.addEventListener("keydown", unlock, true);

  /* Play one enveloped note through the master gain. */
  function note(freq, dur, type, gain, when) {
    if (!isReady()) return;
    const start = when || ctx.currentTime;
    const osc = ctx.createOscillator();
    const amp = ctx.createGain();
    osc.type = type || "sine";
    osc.frequency.setValueAtTime(freq, start);
    const g = Math.max(0.0001, gain);
    amp.gain.setValueAtTime(0.0001, start);
    amp.gain.exponentialRampToValueAtTime(g, start + 0.02);
    amp.gain.exponentialRampToValueAtTime(0.0001, start + dur);
    osc.connect(amp);
    amp.connect(masterGain);
    osc.start(start);
    osc.stop(start + dur + 0.05);
  }

  function scheduleLoop() {
    const recipe = SCENES[activeScene];
    if (!recipe || !isReady()) return;
    const freq = recipe.notes[stepIndex % recipe.notes.length];
    note(freq, recipe.step * 0.9, recipe.type, recipe.gain);
    stepIndex++;
    loopTimer = setTimeout(scheduleLoop, recipe.step * 1000);
  }

  function startScene(scene) {
    if (!SCENES[scene]) return;
    activeScene = scene;
    wantedScene = null;
    stepIndex = 0;
    if (loopTimer) { clearTimeout(loopTimer); loopTimer = null; }
    if (enabled && !hidden) scheduleLoop();
  }

  function stopInternal() {
    if (loopTimer) { clearTimeout(loopTimer); loopTimer = null; }
    activeScene = null;
    wantedScene = null;
  }

  function play(scene) {
    if (!SCENES[scene]) return;
    if (!enabled || hidden) { wantedScene = scene; return; }
    ensureCtx();
    if (!isReady()) { wantedScene = scene; return; }
    if (activeScene === scene) return; // already playing this scene
    if (loopTimer) { clearTimeout(loopTimer); loopTimer = null; }
    startScene(scene);
  }

  function stop() {
    stopInternal();
  }

  function currentScene() {
    return activeScene;
  }

  function setEnabled(value) {
    enabled = !!value;
    if (!enabled) {
      wantedScene = activeScene;
      if (loopTimer) { clearTimeout(loopTimer); loopTimer = null; }
      activeScene = null;
    } else {
      unlock();
    }
  }

  function setVolume(percent) {
    const n = parseInt(percent, 10);
    volume = isNaN(n) ? 0.35 : Math.max(0, Math.min(100, n)) / 100;
    if (masterGain && ctx) {
      try { masterGain.gain.setTargetAtTime(volume, ctx.currentTime, 0.05); }
      catch (err) { masterGain.gain.value = volume; }
    }
  }

  function onVisibility() {
    hidden = document.hidden;
    if (hidden) {
      if (loopTimer) { clearTimeout(loopTimer); loopTimer = null; }
      wantedScene = activeScene;
      activeScene = null;
    } else if (enabled && wantedScene) {
      const scene = wantedScene;
      if (isReady()) startScene(scene);
    }
  }
  document.addEventListener("visibilitychange", onVisibility);

  async function init() {
    if (typeof window.pywebview !== "undefined" && window.pywebview.api) {
      try {
        const res = await window.pywebview.api.get_settings();
        if (res && res.ok && res.settings) {
          enabled = !!res.settings.music_enabled;
          setVolume(res.settings.music_volume);
        }
      } catch (err) { /* keep defaults */ }
    }
  }

  return { setEnabled, setVolume, play, stop, currentScene, unlock, init };
})();

window.Music = Music;
