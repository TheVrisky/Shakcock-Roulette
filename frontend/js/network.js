/* network.js — stage 4: create/join server pages, lobby polling, auto-join */
"use strict";

const Network = (function () {
  const $ = (sel) => document.querySelector(sel);

  const ROLE_LABEL = { local: "آفلاین", host: "میزبان", client: "متصل" };

  let role = "local";
  let pollTimer = null;
  let gameTimer = null;
  let lastGameJson = null;
  let discoverTimer = null;
  let listening = false;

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
   * Lobby player lists
   * ------------------------------------------------------------------ */
  function renderPlayerList(listEl, players) {
    if (!listEl) return;
    listEl.innerHTML = "";
    for (const player of players || []) {
      const li = document.createElement("li");
      li.className = "player-item" +
        (player.status === "DISCONNECTED" ? " player-disconnected" : "");
      const marker = player.kind === "host" ? "[میزبان] " : "";
      li.textContent = "جایگاه " + player.seat + " — " + marker + player.name;
      listEl.appendChild(li);
    }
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
        // server closed or we were kicked
        resetToMenu();
        UI.showPage("main-menu");
        return;
      }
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

  async function pollOnce() {
    const res = await callApi("get_lobby");
    if (!res || !res.ok) return;
    if (res.role === "local") {
      // session ended elsewhere (server closed / kicked)
      resetToMenu();
      return;
    }
    role = res.role;
    UI.setConnStatus(role, ROLE_LABEL[role] || role);

    if (res.role === "host") {
      $("#host-room-name").textContent = res.server ? res.server.name : "—";
      $("#host-port").textContent = res.server ? res.server.port : "—";
      renderPlayerList($("#host-player-list"), res.lobby.players);
    } else {
      $("#client-room-name").textContent = res.server ? res.server.name : "—";
      renderPlayerList($("#client-player-list"), res.lobby.players);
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
    stopDiscovery(true);
    role = "local";
    UI.setConnStatus("offline", "آفلاین");
    hideBox($("#host-lobby"));
    hideBox($("#join-lobby"));
    showBox($("#create-server-form"));
    showBox($("#join-form"));
  }

  /* ------------------------------------------------------------------
   * Create server (host)
   * ------------------------------------------------------------------ */
  async function createServer(ev) {
    ev.preventDefault();
    const name = ("#host-name" && $("#host-name").value || "").trim();
    if (!name) { showErrors("#create-server-errors", ["نام شما خالی است"]); return; }
    const room = ("#server-name" && $("#server-name").value || "").trim();
    const res = await callApi("host_create_server", name, room);
    if (!res) return;
    if (!res.ok) {
      showErrors("#create-server-errors", [res.error || "ساخت سرور ناموفق بود"]);
      return;
    }
    showErrors("#create-server-errors", []);
    hideBox($("#create-server-form"));
    showBox($("#host-lobby"));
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
  async function joinManual(ev) {
    ev.preventDefault();
    const name = ($("#join-name").value || "").trim();
    const address = ($("#join-ip").value || "").trim();
    // empty port -> the app's default server port
    const portField = parseInt($("#join-port").value, 10);
    const port = Number.isFinite(portField) ? portField : 55440;
    if (!name) { showErrors("#join-errors", ["ابتدا از تنظیمات یک آیدی بسازید و انتخاب کنید"]); return; }
    if (!address) { showErrors("#join-errors", ["آدرس IP خالی است"]); return; }
    const res = await callApi("join_server", address, port, name);
    handleJoinResult(res);
  }

  async function joinDiscovered(server) {
    const name = ($("#join-name").value || "").trim();
    if (!name) {
      showErrors("#join-errors", ["ابتدا از تنظیمات یک آیدی بسازید و انتخاب کنید"]);
      return;
    }
    const res = await callApi("join_server", server.ip, server.port, name);
    handleJoinResult(res);
  }

  function handleJoinResult(res) {
    if (!res) return;
    if (!res.ok) {
      showErrors("#join-errors", [res.error || "اتصال ناموفق بود"]);
      return;
    }
    showErrors("#join-errors", []);
    hideBox($("#join-form"));
    hideBox($("#discovered-list"));
    showBox($("#join-lobby"));
    stopDiscovery(false);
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
      label.textContent = server.name + " (" + server.ip + ":" + server.port + ")";
      const joinBtn = document.createElement("button");
      joinBtn.type = "button";
      joinBtn.className = "btn btn-primary btn-small";
      joinBtn.textContent = "پیوستن";
      joinBtn.addEventListener("click", () => joinDiscovered(server));
      li.appendChild(label);
      li.appendChild(joinBtn);
      list.appendChild(li);
    }
  }

  /* ------------------------------------------------------------------
   * Bootstrap
   * ------------------------------------------------------------------ */
  function init() {
    if (!$("#page-create-server")) return;
    // fill the ID dropdowns whenever one of the network pages opens
    document.body.addEventListener("click", (ev) => {
      const nav = ev.target.closest("[data-nav]");
      if (nav && ["create-server", "join-server", "test-room"]
          .includes(nav.dataset.nav) && typeof App !== "undefined"
          && App.refreshIdSelects) {
        App.refreshIdSelects();
      }
    });
    $("#create-server-form").addEventListener("submit", createServer);
    $("#btn-host-start").addEventListener("click", hostStart);
    $("#btn-host-close").addEventListener("click", hostClose);
    $("#join-form").addEventListener("submit", joinManual);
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
