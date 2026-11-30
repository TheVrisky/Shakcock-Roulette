/* sfx.js — stage 5: tiny WebAudio-synthesised sound effects (no assets).
   All sounds are generated with oscillators so the app stays fully
   offline and ships zero binary audio files. */
"use strict";

const SFX = (function () {
  let ctx = null;
  let enabled = true;

  function ensureCtx() {
    if (ctx) return ctx;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    try {
      ctx = new AC();
    } catch (err) {
      ctx = null;
    }
    return ctx;
  }

  /* One enveloped oscillator note. */
  function note(freq, dur, type, gain, delay) {
    const ac = ensureCtx();
    if (!ac) return;
    const start = ac.currentTime + (delay || 0);
    const osc = ac.createOscillator();
    const amp = ac.createGain();
    osc.type = type || "square";
    osc.frequency.setValueAtTime(freq, start);
    amp.gain.setValueAtTime(0.0001, start);
    amp.gain.exponentialRampToValueAtTime(gain || 0.1, start + 0.01);
    amp.gain.exponentialRampToValueAtTime(0.0001, start + dur);
    osc.connect(amp).connect(ac.destination);
    osc.start(start);
    osc.stop(start + dur + 0.05);
  }

  function play(name) {
    if (!enabled) return;
    switch (name) {
      case "shot": // live shell: low bang
        note(160, 0.22, "sawtooth", 0.16);
        note(80, 0.3, "square", 0.12, 0.02);
        break;
      case "blank": // dry click
        note(560, 0.05, "square", 0.07);
        break;
      case "death": // falling two-tone
        note(320, 0.16, "square", 0.12);
        note(170, 0.28, "sawtooth", 0.12, 0.14);
        break;
      case "win": // rising arpeggio
        note(523, 0.12, "square", 0.09);
        note(659, 0.12, "square", 0.09, 0.12);
        note(784, 0.12, "square", 0.09, 0.24);
        note(1047, 0.2, "square", 0.1, 0.36);
        break;
      case "turn": // subtle tick for a new turn
        note(700, 0.05, "sine", 0.05);
        break;
      case "click":
        note(880, 0.03, "sine", 0.04);
        break;
      default:
        break;
    }
  }

  function setEnabled(value) {
    enabled = !!value;
  }

  async function init() {
    // respect the stored settings when the bridge is available
    if (typeof window.pywebview !== "undefined" && window.pywebview.api) {
      try {
        const res = await window.pywebview.api.get_settings();
        if (res && res.ok) enabled = !!res.settings.sfx_enabled;
      } catch (err) {
        /* keep the default */
      }
    }
  }

  return { play, setEnabled, init };
})();
