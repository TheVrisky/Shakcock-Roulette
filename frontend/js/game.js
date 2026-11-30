/* game.js — stage 3: game table UI, seats, announcements, two-click shooting */
"use strict";

const Game = (function () {
  const $ = (sel, root) => (root || document).querySelector(sel);

  /* Persian messages for engine error codes (engine messages are English). */
  const ERROR_TEXT = {
    NOT_YOUR_TURN: "الان نوبت این بازیکن نیست",
    SELF_TARGET: "نمی‌توانید خودتان را هدف بگیرید",
    TARGET_DEAD: "این بازیکن دیگر در بازی نیست",
    NO_TARGET: "ابتدا یک هدف انتخاب کنید",
    EMPTY_MAGAZINE: "خشاب خالی است",
    MATCH_RUNNING: "مسابقه در جریان است",
    MATCH_NOT_ENDED: "مسابقه قبلی هنوز تمام نشده است",
    WRONG_PHASE: "در این وضعیت این کار ممکن نیست",
    NO_MATCH: "هیچ مسابقه‌ای در جریان نیست",
    BAD_PLAYER_COUNT: "تعداد بازیکنان باید بین ۲ تا ۸ باشد",
    UNKNOWN_TARGET: "در این جایگاه بازیکنی نیست",
    UNKNOWN_PLAYER: "این بازیکن وجود ندارد",
    PLAYER_DEAD: "این بازیکن حذف شده است",
    NOT_ALLOWED: "این کار فقط از سمت میزبان ممکن است",
  };

  /* Event kind -> announcement board styling */
  const EVENT_CLASS = {
    MATCH_STARTED: "ev-good",
    MATCH_RESTARTED: "ev-good",
    MATCH_FINISHED: "ev-good",
    SHELL_LIVE: "ev-bad",
    PLAYER_DIED: "ev-bad",
    TURN_CHANGED: "ev-warn",
    TARGET_SELECTED: "ev-warn",
  };

  function bridgeReady() {
    return typeof window.pywebview !== "undefined" && window.pywebview.api;
  }

  async function callGame(method, ...args) {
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

  /* ------------------------------------------------------------------
   * Local match setup page (2..8 player name inputs)
   * ------------------------------------------------------------------ */
  const MIN_PLAYERS = 2;
  const MAX_PLAYERS = 8;

  function playerRows() {
    return document.querySelectorAll("#local-players .local-player-row");
  }

  function addPlayerRow(value) {
    const rows = playerRows();
    if (rows.length >= MAX_PLAYERS) {
      UI.toast("حداکثر ۸ بازیکن مجاز است", "error");
      return;
    }
    const container = $("#local-players");
    const row = document.createElement("div");
    row.className = "local-player-row";
    const idx = document.createElement("span");
    idx.className = "player-index";
    idx.textContent = String(rows.length + 1);
    const input = document.createElement("input");
    input.type = "text";
    input.maxLength = 20;
    input.placeholder = "نام بازیکن " + (rows.length + 1);
    if (value) input.value = value;
    row.appendChild(idx);
    row.appendChild(input);
    container.appendChild(row);
    updatePlayerHint();
  }

  function removePlayerRow() {
    const rows = playerRows();
    if (rows.length <= MIN_PLAYERS) {
      UI.toast("حداقل ۲ بازیکن لازم است", "error");
      return;
    }
    rows[rows.length - 1].remove();
    updatePlayerHint();
  }

  function renumberRows() {
    playerRows().forEach((row, i) => {
      row.querySelector(".player-index").textContent = String(i + 1);
      row.querySelector("input").placeholder = "نام بازیکن " + (i + 1);
    });
  }

  function updatePlayerHint() {
    const n = playerRows().length;
    const hint = $("#player-count-hint");
    if (hint) hint.textContent = n + " بازیکن (حداقل ۲، حداکثر ۸)";
    const removeBtn = $("#btn-remove-player");
    if (removeBtn) removeBtn.disabled = n <= MIN_PLAYERS;
    const addBtn = $("#btn-add-player");
    if (addBtn) addBtn.disabled = n >= MAX_PLAYERS;
    renumberRows();
  }

  function showSetupErrors(errors) {
    const box = $("#local-setup-errors");
    if (!box) return;
    if (errors && errors.length) {
      box.textContent = errors.join(" | ");
      box.classList.remove("hidden");
    } else {
      box.classList.add("hidden");
    }
  }

  function collectPlayerNames() {
    const names = [];
    const errors = [];
    playerRows().forEach((row, i) => {
      const value = row.querySelector("input").value.trim();
      if (!value) errors.push("نام بازیکن " + (i + 1) + " خالی است");
      else names.push(value);
    });
    const seen = new Set();
    for (const name of names) {
      if (seen.has(name)) { errors.push("نام بازیکن‌ها نباید تکراری باشد"); break; }
      seen.add(name);
    }
    return { names, errors };
  }

  async function startLocalMatch() {
    const { names, errors } = collectPlayerNames();
    showSetupErrors(errors);
    if (errors.length) return;
    const res = await callGame("start_local_match", names);
    if (!res) return;
    if (res.ok) {
      showSetupErrors([]);
      cancelBotLoop();
      setTestMode(false);
      UI.showPage("game");
      render(res.state);
    } else {
      showSetupErrors([ERROR_TEXT[res.code] || res.error]);
    }
  }

  function bindSetup() {
    if (!$("#page-local-setup")) return;
    $("#btn-add-player").addEventListener("click", () => addPlayerRow());
    $("#btn-remove-player").addEventListener("click", removePlayerRow);
    $("#btn-start-local").addEventListener("click", startLocalMatch);
    // two default players; a third makes trying the table easier
    addPlayerRow();
    addPlayerRow();
    addPlayerRow();
  }

  /* ------------------------------------------------------------------
   * Test room (stage 5): 1 human + bots, exact same engine and UI
   * ------------------------------------------------------------------ */
  function showTestRoomErrors(errors) {
    const box = $("#test-room-errors");
    if (!box) return;
    if (errors && errors.length) {
      box.textContent = errors.join(" | ");
      box.classList.remove("hidden");
    } else {
      box.classList.add("hidden");
    }
  }

  async function startTestRoom(ev) {
    ev.preventDefault();
    const name = ($("#test-name").value || "").trim();
    const botCount = parseInt($("#test-bot-count").value, 10);
    if (!name) { showTestRoomErrors(["نام شما خالی است"]); return; }
    const res = await callGame("start_test_room", name, botCount);
    if (!res) return;
    if (!res.ok) {
      showTestRoomErrors([res.error || "شروع اتاق تست ناموفق بود"]);
      return;
    }
    showTestRoomErrors([]);
    cancelBotLoop();
    setTestMode(true); // bots now act through the paced step loop
    UI.showPage("game");
    render(res.state);
  }

  function bindTestRoom() {
    if (!$("#page-test-room")) return;
    $("#test-room-form").addEventListener("submit", startTestRoom);
  }

  /* ------------------------------------------------------------------
   * Game table rendering
   * ------------------------------------------------------------------ */
  let lastState = null;
  let lastPhase = null;

  /* Test-room pacing (stage 5 fix): bots act ONE STEP per call, with a
   * visible pause between actions, so the player can follow who did what.
   * The bridge exposes test_room_step() for exactly one bot action. */
  const BOT_FIRST_DELAY = 1300; // ms of silence after the human's shot
  const BOT_STEP_DELAY = 1900;  // ms between two bot actions
  let testMode = false;
  let humanSeat = 1;
  let botLoopRunning = false;
  let botGen = 0;
  let shotDelayTimer = null;

  function setTestMode(on) {
    testMode = !!on;
    if (on) humanSeat = 1;
  }

  function cancelBotLoop() {
    botGen++;                 // invalidate any in-flight loop
    botLoopRunning = false;
    if (shotDelayTimer) { clearTimeout(shotDelayTimer); shotDelayTimer = null; }
  }

  function seatPosition(i, n) {
    // Seats distributed on an oval, starting from the top, clockwise.
    const angle = (-90 + i * (360 / n)) * Math.PI / 180;
    return {
      x: 50 + 42 * Math.cos(angle),
      y: 50 + 36 * Math.sin(angle),
    };
  }

  function heartsHtml(player) {
    const max = player.max_hearts || 0;
    const have = player.hearts || 0;
    let html = "";
    for (let i = 0; i < max; i++) {
      html += i < have ? "♥" : "<span class='heart-lost'>♥</span>";
    }
    return html;
  }

  function renderSeats(state) {
    const table = $("#game-table");
    if (!table) return;
    // drop old seats (keep .table-center)
    table.querySelectorAll(".seat").forEach((el) => el.remove());
    const players = state.players || [];
    const n = players.length;
    players.forEach((player, i) => {
      const pos = seatPosition(i, n);
      const seat = document.createElement("div");
      seat.className = "seat";
      seat.style.left = pos.x + "%";
      seat.style.top = pos.y + "%";
      seat.dataset.seat = player.seat;

      const card = document.createElement("div");
      card.className = "seat-card";

      const name = document.createElement("div");
      name.className = "seat-name";
      name.textContent = player.name;
      name.title = player.name;

      const hearts = document.createElement("div");
      hearts.className = "seat-hearts";
      hearts.innerHTML = heartsHtml(player);

      const tag = document.createElement("div");
      tag.className = "seat-tag";

      card.appendChild(name);
      card.appendChild(hearts);
      card.appendChild(tag);
      seat.appendChild(card);

      const dead = player.status === "DEAD";
      if (dead) seat.classList.add("dead");
      else seat.classList.add("alive");
      if (player.seat === state.turn_seat && !dead) seat.classList.add("turn");
      if (player.seat === state.target_seat) {
        seat.classList.add("target");
        tag.textContent = "هدف";
      }

      seat.addEventListener("click", () => onSeatClick(player));
      table.appendChild(seat);
    });
  }

  function renderCenter(state) {
    const phaseLabel = $("#phase-label");
    const turnLabel = $("#turn-label");
    const magLabel = $("#magazine-status");
    const targetLabel = $("#target-label");
    if (!phaseLabel) return;

    if (state.phase === "PLAYING") {
      phaseLabel.textContent = "مسابقه در جریان است";
      const current = playerBySeat(state, state.turn_seat);
      turnLabel.textContent = "نوبت: " + (current ? current.name : "—");
      const loaded = state.magazine && state.magazine.loaded;
      magLabel.textContent = "خشاب: " + (loaded ? "بارگذاری‌شده ✔" : "—");
      if (state.target_seat != null) {
        const target = playerBySeat(state, state.target_seat);
        targetLabel.textContent = "هدف: " + (target ? target.name : "—") + " — برای شلیک دوباره کلیک کنید";
      } else {
        targetLabel.textContent = "";
      }
    } else if (state.phase === "MATCH_ENDED") {
      const winner = playerBySeat(state, state.winner_seat);
      phaseLabel.textContent = "مسابقه تمام شد";
      turnLabel.textContent = "برنده: " + (winner ? winner.name : "—");
      magLabel.textContent = "";
      targetLabel.textContent = "";
    } else {
      phaseLabel.textContent = "لابی";
      turnLabel.textContent = "—";
      magLabel.textContent = "";
      targetLabel.textContent = "";
    }
  }

  function renderAnnouncements(state) {
    const list = $("#announce-list");
    if (!list) return;
    const previousFirst = list.firstChild && list.firstChild.textContent;
    list.innerHTML = "";
    const events = (state.events || []).slice().reverse(); // newest first
    events.forEach((ev, i) => {
      const li = document.createElement("li");
      li.textContent = ev.text;
      li.className = EVENT_CLASS[ev.kind] || "";
      if (i === 0 && ev.text !== previousFirst) li.classList.add("ev-new");
      list.appendChild(li);
    });
  }

  function renderHint(state) {
    const hint = $("#action-hint");
    if (!hint) return;
    if (state.phase === "PLAYING") {
      hint.textContent = "کلیک اول: انتخاب هدف — کلیک دوم روی همان بازیکن: شلیک";
    } else if (state.phase === "MATCH_ENDED") {
      hint.textContent = "مسابقه تمام شد. می‌توانید مسابقه بعدی را آغاز کنید.";
    } else {
      hint.textContent = "—";
    }
  }

  function playerBySeat(state, seat) {
    return (state.players || []).find((p) => p.seat === seat) || null;
  }

  /* ------------------------------------------------------------------
   * Revolver icon: aims at the target (or turn) seat and recoils on shots
   * ------------------------------------------------------------------ */
  const TABLE_ASPECT = 1.6; // 16 / 10 — needed to compute aim angles

  function seatPercent(state, seat) {
    const players = state.players || [];
    const idx = players.findIndex((p) => p.seat === seat);
    if (idx < 0) return null;
    return seatPosition(idx, players.length);
  }

  function updateGunAim(state) {
    const rotator = $("#gun-rotator");
    if (!rotator) return;
    const seat = state.target_seat != null
      ? state.target_seat : state.turn_seat;
    const pos = seat != null ? seatPercent(state, seat) : null;
    if (!pos) {
      rotator.style.transform = "rotate(0deg)";
      return;
    }
    const dx = (pos.x - 50) * TABLE_ASPECT;
    const dy = pos.y - 50;
    const angle = Math.atan2(dy, dx) * 180 / Math.PI;
    rotator.style.transform = "rotate(" + angle.toFixed(1) + "deg)";
  }

  function fireGun() {
    const gun = $("#table-gun");
    if (!gun) return;
    gun.classList.remove("firing");
    void gun.offsetWidth; // restart the recoil animation
    gun.classList.add("firing");
    setTimeout(() => gun.classList.remove("firing"), 700);
  }

  /* ------------------------------------------------------------------
   * Turn timer (stage 5): counts down state.turn_seconds; expiry passes
   * the turn (the bridge routes force_end_turn for every role that may).
   * In the test room the countdown only runs while it is the human's
   * turn — bots act through the paced step loop instead.
   * ------------------------------------------------------------------ */
  let timerHandle = null;
  let timerDeadline = 0;

  function stopTurnTimer() {
    if (timerHandle !== null) {
      clearInterval(timerHandle);
      timerHandle = null;
    }
    const el = $("#turn-timer");
    if (el) el.hidden = true;
  }

  function startTurnTimer(state) {
    stopTurnTimer();
    const el = $("#turn-timer");
    if (!el) return;
    const seconds = state.turn_seconds;
    if (state.phase !== "PLAYING" || !seconds || seconds <= 0) return;
    if (testMode && state.turn_seat !== humanSeat) return; // bot thinking
    timerDeadline = Date.now() + seconds * 1000;

    const tick = () => {
      const left = Math.max(0, Math.ceil((timerDeadline - Date.now()) / 1000));
      el.hidden = false;
      el.textContent = "⏱ " + left + " ثانیه";
      el.classList.toggle("turn-timer-low", left <= 5);
      if (left <= 0) {
        stopTurnTimer();
        forceEndTurn();
      }
    };
    tick();
    timerHandle = setInterval(tick, 250);
  }

  async function forceEndTurn() {
    const res = await callGame("force_end_turn");
    if (res && res.ok) render(res.state);
  }

  function render(state) {
    lastState = state;
    renderSeats(state);
    renderCenter(state);
    renderAnnouncements(state);
    renderHint(state);
    updateGunAim(state);
    startTurnTimer(state);
    maybeRunBots(state);
    const ended = state.phase === "MATCH_ENDED";
    // victory sound exactly once per phase transition
    if (ended && lastPhase !== "MATCH_ENDED" && window.SFX) SFX.play("win");
    lastPhase = state.phase;
    const overlay = $("#winner-overlay");
    if (overlay) {
      if (ended) {
        const winner = playerBySeat(state, state.winner_seat);
        $("#winner-name").textContent = winner ? winner.name : "—";
        overlay.classList.remove("hidden");
      } else {
        overlay.classList.add("hidden");
      }
    }
  }

  /* ------------------------------------------------------------------
   * Paced bot loop (test room): one bridge call = one bot action, with a
   * visible pause, seat flash, sound and toast between actions.
   * ------------------------------------------------------------------ */
  function maybeRunBots(state) {
    if (!testMode || botLoopRunning) return;
    if (!state || state.phase !== "PLAYING") return;
    if (state.turn_seat == null || state.turn_seat === humanSeat) return;
    botLoop();
  }

  function botLoop() {
    botLoopRunning = true;
    const gen = ++botGen;
    const wait = lastPhase === "PLAYING" ? BOT_STEP_DELAY : BOT_FIRST_DELAY;
    setTimeout(() => botStepOnce(gen), wait);
  }

  async function botStepOnce(gen) {
    if (gen !== botGen) return; // loop was cancelled (leave/reset)
    const state = lastState;
    if (!state || state.phase !== "PLAYING" ||
        state.turn_seat === humanSeat) {
      botLoopRunning = false;
      return;
    }
    const res = await callGame("test_room_step");
    if (gen !== botGen) return;
    if (!res || !res.ok) {
      botLoopRunning = false;
      return;
    }
    if (!res.acted) {
      botLoopRunning = false;
      render(res.state);
      return;
    }
    // show exactly what this one bot did
    if (res.shell === "LIVE") {
      flashSeat(res.target_seat, "hit-live", 900);
      if (window.SFX) SFX.play(res.target_died ? "death" : "shot");
      UI.toast(
        res.shooter + " به " + res.target + " شلیک کرد — " +
        (res.target_died ? res.target + " حذف شد!" : res.target + " یک قلب از دست داد"),
        "error"
      );
    } else {
      flashSeat(res.target_seat, "hit-blank", 900);
      if (window.SFX) SFX.play("blank");
      UI.toast(res.shooter + " به " + res.target + " شلیک کرد — فشنگ مشقی بود");
    }
    fireGun();
    render(res.state);
    if (gen !== botGen) return;
    if (res.bots_pending) {
      setTimeout(() => botStepOnce(gen), BOT_STEP_DELAY);
    } else {
      botLoopRunning = false;
    }
  }

  /* ------------------------------------------------------------------
   * Two-click interaction: first click selects, second click shoots
   * ------------------------------------------------------------------ */
  function flashSeat(seatNumber, cls, ms) {
    const seat = document.querySelector('.seat[data-seat="' + seatNumber + '"]');
    if (!seat) return;
    seat.classList.add(cls);
    setTimeout(() => seat.classList.remove(cls), ms || 700);
  }

  async function onSeatClick(player) {
    const state = lastState;
    if (!state || state.phase !== "PLAYING") return;
    const shooterSeat = state.turn_seat;
    if (player.status !== "ALIVE") return;
    // while the paced bot loop is resolving turns, clicks are ignored
    if (testMode && (botLoopRunning || shooterSeat !== humanSeat)) return;

    if (player.seat === shooterSeat) {
      UI.toast(ERROR_TEXT.SELF_TARGET, "error");
      return;
    }

    if (state.target_seat === player.seat) {
      // second click on the same seat: fire
      const res = await callGame("shoot", shooterSeat);
      if (!res) return;
      if (!res.ok) {
        UI.toast(ERROR_TEXT[res.code] || res.error, "error");
        render(res.state);
        return;
      }
      const result = res.result || {};
      const target = playerBySeat(res.state, result.target_seat);
      // show the shot first (recoil + flash + sound), THEN the new state —
      // everything no longer happens in a blink
      fireGun();
      if (result.shell === "LIVE") {
        flashSeat(result.target_seat, "hit-live", 1100);
        if (window.SFX) SFX.play(result.target_died ? "death" : "shot");
        UI.toast(
          result.target_died
            ? "شلیک واقعی! " + (target ? target.name : "") + " حذف شد!"
            : "شلیک واقعی! " + (target ? target.name : "") + " یک قلب از دست داد",
          "error"
        );
      } else {
        flashSeat(result.target_seat, "hit-blank", 1100);
        if (window.SFX) SFX.play("blank");
        UI.toast("فشنگ مشقی بود — بی‌اثر");
      }
      const gen = botGen;
      shotDelayTimer = setTimeout(() => {
        shotDelayTimer = null;
        if (gen !== botGen) return;
        render(res.state); // render triggers the paced bot loop if needed
      }, 750);
    } else {
      // first click: select (or change) the target
      const res = await callGame("select_target", shooterSeat, player.seat);
      if (!res) return;
      if (!res.ok) {
        UI.toast(ERROR_TEXT[res.code] || res.error, "error");
        render(res.state);
        return;
      }
      render(res.state);
    }
  }

  /* ------------------------------------------------------------------
   * Game page actions
   * ------------------------------------------------------------------ */
  async function refresh() {
    const res = await callGame("get_game_state");
    if (res && res.ok) render(res.state);
  }

  async function nextMatch() {
    const res = await callGame("prepare_next_match");
    if (!res) return;
    if (res.ok) render(res.state);
    else UI.toast(ERROR_TEXT[res.code] || res.error, "error");
  }

  async function leaveGame() {
    // stop the paced bot loop and leave test mode first
    cancelBotLoop();
    setTestMode(false);
    // network session (host server or client link): disconnect first, and
    // let network.js stop its pollers; local mode just resets the engine
    const lobby = await callGame("get_lobby");
    if (lobby && lobby.ok && lobby.role !== "local") {
      await callGame("leave_server");
      if (window.Network) Network.resetToMenu();
    } else {
      await callGame("reset_game");
    }
    const overlay = $("#winner-overlay");
    if (overlay) overlay.classList.add("hidden");
    UI.showPage("main-menu");
    render({
      phase: "LOBBY", players: [], turn_seat: null, target_seat: null,
      starter_seat: null, winner_seat: null, magazine: null, events: [],
    });
  }

  function bindGamePage() {
    if (!$("#page-game")) return;
    $("#btn-leave-game").addEventListener("click", leaveGame);
    $("#btn-next-match").addEventListener("click", nextMatch);
    $("#btn-winner-menu").addEventListener("click", leaveGame);
  }

  /* ------------------------------------------------------------------
   * Bootstrap
   * ------------------------------------------------------------------ */
  function init() {
    bindSetup();
    bindTestRoom();
    bindGamePage();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  return { render, refresh, startLocalMatch };
})();
