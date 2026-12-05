/* game.js — game table UI, seats, announcements, two-click shooting */
"use strict";

const Game = (function () {
  const $ = (sel, root) => (root || document).querySelector(sel);

  /* Stage 9: avatar id -> emoji glyph (offline fallback for the table). */
  const AVATAR_GLYPHS = {
    fox: "🦊", owl: "🦉", cat: "🐱", robot: "🤖",
    ghost: "👻", skull: "💀", clown: "🤡", diamond: "💎",
  };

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
    UNKNOWN_ITEM: "این آیتم وجود ندارد",
    ITEM_NOT_OWNED: "این آیتم در انبار شما نیست",
    FULL_HEALTH: "قلب‌های شما پر است",
    ALREADY_SAWED: "لوله قبلاً بُریده شده است",
    LOOP_ACTIVE: "لوپ از قبل فعال است",
    NO_MAGAZINE: "خشابی وجود ندارد",
    NO_SHOP: "فروشگاه باز نیست",
    ALREADY_PICKED: "قبلاً انتخاب کرده‌اید",
    ITEM_NOT_OFFERED: "این آیتم در پیشنهاد فروشگاه نیست",
    INVENTORY_FULL: "انبار شما پر است",
    SHOP_INCOMPLETE: "هنوز همه بازیکنان انتخاب نکرده‌اند",
  };

  /* Event kind -> announcement board styling */
  const EVENT_CLASS = {
    MATCH_STARTED: "ev-good",
    MATCH_RESTARTED: "ev-good",
    MATCH_FINISHED: "ev-good",
    SHELL_LIVE: "ev-bad",
    PLAYER_DIED: "ev-bad",
    PLAYER_REVIVED: "ev-good",
    PLAYER_DISCONNECTED: "ev-bad",
    TURN_CHANGED: "ev-warn",
    TARGET_SELECTED: "ev-warn",
    MAGNIFIER_USED: "ev-warn",
    BEER_USED: "ev-warn",
    CIGARETTES_USED: "ev-good",
    KNIFE_USED: "ev-warn",
    LOOP_USED: "ev-warn",
    PILLS_USED: "ev-warn",
    SHOP_OPENED: "ev-good",
    SHOP_PICKED: "ev-good",
    SHOP_SKIPPED: "ev-warn",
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

  /* Stage 7: who is "me"?
   * - local hotseat: null -> follow state.turn_seat (pass the device)
   * - test room:    1    -> the human seat
   * - host/client:  the network seat assigned by the server */
  let viewerSeat = null;
  let role = "local"; // local | test | host | client | spectator

  function isSpectator() {
    return role === "spectator";
  }

  function setViewerSeat(seat) {
    viewerSeat = (seat === null || seat === undefined) ? null : Number(seat);
  }

  function setRole(nextRole) {
    role = nextRole || "local";
  }

  function setTestMode(on) {
    testMode = !!on;
    if (on) {
      humanSeat = 1;
      viewerSeat = 1;
      role = "test";
    } else if (role === "test") {
      viewerSeat = null;
      role = "local";
    }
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

      const avatarGlyph = AVATAR_GLYPHS[player.avatar];
      if (avatarGlyph) {
        const avatar = document.createElement("div");
        avatar.className = "seat-avatar";
        avatar.textContent = avatarGlyph;
        avatar.title = "آواتار " + player.name;
        card.appendChild(avatar);
      }
      card.appendChild(name);
      card.appendChild(hearts);
      if (Number(player.lives) > 0) {
        const lives = document.createElement("div");
        lives.className = "seat-lives";
        lives.textContent = "✚ " + player.lives;
        lives.title = "جان‌های اضافه";
        card.appendChild(lives);
      }
      card.appendChild(tag);
      seat.appendChild(card);

      if (isSpectator()) seat.classList.add("read-only");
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
    } else if (state.phase === "SHOP") {
      phaseLabel.textContent = "فروشگاه بین دست‌ها";
      turnLabel.textContent = "یک آیتم برای دست بعد انتخاب کنید";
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
    // Only the authoritative side runs the turn clock: the host (or a
    // local/test game) ends turns. Clients and spectators just observe the
    // broadcast, otherwise every client would race to force the turn.
    if (role === "client" || role === "spectator") return;
    if (testMode && state.turn_seat !== humanSeat) return; // bot thinking
    timerDeadline = Date.now() + seconds * 1000;

    const tick = () => {
      const left = Math.max(0, Math.ceil((timerDeadline - Date.now()) / 1000));
      el.hidden = false;
      el.textContent = "⏱ " + left + " ثانیه";
      el.classList.toggle("turn-timer-low", left <= 5);
      // stage 11: one warning beep at the 5-second mark
      if (left === 5 && window.SFX) SFX.play("warning");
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
    updateGunAim(state);
    startTurnTimer(state);

    // stage 10: spectators only observe
    const badge = $("#spectator-badge");
    if (badge) badge.classList.toggle("hidden", !isSpectator());

    // stage 7: inventory (own seat in network/test, current turn in hotseat)
    if (window.Items) {
      const invSeat = viewerSeat != null ? viewerSeat : state.turn_seat;
      const canUse = !isSpectator() && state.phase === "PLAYING" &&
        state.turn_seat === invSeat &&
        !(testMode && (botLoopRunning || state.turn_seat !== humanSeat));
      Items.renderInventory(state, viewerSeat, {
        canUse: canUse,
        hidden: isSpectator(),
        readOnly: isSpectator(),
        onUse: useItem,
      });
      Items.renderShop(state, viewerSeat, role, {
        onPick: shopPick,
        onFinish: finishShop,
      });
    }

    maybeRunBots(state);
    const ended = state.phase === "MATCH_ENDED";
    // victory sound exactly once per phase transition
    if (ended && lastPhase !== "MATCH_ENDED" && window.SFX) SFX.play("win");
    // stage 11: drive the background music scene from the game phase
    if (window.Music) {
      if (state.phase === "PLAYING") Music.play("game");
      else if (state.phase === "SHOP") Music.play("shop");
      else if (state.phase === "MATCH_ENDED") Music.play("victory");
      else if (state.phase === "LOBBY") Music.play("lobby");
    }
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
    // only the host / local player may start the next match or the shop
    const canAdvance = role !== "client" && role !== "spectator";
    const nextBtn = $("#btn-next-match");
    const shopBtn = $("#btn-open-shop");
    if (nextBtn) nextBtn.style.display = canAdvance ? "" : "none";
    if (shopBtn) shopBtn.style.display = canAdvance ? "" : "none";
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
    // stage 7: a bot may use one item before its shot
    if (res.item) {
      const info = window.Items ? Items.def(res.item) : { name: res.item };
      UI.toast(res.shooter + " از «" + info.name + "» استفاده کرد", "info");
      if (window.SFX) SFX.play("item");
    }
    if (!res.shell) {
      // item-only action (e.g. a pill ended the match)
      render(res.state);
      if (gen !== botGen) return;
      if (res.bots_pending) {
        setTimeout(() => botStepOnce(gen), BOT_STEP_DELAY);
      } else {
        botLoopRunning = false;
      }
      return;
    }
    // show exactly what this one bot did
    if (res.shell === "LIVE") {
      flashSeat(res.target_seat, "hit-live", 900);
      if (window.SFX) SFX.play(res.target_died ? "death" : "shot");
      const dmg = res.damage || 1;
      const hurt = dmg > 1 ? dmg + " قلب" : "یک قلب";
      UI.toast(
        res.shooter + " به " + res.target + " شلیک کرد — " +
        (res.target_died ? res.target + " حذف شد!"
                         : res.target + " " + hurt + " از دست داد"),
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

  function flashClass(el, cls, ms) {
    if (!el) return;
    el.classList.add(cls);
    setTimeout(() => el.classList.remove(cls), ms || 700);
  }

  async function onSeatClick(player) {
    if (isSpectator()) return; // read-only: never send an action
    const state = lastState;
    if (!state || state.phase !== "PLAYING") return;
    const shooterSeat = state.turn_seat;
    if (player.status !== "ALIVE") return;
    // in network play only the seat owner may act
    if (viewerSeat != null && shooterSeat !== viewerSeat) return;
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
        const dmg = result.damage || 1;
        const hurt = dmg > 1 ? dmg + " قلب" : "یک قلب";
        UI.toast(
          result.target_died
            ? "شلیک واقعی! " + (target ? target.name : "") + " حذف شد!"
            : "شلیک واقعی! " + (target ? target.name : "") + " " + hurt + " از دست داد",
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
   * Stage 7: items and the between-hand shop
   * ------------------------------------------------------------------ */
  function showItemEffect(result, state, seat) {
    const player = playerBySeat(state, seat);
    const effect = result.effect;
    if (effect === "MAGNIFIER") {
      UI.toast("ذره‌بین: دو پوکه بعدی خشاب را دیدید", "info");
    } else if (effect === "BEER") {
      const label = result.ejected === "LIVE" ? "واقعی" : "مشقی";
      UI.toast("بیر: یک فشنگ " + label +
        (result.magazine_rebuilt ? " بیرون افتاد و خشاب نو شد" : " بیرون انداخته شد"),
        "info");
    } else if (effect === "CIGARETTES") {
      UI.toast("سیگار سلامتی: " + (result.healed || 1) + " قلب بازگشت", "info");
    } else if (effect === "KNIFE") {
      UI.toast("چاقو: شلیک بعدی ۲ آسیب می‌زند", "info");
    } else if (effect === "LOOP") {
      UI.toast("لوپ: نوبت بعد از شلیک نزد " +
        (player ? player.name : "شما") + " می‌ماند", "info");
    } else if (effect === "PILLS") {
      if (result.outcome === "HEAL") {
        UI.toast("قرص: " + (result.healed || 2) + " قلب بازگشت", "info");
      } else {
        UI.toast("قرص: یک قلب از دست دادید", "error");
      }
    }
  }

  async function useItem(itemId) {
    if (isSpectator()) return;
    const state = lastState;
    if (!state || state.phase !== "PLAYING") return;
    const seat = viewerSeat != null ? viewerSeat : state.turn_seat;
    if (state.turn_seat !== seat) {
      UI.toast(ERROR_TEXT.NOT_YOUR_TURN, "error");
      return;
    }
    if (testMode && (botLoopRunning || seat !== humanSeat)) return;
    const res = await callGame("use_item", seat, itemId);
    if (!res) return;
    if (!res.ok) {
      UI.toast(ERROR_TEXT[res.code] || res.error, "error");
      if (res.state) render(res.state);
      return;
    }
    const result = res.result || {};
    if (result.private && window.Items) Items.showPrivate(result.private);
    if (window.SFX) SFX.play("item");
    // stage 11: heal / revive feedback + seat animation
    if (result.effect === "CIGARETTES" || result.outcome === "HEAL") {
      if (window.SFX) SFX.play("heal");
      flashSeat(seat, "seat-heal", 900);
    }
    if (result.revived || result.target_revived) {
      if (window.SFX) SFX.play("revive");
      flashSeat(result.target_seat != null ? result.target_seat : seat,
        "seat-heal", 1100);
    }
    if (res.state) showItemEffect(result, res.state, seat);
    render(res.state);
  }

  async function shopPick(seat, itemId) {
    if (isSpectator()) return;
    const res = await callGame("shop_pick", seat, itemId);
    if (!res) return;
    if (!res.ok) {
      UI.toast(ERROR_TEXT[res.code] || res.error, "error");
      if (res.state) render(res.state);
      return;
    }
    if (window.SFX) SFX.play("pick");
    const overlay = document.querySelector("#shop-overlay");
    if (overlay) {
      const card = overlay.querySelector('.shop-card-mine');
      if (card) flashClass(card, "shop-card-picked", 600);
    }
    render(res.state);
  }

  async function finishShop() {
    if (isSpectator()) return;
    const res = await callGame("finish_shop");
    if (!res) return;
    if (!res.ok) {
      UI.toast(ERROR_TEXT[res.code] || res.error, "error");
      return;
    }
    if (window.Items) Items.hideShop();
    render(res.state);
  }

  async function openShop() {
    if (role === "client" || isSpectator()) return;
    if (window.SFX) SFX.play("shop");
    const res = await callGame("open_shop");
    if (!res) return;
    if (!res.ok) {
      UI.toast(ERROR_TEXT[res.code] || res.error, "error");
      return;
    }
    render(res.state);
  }

  /* ------------------------------------------------------------------
   * Game page actions
   * ------------------------------------------------------------------ */
  async function refresh() {
    const res = await callGame("get_game_state");
    if (res && res.ok) render(res.state);
  }

  async function nextMatch() {
    if (isSpectator()) return;
    const res = await callGame("prepare_next_match");
    if (!res) return;
    if (res.ok) render(res.state);
    else UI.toast(ERROR_TEXT[res.code] || res.error, "error");
  }

  async function leaveGame() {
    // stop the paced bot loop and leave test mode first
    cancelBotLoop();
    setTestMode(false);
    if (window.Items) Items.hideAll();
    // network session (host server or client link): disconnect first, and
    // let network.js stop its pollers; local mode just resets the engine
    const lobby = await callGame("get_lobby");
    if (lobby && lobby.ok && lobby.role !== "local") {
      await callGame("leave_server");
      if (window.Network) Network.resetToMenu();
    } else {
      await callGame("reset_game");
    }
    setViewerSeat(null);
    setRole("local");
    const overlay = $("#winner-overlay");
    if (overlay) overlay.classList.add("hidden");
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
    $("#btn-next-match").addEventListener("click", nextMatch);
    $("#btn-winner-menu").addEventListener("click", leaveGame);
    const shopBtn = $("#btn-open-shop");
    if (shopBtn) shopBtn.addEventListener("click", openShop);
    const shopFinish = $("#btn-shop-finish");
    if (shopFinish) shopFinish.addEventListener("click", finishShop);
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

  return {
    render,
    refresh,
    setViewerSeat,
    setRole,
    setTestMode,
    useItem,
    openShop,
    showItemEffect,
  };
})();

window.Game = Game;
