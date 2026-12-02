/* app.js — application bootstrap: menu wiring, settings page, bridge calls */
"use strict";

(function () {
  const BRIDGE = window.pywebview ? window.pywebview.api : null;

  function bridgeReady() {
    return typeof window.pywebview !== "undefined" && window.pywebview.api;
  }

  /* ------------------------------------------------------------------
   * Graphics settings applied live via body classes
   * ------------------------------------------------------------------ */
  function applyGraphics(settings) {
    if (!settings) return;
    document.body.classList.toggle(
      "no-scanlines", settings.scanlines_enabled === false);
    document.body.classList.toggle(
      "no-animations", settings.animations_enabled === false);
  }

  function applySoundSettings(settings) {
    if (!settings || !window.SFX) return;
    SFX.setEnabled(settings.sfx_enabled);
    SFX.setVolume(settings.sfx_volume);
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
    form.elements.sfx_volume.value = settings.sfx_volume;
    form.elements.scanlines_enabled.checked = !!settings.scanlines_enabled;
    form.elements.animations_enabled.checked = !!settings.animations_enabled;
    updateVolumeHint(parseInt(settings.sfx_volume, 10));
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
      sfx_volume: parseInt(form.elements.sfx_volume.value, 10),
      scanlines_enabled: form.elements.scanlines_enabled.checked,
      animations_enabled: form.elements.animations_enabled.checked,
    };
  }

  function updateVolumeHint(value) {
    const hint = document.getElementById("sfx-volume-hint");
    if (!hint) return;
    const digits = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];
    const fa = String(value).replace(/\d/g, (d) => digits[+d]);
    hint.textContent = fa + "٪";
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
      if (res && res.ok) {
        fillSettingsForm(res.settings);
        applyGraphics(res.settings);
        applySoundSettings(res.settings);
      }
    } catch (err) {
      UI.toast("خواندن تنظیمات ناموفق بود", "error");
    }
  }

  function bindSettingsForm() {
    const form = document.getElementById("settings-form");
    if (!form) return;
    // live volume preview while dragging the slider
    form.elements.sfx_volume.addEventListener("input", (ev) => {
      const value = parseInt(ev.target.value, 10);
      updateVolumeHint(value);
      if (window.SFX) SFX.setVolume(value);
      if (form.elements.sfx_enabled.checked && window.SFX) SFX.play("click");
    });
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
        applySoundSettings(payload);
        applyGraphics(payload);
        if (res.ok) UI.toast("تنظیمات ذخیره شد");
        else UI.toast("ذخیره تنظیمات ناموفق بود", "error");
      } catch (err) {
        UI.toast("ذخیره تنظیمات ناموفق بود", "error");
      }
    });
  }

  /* ------------------------------------------------------------------
   * Match history page (stage 5)
   * ------------------------------------------------------------------ */
  function renderHistory(records) {
    const list = document.getElementById("history-list");
    if (!list) return;
    list.innerHTML = "";
    if (!records || !records.length) {
      const li = document.createElement("li");
      li.className = "player-item player-none";
      li.textContent = "هنوز مسابقه‌ای ثبت نشده است.";
      list.appendChild(li);
      return;
    }
    for (const rec of records) {
      const li = document.createElement("li");
      li.className = "player-item history-item";
      const modeLabel = rec.mode === "test" ? "یک نفره"
        : rec.mode === "network" ? "شبکه" : "محلی";
      const title = document.createElement("span");
      title.textContent = "🏆 " + (rec.winner || "—") +
        " — " + rec.player_count + " بازیکن (" + modeLabel + ")";
      const time = document.createElement("span");
      time.className = "history-time";
      time.textContent = (rec.ts || "").replace("T", " ");
      li.appendChild(title);
      li.appendChild(time);
      list.appendChild(li);
    }
  }

  async function loadHistory() {
    if (!bridgeReady()) return;
    try {
      const res = await window.pywebview.api.get_match_history();
      if (res && res.ok) renderHistory(res.records);
    } catch (err) {
      /* leave the current list as-is */
    }
  }

  function bindHistoryPage() {
    if (!document.getElementById("page-history")) return;
    document.getElementById("btn-history-clear").addEventListener("click", async () => {
      if (!bridgeReady()) return;
      try {
        const res = await window.pywebview.api.clear_match_history();
        if (res && res.ok) {
          renderHistory([]);
          UI.toast("تاریخچه پاک شد");
        }
      } catch (err) {
        UI.toast("پاک کردن تاریخچه ناموفق بود", "error");
      }
    });
    // refresh every time the page is opened
    document.querySelector('[data-nav="history"]')
      .addEventListener("click", loadHistory);
  }

  /* ------------------------------------------------------------------
   * Blacklist page (stage 5)
   * ------------------------------------------------------------------ */
  function renderBlacklist(entries) {
    const list = document.getElementById("blacklist-list");
    if (!list) return;
    list.innerHTML = "";
    if (!entries || !entries.length) {
      const li = document.createElement("li");
      li.className = "player-item player-none";
      li.textContent = "بلک‌لیست خالی است.";
      list.appendChild(li);
      return;
    }
    for (const name of entries) {
      const li = document.createElement("li");
      li.className = "player-item blacklist-item";
      const label = document.createElement("span");
      label.textContent = name;
      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "btn btn-danger btn-small";
      removeBtn.textContent = "حذف";
      removeBtn.addEventListener("click", async () => {
        if (!bridgeReady()) return;
        try {
          const res = await window.pywebview.api.blacklist_remove(name);
          if (res && res.ok) renderBlacklist(res.blacklist);
        } catch (err) {
          UI.toast("حذف ناموفق بود", "error");
        }
      });
      li.appendChild(label);
      li.appendChild(removeBtn);
      list.appendChild(li);
    }
  }

  async function loadBlacklist() {
    if (!bridgeReady()) return;
    try {
      const res = await window.pywebview.api.get_blacklist();
      if (res && res.ok) renderBlacklist(res.blacklist);
    } catch (err) {
      /* leave the current list as-is */
    }
  }

  function bindBlacklistPage() {
    const form = document.getElementById("blacklist-form");
    if (!form) return;
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const input = document.getElementById("blacklist-name");
      const errorBox = document.getElementById("blacklist-errors");
      const name = (input.value || "").trim();
      if (!bridgeReady()) return;
      try {
        const res = await window.pywebview.api.blacklist_add(name);
        renderBlacklist(res.blacklist);
        if (errorBox) {
          if (res.ok) {
            errorBox.classList.add("hidden");
            input.value = "";
            UI.toast("به بلک‌لیست اضافه شد");
          } else {
            errorBox.textContent = res.error || "افزودن ناموفق بود";
            errorBox.classList.remove("hidden");
          }
        }
      } catch (err) {
        UI.toast("افزودن ناموفق بود", "error");
      }
    });
    // refresh every time the page is opened
    document.querySelector('[data-nav="blacklist"]')
      .addEventListener("click", loadBlacklist);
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
        if (window.SFX) SFX.play("click");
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
    bindHistoryPage();
    bindBlacklistPage();
    initSettings();
    initAbout();
    if (window.SFX) SFX.init();
    UI.setConnStatus("offline", "آفلاین");
    UI.showPage("main-menu");
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
