/* app.js — application bootstrap: menu wiring, settings page, bridge calls */
"use strict";

(function () {
  const BRIDGE = window.pywebview ? window.pywebview.api : null;

  function bridgeReady() {
    return typeof window.pywebview !== "undefined" && window.pywebview.api;
  }

  /* ------------------------------------------------------------------
   * Settings page
   * ------------------------------------------------------------------ */
  function fillSettingsForm(settings) {
    const form = document.getElementById("settings-form");
    if (!form || !settings) return;
    form.elements.initial_hearts.value = settings.initial_hearts;
    form.elements.magazine_min.value = settings.magazine_min;
    form.elements.magazine_max.value = settings.magazine_max;
    form.elements.turn_time.value = settings.turn_time;
    form.elements.reconnect_time.value = settings.reconnect_time;
    form.elements.restart_countdown.value = settings.restart_countdown;
    form.elements.sfx_enabled.checked = !!settings.sfx_enabled;
  }

  function collectSettingsForm() {
    const form = document.getElementById("settings-form");
    return {
      initial_hearts: parseInt(form.elements.initial_hearts.value, 10),
      magazine_min: parseInt(form.elements.magazine_min.value, 10),
      magazine_max: parseInt(form.elements.magazine_max.value, 10),
      turn_time: parseInt(form.elements.turn_time.value, 10),
      reconnect_time: parseInt(form.elements.reconnect_time.value, 10),
      restart_countdown: parseInt(form.elements.restart_countdown.value, 10),
      sfx_enabled: form.elements.sfx_enabled.checked,
    };
  }

  function showSettingsErrors(errors) {
    const box = document.getElementById("settings-errors");
    if (!box) return;
    if (errors && errors.length) {
      box.textContent = errors.join(" | ");
      box.classList.remove("hidden");
    } else {
      box.classList.add("hidden");
    }
  }

  async function initSettings() {
    if (!bridgeReady()) return;
    try {
      const res = await window.pywebview.api.get_settings();
      if (res && res.ok) fillSettingsForm(res.settings);
    } catch (err) {
      UI.toast("خواندن تنظیمات ناموفق بود", "error");
    }
  }

  function bindSettingsForm() {
    const form = document.getElementById("settings-form");
    if (!form) return;
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (!bridgeReady()) {
        UI.toast("اتصال به موتور بازی برقرار نیست", "error");
        return;
      }
      const payload = collectSettingsForm();
      try {
        const res = await window.pywebview.api.save_settings(payload);
        fillSettingsForm(res.settings);
        showSettingsErrors(res.errors);
        if (res.ok) UI.toast("تنظیمات ذخیره شد");
        else UI.toast("ذخیره تنظیمات ناموفق بود", "error");
      } catch (err) {
        UI.toast("ذخیره تنظیمات ناموفق بود", "error");
      }
    });
  }

  /* ------------------------------------------------------------------
   * About page
   * ------------------------------------------------------------------ */
  async function initAbout() {
    if (!bridgeReady()) return;
    try {
      const info = await window.pywebview.api.get_app_info();
      document.getElementById("about-name").textContent = info.name;
      document.getElementById("about-version").textContent = info.version;
      document.getElementById("about-platform").textContent = info.platform;
      const versionLabel = document.getElementById("app-version");
      if (versionLabel) versionLabel.textContent = "نسخه " + info.version;
    } catch (err) {
      /* leave placeholders as-is */
    }
  }

  /* ------------------------------------------------------------------
   * Menu & navigation
   * ------------------------------------------------------------------ */
  function bindNavigation() {
    document.body.addEventListener("click", (ev) => {
      const navBtn = ev.target.closest("[data-nav]");
      if (navBtn) {
        UI.showPage(navBtn.dataset.nav);
        return;
      }
      if (ev.target.closest("#btn-quit")) {
        handleQuit();
      }
    });
  }

  async function handleQuit() {
    if (bridgeReady()) {
      try {
        await window.pywebview.api.quit_app();
        return;
      } catch (err) {
        /* fall through to browser fallback */
      }
    }
    window.close();
  }

  /* ------------------------------------------------------------------
   * Bootstrap
   * ------------------------------------------------------------------ */
  function init() {
    bindNavigation();
    bindSettingsForm();
    initSettings();
    initAbout();
    UI.setConnStatus("offline", "آفلاین");
    UI.showPage("main-menu");
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
