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
    form.elements.rounds_per_game.value = settings.rounds_per_game;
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
      rounds_per_game: parseInt(form.elements.rounds_per_game.value, 10),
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
   * Player-ID dropdowns (stage 7): join/create-server/test-room pick an
   * existing ID; renames happen only in the settings ID manager.
   * ------------------------------------------------------------------ */
  function fillIdSelect(select, names) {
    if (!select) return;
    select.innerHTML = "";
    for (const name of names || []) {
      const option = document.createElement("option");
      option.value = name;
      option.textContent = name;
      select.appendChild(option);
    }
  }

  async function refreshIdSelects() {
    if (!bridgeReady()) return;
    try {
      const res = await window.pywebview.api.list_player_ids();
      if (!res || !res.ok) return;
      for (const id of ["test-name", "host-name", "join-name"]) {
        fillIdSelect(document.getElementById(id), res.names);
      }
    } catch (err) { /* keep current options */ }
  }

  /* ------------------------------------------------------------------
   * Player-ID manager (settings page, stage 7)
   * ------------------------------------------------------------------ */
  function showIdErrors(errors) {
    const box = document.getElementById("id-errors");
    if (!box) return;
    if (errors) {
      box.textContent = errors;
      box.classList.remove("hidden");
    } else {
      box.classList.add("hidden");
    }
  }

  function renderIdList(players) {
    const list = document.getElementById("id-list");
    if (!list) return;
    list.innerHTML = "";
    const names = Object.keys(players || {}).sort();
    if (!names.length) {
      const li = document.createElement("li");
      li.className = "player-item player-none";
      li.textContent = "هنوز آیدی‌ای ثبت نشده است.";
      list.appendChild(li);
      return;
    }
    for (const name of names) {
      const li = document.createElement("li");
      li.className = "player-item id-item";
      const label = document.createElement("span");
      const stats = players[name];
      label.textContent = name + " (" + stats.wins + " برد / " +
        stats.losses + " باخت)";
      const actions = document.createElement("span");
      actions.className = "id-actions";

      const renameBtn = document.createElement("button");
      renameBtn.type = "button";
      renameBtn.className = "btn btn-small";
      renameBtn.textContent = "تغییر نام";
      renameBtn.addEventListener("click", async () => {
        const newName = prompt("نام جدید برای «" + name + "»:", name);
        if (!newName || newName.trim() === name) return;
        const res = await callBridge("player_id_rename", name, newName.trim());
        handleIdResult(res);
      });

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "btn btn-danger btn-small";
      removeBtn.textContent = "حذف";
      removeBtn.addEventListener("click", async () => {
        if (!confirm("آیدی «" + name + "» و آمارش حذف شود؟")) return;
        const res = await callBridge("player_id_remove", name);
        handleIdResult(res);
      });

      actions.appendChild(renameBtn);
      actions.appendChild(removeBtn);
      li.appendChild(label);
      li.appendChild(actions);
      list.appendChild(li);
    }
  }

  async function callBridge(method, ...args) {
    if (!bridgeReady()) return null;
    try {
      return await window.pywebview.api[method](...args);
    } catch (err) {
      return { ok: false, error: String(err) };
    }
  }

  function handleIdResult(res) {
    if (!res) return;
    if (res.ok) {
      showIdErrors(null);
      renderIdList(res.scores.players);
      refreshIdSelects();
      UI.toast("انجام شد");
    } else {
      showIdErrors(res.error || "عملیات ناموفق بود");
    }
  }

  async function loadIdManager() {
    const res = await callBridge("get_scoreboard");
    if (res && res.ok) renderIdList(res.scores.players);
  }

  function bindIdManager() {
    const form = document.getElementById("id-add-form");
    if (!form) return;
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const input = document.getElementById("id-new-name");
      const name = (input.value || "").trim();
      if (!name) { showIdErrors("نام آیدی خالی است"); return; }
      const res = await callBridge("player_id_add", name);
      if (res && res.ok) input.value = "";
      handleIdResult(res);
    });
    document.querySelector('[data-nav="settings"]')
      .addEventListener("click", loadIdManager);
  }

  /* ------------------------------------------------------------------
   * Scoreboard page (stage 7)
   * ------------------------------------------------------------------ */
  function renderScoreboard(players) {
    const body = document.getElementById("scoreboard-body");
    if (!body) return;
    body.innerHTML = "";
    const rows = Object.entries(players || {})
      .map(([name, s]) => ({ name, wins: s.wins || 0, losses: s.losses || 0 }))
      .sort((a, b) => b.wins - a.wins || a.losses - b.losses ||
                       a.name.localeCompare(b.name, "fa"));
    if (!rows.length) {
      const tr = document.createElement("tr");
      tr.innerHTML = '<td colspan="4" class="player-none">هنوز امتیازی ثبت نشده است.</td>';
      body.appendChild(tr);
      return;
    }
    rows.forEach((row, i) => {
      const tr = document.createElement("tr");
      if (i === 0 && row.wins > 0) tr.classList.add("king-row");
      const cells = [
        String(i + 1),
        (i === 0 && row.wins > 0 ? "👑 " : "") + row.name,
        String(row.wins),
        String(row.losses),
      ];
      for (const text of cells) {
        const td = document.createElement("td");
        td.textContent = text;
        tr.appendChild(td);
      }
      body.appendChild(tr);
    });
  }

  async function loadScoreboard() {
    const res = await callBridge("get_scoreboard");
    if (res && res.ok) renderScoreboard(res.scores.players);
  }

  function bindScoreboardPage() {
    const btn = document.getElementById("btn-scoreboard-reset");
    if (!btn) return;
    btn.addEventListener("click", async () => {
      if (!confirm("همه امتیازها صفر شوند؟ (آیدی‌ها حفظ می‌شوند)")) return;
      const res = await callBridge("reset_scores");
      if (res && res.ok) {
        renderScoreboard(res.players ? res.players : (res.scores ? res.scores.players : {}));
        UI.toast("امتیازها صفر شد");
      }
    });
    document.querySelector('[data-nav="scoreboard"]')
      .addEventListener("click", loadScoreboard);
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
    bindIdManager();
    bindScoreboardPage();
    refreshIdSelects();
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

  /* small public surface for the other modules (network.js refreshes
     the ID dropdowns when a menu page opens) */
  window.App = { refreshIdSelects, loadScoreboard, loadIdManager };
})();
