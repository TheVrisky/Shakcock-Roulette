/* game.js — game table UI, seats, announcements, two-click shooting */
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
   * Test room (single-player with bots, stage 5)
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
      showTestRoomErrors([res.error || "شروع بازی ناموفق بود"]);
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

  /* Test-room pacing (stage 7): bots act ONE STEP per call, with a
   * visible pause between actions (~5s so the game feels real). The
   * bridge exposes test_room_step() for exactly one bot action. */
  const BOT_FIRST_DELAY = 3000; // ms of silence after the human's shot
  const BOT_STEP_DELAY = 5000;  // ms between two bot actions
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

    const roundLine = state.rounds_total
      ? " — دست " + faNum(state.round_number) + " از " + faNum(state.rounds_total)
      : "";

    if (state.phase === "PLAYING") {
      phaseLabel.textContent = "مسابقه در جریان است" + roundLine;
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
      phaseLabel.textContent = "پایان دست" + roundLine;
      turnLabel.textContent = "برنده دست: " + (winner ? winner.name : "—");
      magLabel.textContent = standingsLine(state);
      targetLabel.textContent = "";
    } else if (state.phase === "GAME_ENDED") {
      phaseLabel.textContent = "بازی تمام شد";
      turnLabel.textContent = "شاه تیر مشخص شد";
      magLabel.textContent = standingsLine(state);
      targetLabel.textContent = "";
    } else {
      phaseLabel.textContent = "لابی";
      turnLabel.textContent = "—";
      magLabel.textContent = "";
      targetLabel.textContent = "";
    }
  }

  /* Persian digits for board labels */
  function faNum(value) {
    const digits = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];
    return String(value).replace(/\d/g, (d) => digits[+d]);
  }

  function standingsLine(state) {
    const rows = state.round_wins || [];
    if (!rows.length) return "";
    return "امتیازها: " + rows
      .map((r) => r.name + " " + faNum(r.wins))
      .join(" | ");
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

  function playerBySeat(state, seat) {
    return (state.players || []).find((p) => p.seat === seat) || null;
  }

  /* ------------------------------------------------------------------
   * Revolver: sits at the SHOOTER's seat and its barrel points at the
   * target (stage 7 fix — previously it sat in the middle and turned
   * towards the shooter's own seat, so every shot looked like suicide).
   * ------------------------------------------------------------------ */
  const TABLE_ASPECT = 1.6; // 16 / 10 — needed to compute aim angles

  function seatPercent(state, seat) {
    const players = state.players || [];
    const idx = players.findIndex((p) => p.seat === seat);
    if (idx < 0) return null;
    return seatPosition(idx, players.length);
  }

  function updateGunAim(state) {
    const gun = $("#table-gun");
    const rotator = $("#gun-rotator");
    if (!gun || !rotator) return;
    if (state.phase !== "PLAYING" || state.turn_seat == null) {
      gun.classList.add("hidden");
      return;
    }
    const shooterPos = seatPercent(state, state.turn_seat);
    if (!shooterPos) { gun.classList.add("hidden"); return; }
    gun.classList.remove("hidden");

    // aim at the selected target; without one, rest pointing at the
    // table centre like a gun laid on the table
    let targetPos = state.target_seat != null
      ? seatPercent(state, state.target_seat) : null;
    if (!targetPos) targetPos = { x: 50, y: 50 };
    // both points live in the table's %-space; correct for the 16/10
    // aspect so angles look right on screen
    const dx = (targetPos.x - shooterPos.x) * TABLE_ASPECT;
    const dy = targetPos.y - shooterPos.y;
    const angle = Math.atan2(dy, dx) * 180 / Math.PI;

    gun.style.left = shooterPos.x + "%";
    gun.style.top = shooterPos.y + "%";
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
   * In the single-player mode the countdown only runs while it is the
   * human's turn — bots act through the paced step loop instead.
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

  /* ------------------------------------------------------------------
   * Stage 7 round flow: ammo reveal banner, 5-second round-winner
   * popup, golden king popup and the admin restart button.
   * ------------------------------------------------------------------ */
  let lastRevealKey = null;
  let revealTimer = null;
  let roundPopupShownFor = null;  // round number already popped up
  let roundCountdownTimer = null;
  let kingShown = false;

  function maybeShowAmmoReveal(state) {
    const banner = $("#ammo-reveal");
    if (!banner) return;
    const reveal = state.magazine_reveal;
    if (!reveal || state.phase !== "PLAYING") {
      return;
    }
    const key = JSON.stringify(reveal) + ":" + state.round_number;
    if (key === lastRevealKey) return;
    lastRevealKey = key;
    const digits = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];
    const fa = (n) => String(n).replace(/\d/g, (d) => digits[+d]);
    banner.innerHTML =
      "<b>خشاب جدید</b> — " + fa(reveal.total) + " فشنگ: " +
      "<span class='reveal-live'>" + fa(reveal.live) + " واقعی</span> و " +
      "<span class='reveal-blank'>" + fa(reveal.blank) + " مشقی</span>";
    banner.classList.remove("hidden");
    if (window.SFX) SFX.play("turn");
    if (revealTimer) clearTimeout(revealTimer);
    revealTimer = setTimeout(() => banner.classList.add("hidden"), 3000);
  }

  function stopRoundCountdown() {
    if (roundCountdownTimer) { clearInterval(roundCountdownTimer); roundCountdownTimer = null; }
  }

  /* MATCH_ENDED -> round-winner popup with a 5-second countdown, then
   * the next round starts automatically (by the admin/host; clients
   * just receive the broadcast). */
  function maybeShowRoundPopup(state) {
    const overlay = $("#winner-overlay");
    if (!overlay) return;
    if (state.phase !== "MATCH_ENDED" || state.winner_seat == null) {
      if (state.phase === "PLAYING") roundPopupShownFor = null;
      overlay.classList.add("hidden");
      stopRoundCountdown();
      return;
    }
    if (roundPopupShownFor === state.round_number) return; // already shown
    roundPopupShownFor = state.round_number;

    const winner = playerBySeat(state, state.winner_seat);
    $("#winner-title").textContent =
      "پایان دست " + faNum(state.round_number) + " از " + faNum(state.rounds_total);
    $("#winner-name").textContent = winner ? winner.name : "—";
    const score = (state.round_wins || []).find(
      (r) => r.seat === state.winner_seat);
    $("#winner-countdown").textContent =
      "امتیاز این بازیکن: " + faNum(score ? score.wins : 0) +
      " — دست بعدی تا ۵ ثانیه…";
    overlay.classList.remove("hidden");
    if (window.SFX) SFX.play("win");

    let left = 5;
    stopRoundCountdown();
    roundCountdownTimer = setInterval(() => {
      left -= 1;
      const cd = $("#winner-countdown");
      if (cd) cd.textContent = "دست بعدی تا " + faNum(Math.max(left, 0)) + " ثانیه…";
      if (left <= 0) {
        stopRoundCountdown();
        overlay.classList.add("hidden");
        nextMatch(true); // admin/host; clients ignore the "not allowed" error
      }
    }, 1000);
  }

  /* GAME_ENDED -> golden king popup with the standings; the restart
   * button only shows for the admin (local/test/host). */
  async function maybeShowKingPopup(state) {
    const overlay = $("#king-overlay");
    if (!overlay) return;
    if (state.phase !== "GAME_ENDED" || state.game_winner_seat == null) {
      overlay.classList.add("hidden");
      if (state.phase === "PLAYING") kingShown = false;
      return;
    }
    if (kingShown) return;
    kingShown = true;
    stopRoundCountdown();
    $("#winner-overlay").classList.add("hidden");

    const king = playerBySeat(state, state.game_winner_seat);
    $("#king-name").textContent = king ? king.name : "—";
    const list = $("#king-table");
    list.innerHTML = "";
    for (const row of state.round_wins || []) {
      const li = document.createElement("li");
      li.textContent = row.name + " — " + faNum(row.wins) + " برد";
      if (row.seat === state.game_winner_seat) li.classList.add("king-row");
      list.appendChild(li);
    }
    // admin check: everyone except a pure LAN client may restart
    let isAdmin = true;
    try {
      const lobby = await callGame("get_lobby");
      if (lobby && lobby.ok && lobby.role === "client") isAdmin = false;
    } catch (err) { /* local mode stays admin */ }
    $("#btn-king-restart").classList.toggle("hidden", !isAdmin);
    overlay.classList.remove("hidden");
    if (window.SFX) SFX.play("win");
  }

  function render(state) {
    lastState = state;
    renderSeats(state);
    renderCenter(state);
    renderAnnouncements(state);
    updateGunAim(state);
    startTurnTimer(state);
    maybeRunBots(state);
    maybeShowAmmoReveal(state);
    maybeShowRoundPopup(state);
    maybeShowKingPopup(state);
    const ended = state.phase === "MATCH_ENDED" ||
                  state.phase === "GAME_ENDED";
    lastPhase = state.phase;
    return ended;
  }

  /* ------------------------------------------------------------------
   * Paced bot loop (single-player mode): one bridge call = one bot
   * action, with a visible pause, seat flash, sound and toast between
   * actions.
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

  async function nextMatch(quiet) {
    const res = await callGame("prepare_next_match");
    if (!res) return;
    if (res.ok) {
      render(res.state);
      return;
    }
    // clients receive "not allowed" from the auto-continue countdown:
    // the host starts the next round and the broadcast updates everyone
    if (!quiet) UI.toast(ERROR_TEXT[res.code] || res.error, "error");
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
    const king = $("#king-overlay");
    if (king) king.classList.add("hidden");
    const banner = $("#ammo-reveal");
    if (banner) banner.classList.add("hidden");
    stopRoundCountdown();
    roundPopupShownFor = null;
    kingShown = false;
    lastRevealKey = null;
    UI.showPage("main-menu");
    render({
      phase: "LOBBY", players: [], turn_seat: null, target_seat: null,
      starter_seat: null, winner_seat: null, magazine: null, events: [],
    });
  }

  /* ------------------------------------------------------------------
   * Announcement board burger menu (design request): collapsed = only
   * the newest message; open = full history.
   * ------------------------------------------------------------------ */
  function bindAnnounceToggle() {
    const toggle = $("#announce-toggle");
    const panel = $("#announce-panel");
    if (!toggle || !panel) return;
    toggle.addEventListener("click", () => panel.classList.toggle("collapsed"));
  }

  /* ------------------------------------------------------------------
   * Exit mini-menu (design request): clicking "خروج از بازی" opens a
   * small dialog instead of leaving instantly. Options: keep playing,
   * back to the main menu, or quit the whole app. Escape resumes.
   * ------------------------------------------------------------------ */
  function openExitMenu() {
    const overlay = $("#exit-menu-overlay");
    if (!overlay) { leaveGame(); return; } // markup missing: old behavior
    if (window.SFX) SFX.play("open");
    overlay.classList.remove("hidden");
  }

  function closeExitMenu() {
    const overlay = $("#exit-menu-overlay");
    if (!overlay) return;
    overlay.classList.add("hidden");
  }

  async function quitApp() {
    if (bridgeReady()) {
      try {
        await window.pywebview.api.quit_app();
        return;
      } catch (err) {
        /* fall through to the browser fallback */
      }
    }
    window.close();
  }

  function bindExitMenu() {
    const overlay = $("#exit-menu-overlay");
    if (!overlay) return;
    $("#btn-exit-resume").addEventListener("click", () => {
      if (window.SFX) SFX.play("close");
      closeExitMenu();
    });
    $("#btn-exit-menu").addEventListener("click", () => {
      closeExitMenu();
      leaveGame();
    });
    $("#btn-exit-app").addEventListener("click", quitApp);
    // click on the dark backdrop also resumes the game
    overlay.addEventListener("click", (ev) => {
      if (ev.target === overlay) closeExitMenu();
    });
    // Escape closes the mini-menu
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && !overlay.classList.contains("hidden")) {
        closeExitMenu();
      }
    });
  }

  function bindGamePage() {
    if (!$("#page-game")) return;
    // exit button opens the mini-menu instead of leaving directly
    $("#btn-leave-game").addEventListener("click", openExitMenu);
    $("#btn-next-match").addEventListener("click", () => nextMatch(false));
    $("#btn-winner-menu").addEventListener("click", leaveGame);
    // golden king popup: admin restart (full game reset) + back to menu
    $("#btn-king-restart").addEventListener("click", () => nextMatch(false));
    $("#btn-king-menu").addEventListener("click", leaveGame);
    bindAnnounceToggle();
    bindExitMenu();
  }

  /* ------------------------------------------------------------------
   * Bootstrap
   * ------------------------------------------------------------------ */
  function init() {
    bindTestRoom();
    bindGamePage();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  return { render, refresh };
})();
