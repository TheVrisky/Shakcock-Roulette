/* network.js — stage 4/10: create/join server, lobby polling, spectators,
 * room passwords and automatic reconnect. */
"use strict";

const Network = (function () {
  const $ = (sel) => document.querySelector(sel);

  const ROLE_LABEL = {
    local: "آفلاین",
    host: "میزبان",
    client: "متصل",
    spectator: "تماشاگر",
  };

  const AVATAR_GLYPHS = {
    fox: "🦊", owl: "🦉", cat: "🐱", robot: "🤖",
    ghost: "👻", skull: "💀", clown: "🤡", diamond: "💎",
  };

  let role = "local";
  let pollTimer = null;
  let gameTimer = null;
  let lastGameJson = null;
  let discoverTimer = null;
  let listening = false;

  // Stage 10 reconnect state
  let reconnectTimer = null;
  let reconnectCountdown = null;
  let reconnectDeadline = 0;
  let reconnectBusy = false;
  let reconnectLimit = 15;

  const FA_DIGITS = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];

  function fa(value) {
    return String(value == null ? 0 : value)
      .replace(/\d/g, (d) => FA_DIGITS[+d]);
  }

  function bridgeReady() {
    return typeof window.pywebview !== "undefined" && window.pywebview.api;
  }

  async function callApi(method, ...args) {
    if (!bridgeReady()) {
      UI.toast("اتصال به موتور بازی برقرار نیست", "error");
      return null;
    }
    try {
      return await window.pywebview.api[method](...args);
    } catch (err) {
      UI.toast("خطا در ارتباط با موتور بازی", "error");
      return null;
    }
  }

  function showBox(el) { if (el) el.classList.remove("hidden"); }
  function hideBox(el) { if (el) el.classList.add("hidden"); }

  function showErrors(boxId, errors) {
    const box = $(boxId);
    if (!box) return;
    if (errors && errors.length) {
      box.textContent = errors.join(" | ");
      showBox(box);
    } else {
      hideBox(box);
    }
  }

  /* ------------------------------------------------------------------
   * Lobby player/spectator lists
   * ------------------------------------------------------------------ */
  function renderPlayerList(listEl, players) {
    if (!listEl) return;
    listEl.innerHTML = "";
    const rows = players || [];
    if (!rows.length) {
      const li = document.createElement("li");
      li.className = "player-item player-none";
      li.textContent = "هنوز کسی نیست.";
      listEl.appendChild(li);
      return;
    }
    for (const player of rows) {
      const li = document.createElement("li");
      li.className = "player-item" +
        (player.status === "DISCONNECTED" ? " player-disconnected" : "");
      const marker = player.kind === "host" ? "[میزبان] " : "";
      const avatar = AVATAR_GLYPHS[player.avatar];
      li.textContent = "جایگاه " + fa(player.seat) + " — " + marker +
        (avatar ? avatar + " " : "") + player.name +
        (player.status === "DISCONNECTED" ? " (قطع موقت)" : "");
      listEl.appendChild(li);
    }
  }

  function renderSpectatorList(listEl, spectators) {
    if (!listEl) return;
    listEl.innerHTML = "";
    const rows = spectators || [];
    if (!rows.length) {
      const li = document.createElement("li");
      li.className = "player-item player-none";
      li.textContent = "تماشاگری وارد نشده است.";
      listEl.appendChild(li);
      return;
    }
    for (const spectator of rows) {
      const li = document.createElement("li");
      li.className = "player-item";
      li.textContent = "👁 " + spectator.name;
      listEl.appendChild(li);
    }
  }

  function spectatorCount(lobby) {
    return lobby && Array.isArray(lobby.spectators)
      ? lobby.spectators.length : 0;
  }

  /* ------------------------------------------------------------------
   * Shared lobby poller (host + client): lobby updates and match start
   * ------------------------------------------------------------------ */
  function startPolling() {
    stopPolling();
    pollTimer = setInterval(pollOnce, 1000);
    pollOnce();
  }

  function stopPolling() {
    if (pollTimer !== null) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  /* Game-page poller: other players' actions arrive as broadcasts; the UI
     re-renders only when the snapshot actually changes. */
  function startGamePolling() {
    if (gameTimer !== null) return;
    lastGameJson = null;
    gameTimer = setInterval(async () => {
      const res = await callApi("get_lobby");
      if (!res || !res.ok) return;
      if (res.role === "local") {
        resetToMenu();
        UI.showPage("main-menu");
        return;
      }
      if (res.disconnected) {
        beginReconnect(res);
        return;
      }
      syncViewer(res);
      const state = res.state;
      if (!state) return;
      const json = JSON.stringify(state);
      if (json !== lastGameJson) {
        lastGameJson = json;
        Game.render(state);
      }
    }, 700);
  }

  function stopGamePolling() {
    if (gameTimer !== null) {
      clearInterval(gameTimer);
      gameTimer = null;
    }
    lastGameJson = null;
  }

  /* Stage 7/10: tell the game UI which seat this client controls and
     whether it is a player, spectator, host or local hotseat. */
  function syncViewer(res) {
    if (!window.Game) return;
    if (res && res.role === "host") {
      Game.setRole("host");
      Game.setViewerSeat(1);
    } else if (res && res.role === "spectator") {
      Game.setRole("spectator");
      Game.setViewerSeat(null);
    } else if (res && res.role === "client") {
      Game.setRole("client");
      Game.setViewerSeat(res.seat);
    } else {
      Game.setRole("local");
      Game.setViewerSeat(null);
    }
  }

  async function pollOnce() {
    const res = await callApi("get_lobby");
    if (!res || !res.ok) return;
    if (res.role === "local") {
      // session ended elsewhere (server closed / kicked)
      resetToMenu();
      return;
    }
    if (res.disconnected) {
      role = res.role;
      syncViewer(res);
      beginReconnect(res);
      return;
    }
    role = res.role;
    UI.setConnStatus(role, ROLE_LABEL[role] || role);
    syncViewer(res);

    if (res.role === "host") {
      $("#host-room-name").textContent = res.server ? res.server.name : "—";
      $("#host-port").textContent = res.server ? fa(res.server.port) : "—";
      renderPlayerList($("#host-player-list"), res.lobby.players);
      renderSpectatorList($("#host-spectator-list"), res.lobby.spectators);
      const count = $("#host-spectator-count");
      if (count) count.textContent = fa(spectatorCount(res.lobby));
      const flags = $("#host-room-flags");
      if (flags) {
        const parts = [];
        if (res.server && res.server.password_required) {
          parts.push("🔒 اتاق رمزدار");
        } else {
          parts.push("اتاق بدون رمز");
        }
        parts.push(res.server && res.server.spectators_enabled
          ? "👁 تماشاگر مجاز است" : "تماشاگر غیرفعال");
        flags.textContent = parts.join(" — ");
      }
    } else {
      $("#client-room-name").textContent = res.server ? res.server.name : "—";
      const roleLine = $("#client-role-line");
      if (roleLine) {
        roleLine.textContent = res.role === "spectator"
          ? "نقش شما: تماشاگر (فقط مشاهده)"
          : "نقش شما: بازیکن جایگاه " + fa(res.seat);
      }
      renderPlayerList($("#client-player-list"), res.lobby.players);
      renderSpectatorList($("#client-spectator-list"), res.lobby.spectators);
    }

    const state = res.state;
    if (state && state.phase !== "LOBBY") {
      stopPolling();
      UI.showPage("game");
      Game.render(state);
      startGamePolling();
    }
  }

  function resetToMenu() {
    stopPolling();
    stopGamePolling();
    stopReconnect();
    stopDiscovery(true);
    role = "local";
    if (window.Game) {
      Game.setRole("local");
      Game.setViewerSeat(null);
    }
    UI.setConnStatus("offline", "آفلاین");
    hideBox($("#host-lobby"));
    hideBox($("#join-lobby"));
    showBox($("#create-server-form"));
    showBox($("#join-form"));
  }

  /* ------------------------------------------------------------------
   * Reconnect (stage 10)
   * ------------------------------------------------------------------ */
  function stopReconnect() {
    if (reconnectTimer !== null) {
      clearInterval(reconnectTimer);
      reconnectTimer = null;
    }
    if (reconnectCountdown !== null) {
      clearInterval(reconnectCountdown);
      reconnectCountdown = null;
    }
    reconnectBusy = false;
    hideBox($("#reconnect-overlay"));
  }

  async function reconnectSeconds() {
    const res = await callApi("get_settings");
    if (res && res.ok && res.settings && res.settings.reconnect_time) {
      return Math.max(3, parseInt(res.settings.reconnect_time, 10) || 15);
    }
    return 15;
  }

  async function beginReconnect(res) {
    if (reconnectTimer !== null) return; // already trying
    role = (res && res.role) || role;
    reconnectLimit = await reconnectSeconds();
    reconnectDeadline = Date.now() + reconnectLimit * 1000;
    showBox($("#reconnect-overlay"));
    updateReconnectCount();
    reconnectCountdown = setInterval(updateReconnectCount, 500);
    reconnectTimer = setInterval(tryReconnect, 2000);
    tryReconnect();
  }

  function updateReconnectCount() {
    const left = Math.max(
      0, Math.ceil((reconnectDeadline - Date.now()) / 1000));
    const el = $("#reconnect-count");
    if (el) el.textContent = fa(left);
    if (left <= 0) {
      finishReconnectFailure("مهلت اتصال مجدد تمام شد");
    }
  }

  async function tryReconnect() {
    if (reconnectBusy) return;
    reconnectBusy = true;
    const res = await callApi("reconnect_server");
    reconnectBusy = false;
    if (res && res.ok) {
      stopReconnect();
      if (window.SFX) SFX.play("reconnect");
      UI.toast("اتصال دوباره برقرار شد");
      await resumeAfterReconnect(res);
      return;
    }
    if (res && (res.code === "RESUME_EXPIRED" ||
                res.code === "RESUME_INVALID" ||
                res.code === "NO_CLIENT")) {
      finishReconnectFailure(
        res.code === "RESUME_EXPIRED"
          ? "مهلت اتصال مجدد تمام شد"
          : "اتصال مجدد ممکن نیست");
    }
  }

  async function resumeAfterReconnect() {
    const res = await callApi("get_lobby");
    if (!res || !res.ok || res.role === "local") {
      finishReconnectFailure("اتصال به سرور از دست رفت");
      return;
    }
    role = res.role;
    UI.setConnStatus(role, ROLE_LABEL[role] || role);
    syncViewer(res);
    const state = res.state;
    if (state && state.phase !== "LOBBY") {
      UI.showPage("game");
      Game.render(state);
      stopPolling();
      stopGamePolling();
      startGamePolling();
    } else {
      startPolling();
    }
  }

  function finishReconnectFailure(message) {
    stopReconnect();
    stopPolling();
    stopGamePolling();
    resetToMenu();
    UI.showPage("main-menu");
    UI.toast(message || "اتصال مجدد ناموفق بود", "error");
  }

  /* ------------------------------------------------------------------
   * Create server (host)
   * ------------------------------------------------------------------ */
  async function createServer(ev) {
    ev.preventDefault();
    const name = ($("#host-name").value || "").trim();
    if (!name) { showErrors("#create-server-errors", ["نام شما خالی است"]); return; }
    const room = ($("#server-name").value || "").trim();
    const password = ($("#host-password").value || "").trim();
    const spectatorsField = $("#host-spectators-enabled");
    const spectators = spectatorsField ? !!spectatorsField.checked : true;
    const res = await callApi(
      "host_create_server", name, room, null, password || null, spectators);
    if (!res) return;
    if (!res.ok) {
      showErrors("#create-server-errors", [res.error || "ساخت سرور ناموفق بود"]);
      return;
    }
    showErrors("#create-server-errors", []);
    hideBox($("#create-server-form"));
    showBox($("#host-lobby"));
    if (window.Music) Music.play("lobby");
    startPolling();
  }

  async function hostStart() {
    const res = await callApi("host_start_match");
    if (!res) return;
    if (!res.ok) {
      showErrors("#create-lobby-errors", [res.error || "شروع مسابقه ناموفق بود"]);
      return;
    }
    showErrors("#create-lobby-errors", []);
    if (window.Game) {
      Game.setRole("host");
      Game.setViewerSeat(1);
    }
    UI.showPage("game");
    Game.render(res.state);
  }

  async function hostClose() {
    await callApi("host_stop_server");
    resetToMenu();
    UI.showPage("main-menu");
  }

  /* ------------------------------------------------------------------
   * Join server (client): manual + discovery
   * ------------------------------------------------------------------ */
  async function activeAvatar() {
    if (!bridgeReady()) return null;
    try {
      const res = await window.pywebview.api.get_profile();
      if (res && res.ok && res.profile) return res.profile.avatar || null;
    } catch (err) {
      /* cosmetic only */
    }
    return null;
  }

  async function askPassword(server) {
    const field = $("#join-password");
    const typed = field ? (field.value || "").trim() : "";
    if (typed) return typed;
    if (!server || !server.password_required) return "";
    const entered = window.prompt("این اتاق رمز دارد؛ رمز اتاق را وارد کنید:");
    if (entered === null) return null;
    const clean = String(entered).trim();
    if (field) field.value = clean;
    return clean;
  }

  async function joinManual(ev) {
    ev.preventDefault();
    await joinFromFields(false);
  }

  async function joinAsSpectator() {
    await joinFromFields(true);
  }

  async function joinFromFields(asSpectator) {
    const name = ($("#join-name").value || "").trim();
    const address = ($("#join-ip").value || "").trim();
    // empty port -> the app's default server port
    const portField = parseInt($("#join-port").value, 10);
    const port = Number.isFinite(portField) ? portField : 55440;
    if (!name) { showErrors("#join-errors", ["نام بازیکن خالی است"]); return; }
    if (!address) { showErrors("#join-errors", ["آدرس IP خالی است"]); return; }
    const password = ($("#join-password").value || "").trim();
    await joinServer(address, port, name, password, asSpectator);
  }

  async function joinDiscovered(server, asSpectator) {
    const name = ($("#join-name").value || "").trim();
    if (!name) {
      showErrors("#join-errors", ["ابتدا نام بازیکن را وارد کنید"]);
      return;
    }
    const password = await askPassword(server);
    if (password === null) return; // user cancelled the prompt
    await joinServer(server.ip, server.port, name, password, asSpectator);
  }

  async function joinServer(address, port, name, password, asSpectator) {
    const avatar = await activeAvatar();
    const res = await callApi(
      "join_server", address, port, name, password || null,
      !!asSpectator, avatar);
    handleJoinResult(res);
  }

  function handleJoinResult(res) {
    if (!res) return;
    if (!res.ok) {
      const code = res.code;
      let message = res.error || "اتصال ناموفق بود";
      if (code === "PASSWORD_REQUIRED") {
        message = "این اتاق رمز دارد؛ رمز را در فیلد رمز وارد کنید";
      } else if (code === "BAD_PASSWORD") {
        message = "رمز اتاق درست نیست";
      } else if (code === "SPECTATOR_DISABLED") {
        message = "این اتاق ورود تماشاگر را نمی‌پذیرد";
      } else if (code === "SPECTATOR_FULL") {
        message = "ظرفیت تماشاگران این اتاق پر است";
      }
      showErrors("#join-errors", [message]);
      return;
    }
    showErrors("#join-errors", []);
    hideBox($("#join-form"));
    hideBox($("#discovered-list"));
    showBox($("#join-lobby"));
    stopDiscovery(false);
    if (window.SFX) SFX.play(res.spectator ? "spectator" : "click");
    if (window.Music) Music.play("lobby");
    startPolling();
  }

  async function leaveLobby() {
    await callApi("leave_server");
    resetToMenu();
    UI.showPage("main-menu");
  }

  /* ------------------------------------------------------------------
   * Discovery
   * ------------------------------------------------------------------ */
  async function toggleDiscovery() {
    if (listening) {
      stopDiscovery(false);
      return;
    }
    const res = await callApi("discovery_start");
    if (!res || !res.ok) {
      UI.toast("جست‌وجوی خودکار ممکن نیست", "error");
      return;
    }
    listening = true;
    $("#btn-discovery-toggle").textContent = "توقف جست‌وجو";
    discoverTimer = setInterval(refreshDiscovered, 1000);
    refreshDiscovered();
  }

  function stopDiscovery(resetButton) {
    if (discoverTimer !== null) {
      clearInterval(discoverTimer);
      discoverTimer = null;
    }
    if (listening) {
      callApi("discovery_stop");
      listening = false;
    }
    if (resetButton !== false) {
      const btn = $("#btn-discovery-toggle");
      if (btn) btn.textContent = "شروع جست‌وجوی خودکار";
    }
  }

  async function refreshDiscovered() {
    const res = await callApi("get_discovered_servers");
    if (!res || !res.ok) return;
    const list = $("#discovered-list");
    if (!list) return;
    list.innerHTML = "";
    if (!res.servers.length) {
      const li = document.createElement("li");
      li.className = "player-item player-none";
      li.textContent = "هنوز سروری پیدا نشد…";
      list.appendChild(li);
      return;
    }
    for (const server of res.servers) {
      const li = document.createElement("li");
      li.className = "player-item discovered-item";
      const label = document.createElement("span");
      const badges = [];
      if (server.password_required) badges.push("🔒");
      if (server.spectators_enabled) badges.push("👁");
      label.textContent = (badges.length ? badges.join(" ") + " " : "") +
        server.name + " (" + server.ip + ":" + fa(server.port) + ")";
      const actions = document.createElement("span");
      actions.className = "discovered-actions";
      const joinBtn = document.createElement("button");
      joinBtn.type = "button";
      joinBtn.className = "btn btn-primary btn-small";
      joinBtn.textContent = "پیوستن";
      joinBtn.addEventListener("click", () => joinDiscovered(server, false));
      actions.appendChild(joinBtn);
      if (server.spectators_enabled) {
        const watchBtn = document.createElement("button");
        watchBtn.type = "button";
        watchBtn.className = "btn btn-small";
        watchBtn.textContent = "تماشاگر";
        watchBtn.addEventListener("click", () => joinDiscovered(server, true));
        actions.appendChild(watchBtn);
      }
      li.appendChild(label);
      li.appendChild(actions);
      list.appendChild(li);
    }
  }

  /* ------------------------------------------------------------------
   * Bootstrap
   * ------------------------------------------------------------------ */
  function init() {
    if (!$("#page-create-server")) return;
    $("#create-server-form").addEventListener("submit", createServer);
    $("#btn-host-start").addEventListener("click", hostStart);
    $("#btn-host-close").addEventListener("click", hostClose);
    $("#join-form").addEventListener("submit", joinManual);
    const spectatorBtn = $("#btn-join-spectator");
    if (spectatorBtn) spectatorBtn.addEventListener("click", joinAsSpectator);
    $("#btn-discovery-toggle").addEventListener("click", toggleDiscovery);
    $("#btn-leave-lobby").addEventListener("click", leaveLobby);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  return { resetToMenu };
})();

window.Network = Network;
