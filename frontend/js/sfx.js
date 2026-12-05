/* sfx.js — tiny WebAudio-synthesised sound effects (no assets).
   All sounds are generated with oscillators so the app stays fully
   offline and ships zero binary audio files.

   Sound bugfix: WebView2 (pywebview) applies the browser autoplay
   policy, so a newly created AudioContext starts in the "suspended"
   state and NO sound is ever heard. Fix: resume() the context on every
   play call AND on the first user gesture (pointerdown/keydown), and
   keep a master volume driven by the settings (sfx_volume 0..100). */
"use strict";

const SFX = (function () {
  let ctx = null;
  let enabled = true;
  let volume = 0.7; // 0..1, mirrors settings.sfx_volume / 100

  function ensureCtx() {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    if (!ctx) {
      try {
        ctx = new AC();
      } catch (err) {
        ctx = null;
      }
    }
    if (ctx && ctx.state === "suspended") {
      // autoplay policy: needs a resume() call (ideally after a gesture)
      try { ctx.resume(); } catch (err) { /* ignore */ }
    }
    return ctx;
  }

  function isReady() {
    return ctx && ctx.state === "running";
  }

  /* Unlock the audio context on the first user gesture — WebView2 only
     allows audio to start from inside a user-interaction handler. */
  function unlock() {
    ensureCtx();
    if (ctx && ctx.state === "suspended") {
      try { ctx.resume(); } catch (err) { /* ignore */ }
    }
  }
  document.addEventListener("pointerdown", unlock, true);
  document.addEventListener("keydown", unlock, true);

  /* One enveloped oscillator note. Master volume is multiplied in. */
  function note(freq, dur, type, gain, delay) {
    const ac = ensureCtx();
    if (!ac) return;
    const g = (gain || 0.1) * volume;
    if (g <= 0.0001) return; // volume 0: stay silent
    const start = ac.currentTime + (delay || 0);
    const osc = ac.createOscillator();
    const amp = ac.createGain();
    osc.type = type || "square";
    osc.frequency.setValueAtTime(freq, start);
    amp.gain.setValueAtTime(0.0001, start);
    amp.gain.exponentialRampToValueAtTime(g, start + 0.01);
    amp.gain.exponentialRampToValueAtTime(0.0001, start + dur);
    osc.connect(amp).connect(ac.destination);
    osc.start(start);
    osc.stop(start + dur + 0.05);
  }

  function play(name) {
    if (!enabled || !isReady()) {
      // still try to warm the context up; a later call may succeed
      if (enabled) unlock();
      return;
    }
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
      case "open": // small pop for opening menus/dialogs
        note(440, 0.06, "sine", 0.05);
        note(660, 0.06, "sine", 0.05, 0.05);
        break;
      case "close": // reverse of open
        note(660, 0.06, "sine", 0.05);
        note(440, 0.06, "sine", 0.05, 0.05);
        break;
      case "item": // stage 7: item used — soft rising sparkle
        note(620, 0.06, "sine", 0.055);
        note(830, 0.07, "sine", 0.055, 0.06);
        note(1040, 0.09, "sine", 0.05, 0.13);
        break;
      // --- stage 11: richer feedback palette ---
      case "revive": // player back with lives: warm rising chord
        note(392, 0.14, "triangle", 0.09);
        note(523, 0.14, "triangle", 0.09, 0.1);
        note(659, 0.22, "triangle", 0.1, 0.2);
        break;
      case "heal": // cigarettes / pills heal: soft bell
        note(784, 0.1, "sine", 0.06);
        note(988, 0.14, "sine", 0.06, 0.09);
        break;
      case "shop": // between-hand shop opens: two-note pop
        note(523, 0.08, "triangle", 0.06);
        note(784, 0.1, "triangle", 0.06, 0.08);
        break;
      case "pick": // item chosen in shop: crisp click-up
        note(880, 0.04, "square", 0.05);
        note(1174, 0.06, "square", 0.045, 0.04);
        break;
      case "achievement": // achievement unlocked: little fanfare
        note(659, 0.1, "square", 0.07);
        note(784, 0.1, "square", 0.07, 0.1);
        note(988, 0.18, "square", 0.075, 0.2);
        break;
      case "reconnect": // reconnected: reassuring two-tone
        note(440, 0.1, "sine", 0.06);
        note(587, 0.14, "sine", 0.06, 0.1);
        break;
      case "spectator": // spectator joined: airy high tick
        note(1318, 0.05, "sine", 0.04);
        note(1568, 0.07, "sine", 0.04, 0.05);
        break;
      case "warning": // turn timer running low: short low beep
        note(330, 0.1, "square", 0.05);
        break;
      case "page": // page navigation (optional): tiny blip
        note(520, 0.03, "sine", 0.03);
        break;
      default:
        break;
    }
  }

  function setEnabled(value) {
    enabled = !!value;
    if (enabled) unlock(); // user just turned sound ON: wake the context up
  }

  function setVolume(percent) {
    const n = parseInt(percent, 10);
    volume = isNaN(n) ? 0.7 : Math.max(0, Math.min(100, n)) / 100;
  }

  function getVolume() {
    return Math.round(volume * 100);
  }

  async function init() {
    // respect the stored settings when the bridge is available
    if (typeof window.pywebview !== "undefined" && window.pywebview.api) {
      try {
        const res = await window.pywebview.api.get_settings();
        if (res && res.ok) {
          enabled = !!res.settings.sfx_enabled;
          setVolume(res.settings.sfx_volume);
        }
      } catch (err) {
        /* keep the defaults */
      }
    }
  }

  return { play, setEnabled, setVolume, getVolume, init, unlock };
})();

window.SFX = SFX;
