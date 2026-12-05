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
    if (!settings) return;
    if (window.SFX) {
      SFX.setEnabled(settings.sfx_enabled);
      SFX.setVolume(settings.sfx_volume);
    }
    if (window.Music) {
      Music.setEnabled(settings.music_enabled);
      Music.setVolume(settings.music_volume);
    }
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
    form.elements.starting_items.value = settings.starting_items;
    form.elements.max_inventory.value = settings.max_inventory;
    form.elements.shop_choices.value = settings.shop_choices;
    form.elements.starting_lives.value = settings.starting_lives;
    form.elements.revive_hearts.value = settings.revive_hearts;
    form.elements.sfx_enabled.checked = !!settings.sfx_enabled;
    form.elements.sfx_volume.value = settings.sfx_volume;
    if (form.elements.music_enabled) {
      form.elements.music_enabled.checked = !!settings.music_enabled;
    }
    if (form.elements.music_volume) {
      form.elements.music_volume.value = settings.music_volume;
    }
    form.elements.scanlines_enabled.checked = !!settings.scanlines_enabled;
    form.elements.animations_enabled.checked = !!settings.animations_enabled;
    updateVolumeHint(parseInt(settings.sfx_volume, 10));
    updateMusicVolumeHint(parseInt(settings.music_volume, 10));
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
      starting_items: parseInt(form.elements.starting_items.value, 10),
      max_inventory: parseInt(form.elements.max_inventory.value, 10),
      shop_choices: parseInt(form.elements.shop_choices.value, 10),
      starting_lives: parseInt(form.elements.starting_lives.value, 10),
      revive_hearts: parseInt(form.elements.revive_hearts.value, 10),
      sfx_enabled: form.elements.sfx_enabled.checked,
      sfx_volume: parseInt(form.elements.sfx_volume.value, 10),
      music_enabled: form.elements.music_enabled
        ? form.elements.music_enabled.checked : true,
      music_volume: form.elements.music_volume
        ? parseInt(form.elements.music_volume.value, 10) : 35,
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

  function updateMusicVolumeHint(value) {
    const hint = document.getElementById("music-volume-hint");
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
    if (form.elements.music_volume) {
      form.elements.music_volume.addEventListener("input", (ev) => {
        const value = parseInt(ev.target.value, 10);
        updateMusicVolumeHint(value);
        if (window.Music) Music.setVolume(value);
      });
    }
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
   * Profiles, avatars, stats & achievements (stage 9)
   * ------------------------------------------------------------------ */
  const AVATAR_FALLBACK = [
    { id: "fox", glyph: "🦊", name: "روباه" },
    { id: "owl", glyph: "🦉", name: "جغد" },
    { id: "cat", glyph: "🐱", name: "گربه" },
    { id: "robot", glyph: "🤖", name: "ربات" },
    { id: "ghost", glyph: "👻", name: "روح" },
    { id: "skull", glyph: "💀", name: "جمجمه" },
    { id: "clown", glyph: "🤡", name: "دلقک" },
    { id: "diamond", glyph: "💎", name: "الماس" },
  ];

  const PROFILE_STAT_FIELDS = [
    ["matches", "مسابقات"],
    ["wins", "بردها"],
    ["losses", "باخت‌ها"],
    ["current_streak", "استریک فعلی"],
    ["best_streak", "بهترین استریک"],
    ["revives", "بازگشت با جان"],
    ["items_used", "آیتم مصرف‌شده"],
    ["shots_fired", "شلیک‌ها"],
    ["live_hits", "برخورد واقعی"],
    ["damage_dealt", "آسیب واردشده"],
    ["damage_taken", "آسیب دریافتی"],
    ["kills", "حذف‌ها"],
    ["knife_kills", "حذف با چاقو"],
    ["perfect_wins", "برد بی‌خراش"],
  ];

  const profileCache = {
    profiles: [],
    activeId: null,
    avatars: AVATAR_FALLBACK.slice(),
    selectedAvatar: "fox",
    autoName: "",
  };

  let profileDeleteArmed = false;
  let profileDeleteTimer = null;

  function resetProfileDeleteButton() {
    profileDeleteArmed = false;
    if (profileDeleteTimer) clearTimeout(profileDeleteTimer);
    profileDeleteTimer = null;
    const button = document.getElementById("btn-profile-delete");
    if (button) button.textContent = "حذف پروفایل";
  }

  function profileError(message) {
    const box = document.getElementById("profile-errors");
    if (!box) return;
    if (message) {
      box.textContent = message;
      box.classList.remove("hidden");
    } else {
      box.classList.add("hidden");
    }
  }

  function updateDefaultNameFields(name) {
    if (!name) return;
    for (const id of ["host-name", "join-name", "test-name"]) {
      const field = document.getElementById(id);
      if (!field) continue;
      const current = (field.value || "").trim();
      if (!current || current === profileCache.autoName) field.value = name;
    }
    profileCache.autoName = name;
  }

  function renderProfileSelect() {
    const select = document.getElementById("profile-select");
    if (!select) return;
    select.innerHTML = "";
    for (const profile of profileCache.profiles) {
      const option = document.createElement("option");
      option.value = profile.id;
      option.textContent = profile.name;
      if (profile.id === profileCache.activeId) option.selected = true;
      select.appendChild(option);
    }
  }

  function renderAvatarGrid() {
    const grid = document.getElementById("profile-avatar-grid");
    if (!grid) return;
    grid.innerHTML = "";
    const avatars = profileCache.avatars.length
      ? profileCache.avatars : AVATAR_FALLBACK;
    for (const avatar of avatars) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "profile-avatar";
      if (avatar.id === profileCache.selectedAvatar) {
        button.classList.add("selected");
      }
      button.dataset.avatar = avatar.id;
      const glyph = document.createElement("span");
      glyph.className = "profile-avatar-glyph";
      glyph.textContent = avatar.glyph;
      const label = document.createElement("span");
      label.className = "profile-avatar-name";
      label.textContent = avatar.name;
      button.appendChild(glyph);
      button.appendChild(label);
      button.addEventListener("click", () => {
        profileCache.selectedAvatar = avatar.id;
        renderAvatarGrid();
      });
      grid.appendChild(button);
    }
  }

  function renderProfileStats(stats) {
    const box = document.getElementById("profile-stats");
    if (!box) return;
    box.innerHTML = "";
    const data = stats || {};
    const matches = parseInt(data.matches, 10) || 0;
    const wins = parseInt(data.wins, 10) || 0;
    const winRate = matches ? Math.round((wins / matches) * 100) : 0;
    const rows = PROFILE_STAT_FIELDS.map(([key, label]) => [label, data[key] || 0]);
    rows.splice(3, 0, ["نرخ برد", winRate + "٪"]);
    for (const [label, value] of rows) {
      const card = document.createElement("div");
      card.className = "stat-card";
      const valueEl = document.createElement("div");
      valueEl.className = "stat-value";
      valueEl.textContent = String(value);
      const labelEl = document.createElement("div");
      labelEl.className = "stat-label";
      labelEl.textContent = label;
      card.appendChild(valueEl);
      card.appendChild(labelEl);
      box.appendChild(card);
    }
  }

  function renderProfileAchievements(catalog) {
    const box = document.getElementById("profile-achievements");
    if (!box) return;
    box.innerHTML = "";
    if (!catalog || !catalog.length) {
      box.textContent = "دستاوردی برای نمایش نیست.";
      return;
    }
    for (const item of catalog) {
      const card = document.createElement("div");
      card.className = "achievement " +
        (item.unlocked ? "unlocked" : "locked");
      const icon = document.createElement("div");
      icon.className = "achievement-icon";
      icon.textContent = item.icon || "🏅";
      const body = document.createElement("div");
      body.className = "achievement-body";
      const title = document.createElement("div");
      title.className = "achievement-name";
      title.textContent = item.name;
      const desc = document.createElement("div");
      desc.className = "achievement-desc";
      desc.textContent = item.description;
      if (item.unlocked && item.unlocked_at) {
        const stamp = document.createElement("div");
        stamp.className = "achievement-time";
        stamp.textContent = "باز شده در " +
          String(item.unlocked_at).replace("T", " ");
        body.appendChild(title);
        body.appendChild(desc);
        body.appendChild(stamp);
      } else {
        body.appendChild(title);
        body.appendChild(desc);
      }
      card.appendChild(icon);
      card.appendChild(body);
      box.appendChild(card);
    }
  }

  function applyProfile(profile) {
    if (!profile) return;
    profileCache.activeId = profile.id;
    profileCache.selectedAvatar = profile.avatar || "fox";
    const nameInput = document.getElementById("profile-name");
    if (nameInput) nameInput.value = profile.name;
    renderProfileSelect();
    renderAvatarGrid();
    renderProfileStats(profile.stats);
    updateDefaultNameFields(profile.name);
  }

  async function loadAchievements(profileId) {
    if (!bridgeReady()) return;
    try {
      const res = await window.pywebview.api.get_achievements(profileId);
      if (res && res.ok) renderProfileAchievements(res.catalog);
    } catch (err) {
      /* leave the current list as-is */
    }
  }

  async function loadProfilesPage() {
    if (!bridgeReady()) return;
    profileError("");
    resetProfileDeleteButton();
    try {
      const [res, avatarRes] = await Promise.all([
        window.pywebview.api.get_profiles(),
        window.pywebview.api.get_avatar_catalog(),
      ]);
      if (!res || !res.ok) {
        profileError((res && res.error) || "خواندن پروفایل‌ها ناموفق بود");
        return;
      }
      profileCache.profiles = res.profiles || [];
      profileCache.activeId = res.active_id;
      if (avatarRes && avatarRes.ok && avatarRes.avatars.length) {
        profileCache.avatars = avatarRes.avatars;
      }
      const active = profileCache.profiles.find(
        (p) => p.id === profileCache.activeId) || profileCache.profiles[0];
      if (active) applyProfile(active);
      if (profileCache.activeId) loadAchievements(profileCache.activeId);
    } catch (err) {
      profileError("خواندن پروفایل‌ها ناموفق بود");
    }
  }

  function bindProfilePage() {
    if (!document.getElementById("page-profiles")) return;
    const select = document.getElementById("profile-select");
    if (select) {
      select.addEventListener("change", async () => {
        if (!bridgeReady()) return;
        try {
          const res = await window.pywebview.api.set_active_profile(select.value);
          if (res && res.ok) {
            await loadProfilesPage();
            UI.toast("پروفایل فعال عوض شد");
          } else {
            profileError((res && res.error) || "تغییر پروفایل ناموفق بود");
          }
        } catch (err) {
          profileError("تغییر پروفایل ناموفق بود");
        }
      });
    }

    const saveBtn = document.getElementById("btn-profile-save");
    if (saveBtn) {
      saveBtn.addEventListener("click", async () => {
        if (!bridgeReady() || !profileCache.activeId) return;
        const nameInput = document.getElementById("profile-name");
        try {
          const res = await window.pywebview.api.update_profile(
            profileCache.activeId,
            nameInput ? nameInput.value : "",
            profileCache.selectedAvatar);
          if (res && res.ok) {
            profileError("");
            await loadProfilesPage();
            UI.toast("پروفایل ذخیره شد");
          } else {
            profileError((res && res.error) || "ذخیره پروفایل ناموفق بود");
          }
        } catch (err) {
          profileError("ذخیره پروفایل ناموفق بود");
        }
      });
    }

    const newBtn = document.getElementById("btn-profile-new");
    if (newBtn) {
      newBtn.addEventListener("click", async () => {
        if (!bridgeReady()) return;
        const nameInput = document.getElementById("profile-name");
        const base = (((nameInput && nameInput.value) || "").trim() ||
          "بازیکن").slice(0, 20);
        const taken = new Set(
          profileCache.profiles.map((p) => String(p.name || "").toLowerCase()));
        let name = base;
        let counter = 2;
        while (taken.has(name.toLowerCase())) {
          const suffix = " " + counter;
          name = base.slice(0, Math.max(1, 20 - suffix.length)) + suffix;
          counter += 1;
        }
        try {
          const res = await window.pywebview.api.create_profile(
            name, profileCache.selectedAvatar);
          if (res && res.ok) {
            profileError("");
            await loadProfilesPage();
            UI.toast("پروفایل جدید ساخته شد");
          } else {
            profileError((res && res.error) || "ساخت پروفایل ناموفق بود");
          }
        } catch (err) {
          profileError("ساخت پروفایل ناموفق بود");
        }
      });
    }

    const deleteBtn = document.getElementById("btn-profile-delete");
    if (deleteBtn) {
      deleteBtn.addEventListener("click", async () => {
        if (!bridgeReady() || !profileCache.activeId) return;
        if (!profileDeleteArmed) {
          profileDeleteArmed = true;
          deleteBtn.textContent = "تأیید حذف؟ دوباره بزنید";
          if (profileDeleteTimer) clearTimeout(profileDeleteTimer);
          profileDeleteTimer = setTimeout(resetProfileDeleteButton, 4000);
          return;
        }
        resetProfileDeleteButton();
        try {
          const res = await window.pywebview.api.delete_profile(
            profileCache.activeId);
          if (res && res.ok) {
            profileError("");
            await loadProfilesPage();
            UI.toast("پروفایل حذف شد");
          } else {
            profileError((res && res.error) || "حذف پروفایل ناموفق بود");
          }
        } catch (err) {
          profileError("حذف پروفایل ناموفق بود");
        }
      });
    }

    const nav = document.querySelector('[data-nav="profiles"]');
    if (nav) nav.addEventListener("click", loadProfilesPage);
  }

  async function initProfileDefaults() {
    if (!bridgeReady()) return;
    try {
      const res = await window.pywebview.api.get_profile();
      if (res && res.ok && res.profile) {
        profileCache.autoName = res.profile.name;
        updateDefaultNameFields(res.profile.name);
      }
    } catch (err) {
      /* no profile: leave the name fields untouched */
    }
  }

  /* ------------------------------------------------------------------
   * Local leaderboard (stage 10)
   * ------------------------------------------------------------------ */
  function faNumber(value) {
    const digits = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];
    return String(value == null ? 0 : value)
      .replace(/\d/g, (d) => digits[+d]);
  }

  function avatarGlyph(avatarId) {
    const found = (profileCache.avatars || AVATAR_FALLBACK)
      .find((a) => a.id === avatarId);
    if (found) return found.glyph;
    const fallback = AVATAR_FALLBACK.find((a) => a.id === avatarId);
    return fallback ? fallback.glyph : "🎲";
  }

  function renderLeaderboard(rows) {
    const body = document.getElementById("leaderboard-body");
    if (!body) return;
    body.innerHTML = "";
    if (!rows || !rows.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 6;
      td.className = "player-none";
      td.textContent = "هنوز آماری ثبت نشده است";
      tr.appendChild(td);
      body.appendChild(tr);
      return;
    }
    for (const row of rows) {
      const tr = document.createElement("tr");
      if (row.rank === 1) tr.className = "leaderboard-first";
      const rank = document.createElement("td");
      rank.className = "leaderboard-rank";
      rank.textContent = row.rank === 1 ? "🥇" : faNumber(row.rank);
      const player = document.createElement("td");
      const glyph = document.createElement("span");
      glyph.className = "leaderboard-avatar";
      glyph.textContent = avatarGlyph(row.avatar);
      const name = document.createElement("span");
      name.className = "leaderboard-name";
      name.textContent = row.name;
      player.appendChild(glyph);
      player.appendChild(name);
      const matches = document.createElement("td");
      matches.textContent = faNumber(row.matches);
      const wins = document.createElement("td");
      wins.textContent = faNumber(row.wins);
      const rate = document.createElement("td");
      rate.textContent = faNumber(Math.round((row.win_rate || 0) * 100)) + "٪";
      const streak = document.createElement("td");
      streak.textContent = faNumber(row.best_streak);
      tr.appendChild(rank);
      tr.appendChild(player);
      tr.appendChild(matches);
      tr.appendChild(wins);
      tr.appendChild(rate);
      tr.appendChild(streak);
      body.appendChild(tr);
    }
  }

  async function loadLeaderboard() {
    if (!bridgeReady()) return;
    try {
      const res = await window.pywebview.api.get_leaderboard(20);
      if (res && res.ok) renderLeaderboard(res.rows);
    } catch (err) {
      renderLeaderboard([]);
    }
  }

  function bindLeaderboardPage() {
    if (!document.getElementById("page-leaderboard")) return;
    const nav = document.querySelector('[data-nav="leaderboard"]');
    if (nav) nav.addEventListener("click", loadLeaderboard);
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
        if (window.Music) {
          const page = navBtn.dataset.nav;
          if (page === "main-menu" || page === "settings" ||
              page === "history" || page === "profiles" ||
              page === "leaderboard" || page === "about" ||
              page === "help" || page === "blacklist") {
            Music.play("menu");
          } else if (page === "create-server" || page === "join-server") {
            Music.play("lobby");
          }
        }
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
    bindProfilePage();
    bindLeaderboardPage();
    initSettings();
    initProfileDefaults();
    initAbout();
    if (window.SFX) SFX.init();
    if (window.Music) Music.init();
    UI.setConnStatus("offline", "آفلاین");
    UI.showPage("main-menu");
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
