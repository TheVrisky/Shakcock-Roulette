/* items.js — stage 7: inventory, private magnifier info and the shop.
 *
 * The Python catalog is the source of truth, but a small fallback keeps the
 * UI usable before the bridge finishes loading (or in a plain browser). */
"use strict";

const Items = (function () {
  const $ = (sel) => document.querySelector(sel);

  const FALLBACK = {
    LOOP: {
      id: "LOOP", name: "لوپ", icon: "↻",
      description: "نوبت را پس از شلیک بعدی به شما برمی‌گرداند.",
    },
    MAGNIFIER: {
      id: "MAGNIFIER", name: "ذره‌بین", icon: "🔍",
      description: "دو پوکه بعدی خشاب را فقط به شما نشان می‌دهد.",
    },
    BEER: {
      id: "BEER", name: "بیر", icon: "🍺",
      description: "پوکه فعلی را بدون شلیک بیرون می‌اندازد.",
    },
    CIGARETTES: {
      id: "CIGARETTES", name: "سیگار سلامتی", icon: "🚬",
      description: "یک قلب سلامتی بازمی‌گرداند (تا سقف قلب‌ها).",
    },
    KNIFE: {
      id: "KNIFE", name: "چاقو", icon: "🔪",
      description: "لوله را می‌بُرد؛ شلیک بعدی ۲ آسیب می‌زند.",
    },
    PILLS: {
      id: "PILLS", name: "قرص", icon: "💊",
      description: "۵۰٪ دو قلب درمان، ۵۰٪ یک قلب آسیب.",
    },
  };

  const catalog = Object.assign({}, FALLBACK);
  let privateTimer = null;

  function bridgeReady() {
    return typeof window.pywebview !== "undefined" && window.pywebview.api;
  }

  async function init() {
    if (!bridgeReady()) return;
    try {
      const res = await window.pywebview.api.get_item_catalog();
      if (res && res.ok && Array.isArray(res.items)) {
        for (const item of res.items) {
          if (item && item.id) catalog[item.id] = item;
        }
      }
    } catch (err) {
      /* keep the fallback catalog */
    }
  }

  function def(itemId) {
    return catalog[itemId] || {
      id: itemId, name: itemId || "آیتم", icon: "?",
      description: "",
    };
  }

  function playerBySeat(state, seat) {
    return (state.players || []).find((p) => p.seat === seat) || null;
  }

  function ownerSeat(state, viewerSeat) {
    return viewerSeat != null ? viewerSeat : state.turn_seat;
  }

  /* ------------------------------------------------------------------
   * Inventory bar
   * ------------------------------------------------------------------ */
  function renderInventory(state, viewerSeat, opts) {
    const panel = $("#inventory-panel");
    if (!panel) return;
    opts = opts || {};
    // Stage 10: spectators have no inventory of their own — hide it.
    if (opts.hidden || !state || state.phase !== "PLAYING") {
      panel.classList.add("hidden");
      return;
    }
    const seat = ownerSeat(state, viewerSeat);
    const player = playerBySeat(state, seat);
    if (!player) {
      panel.classList.add("hidden");
      return;
    }
    panel.classList.remove("hidden");

    const max = state.max_inventory || 8;
    const title = $("#inventory-title");
    if (title) {
      const who = viewerSeat != null ? "شما" : player.name;
      title.textContent = "کیف آیتم — " + who + " (" +
        (player.inventory || []).length + "/" + max + ")";
    }

    const hint = $("#inventory-hint");
    if (hint) {
      const effects = [];
      if (player.sawed_off) effects.push("🔪 شلیک بعدی ۲ آسیب");
      if (player.loop_active) effects.push("↻ نوبت بعد از شلیک می‌ماند");
      if (effects.length) {
        hint.textContent = effects.join(" • ");
        hint.classList.add("has-effect");
      } else {
        hint.textContent = opts.readOnly
          ? "حالت تماشاگر — فقط مشاهده"
          : opts.canUse
            ? "برای استفاده روی آیتم کلیک کنید"
            : "نوبت شما نیست";
        hint.classList.remove("has-effect");
      }
    }

    const slots = $("#inventory-slots");
    if (!slots) return;
    slots.innerHTML = "";
    const inventory = player.inventory || [];
    if (!inventory.length) {
      const empty = document.createElement("span");
      empty.className = "inventory-empty";
      empty.textContent = "انبار خالی است — از فروشگاه بین دست‌ها آیتم بگیرید.";
      slots.appendChild(empty);
      return;
    }

    inventory.forEach((itemId, index) => {
      const info = def(itemId);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "item-btn item-" + String(info.id || itemId).toLowerCase();
      btn.title = info.description || info.name;
      btn.disabled = !opts.canUse;
      btn.dataset.itemId = itemId;
      btn.dataset.slot = String(index);

      const icon = document.createElement("span");
      icon.className = "item-icon";
      icon.textContent = info.icon || "?";
      const name = document.createElement("span");
      name.className = "item-name";
      name.textContent = info.name || itemId;
      btn.appendChild(icon);
      btn.appendChild(name);
      btn.addEventListener("click", () => {
        btn.classList.add("item-used");
        setTimeout(() => btn.classList.remove("item-used"), 450);
        if (opts.onUse) opts.onUse(itemId);
      });
      slots.appendChild(btn);
    });
  }

  /* ------------------------------------------------------------------
   * Private magnifier panel
   * ------------------------------------------------------------------ */
  function showPrivate(info) {
    const panel = $("#private-info");
    if (!panel) return;
    const shells = info && Array.isArray(info.shells) ? info.shells : [];
    if (!shells.length) return;
    const labels = shells.map((s) => (s === "LIVE" ? "واقعی" : "مشقی"));
    panel.innerHTML = "";
    const label = document.createElement("span");
    label.className = "private-label";
    label.textContent = shells.length === 1
      ? "🔍 پوکه بعدی:"
      : "🔍 دو پوکه بعدی:";
    panel.appendChild(label);
    labels.forEach((text) => {
      const chip = document.createElement("span");
      chip.className = "private-shell " +
        (text === "واقعی" ? "shell-live" : "shell-blank");
      chip.textContent = text;
      panel.appendChild(chip);
    });
    panel.classList.remove("hidden");
    if (privateTimer) clearTimeout(privateTimer);
    privateTimer = setTimeout(() => panel.classList.add("hidden"), 6500);
  }

  function hidePrivate() {
    const panel = $("#private-info");
    if (panel) panel.classList.add("hidden");
    if (privateTimer) {
      clearTimeout(privateTimer);
      privateTimer = null;
    }
  }

  /* ------------------------------------------------------------------
   * Between-hand shop
   * ------------------------------------------------------------------ */
  function renderShop(state, viewerSeat, role, handlers) {
    const overlay = $("#shop-overlay");
    if (!overlay) return;
    handlers = handlers || {};
    if (!state || state.phase !== "SHOP" || !state.shop) {
      overlay.classList.add("hidden");
      return;
    }
    overlay.classList.remove("hidden");

    const entries = state.shop;
    const seats = Object.keys(entries).map((s) => parseInt(s, 10))
      .sort((a, b) => a - b);
    const pickedCount = seats.filter(
      (seat) => entries[seat] && entries[seat].picked != null).length;
    const allPicked = seats.length > 0 && pickedCount === seats.length;

    const spectator = role === "spectator";
    const subtitle = $("#shop-subtitle");
    if (subtitle) {
      if (spectator) {
        subtitle.textContent = "حالت تماشاگر — فروشگاه فقط خواندنی است.";
      } else if (role === "client") {
        subtitle.textContent = allPicked
          ? "همه انتخاب کردند؛ در انتظار شروع مسابقه توسط میزبان…"
          : "آیتم خود را انتخاب کنید؛ بقیه بازیکنان هم انتخاب می‌کنند.";
      } else if (allPicked) {
        subtitle.textContent = "همه انتخاب کردند — مسابقه بعدی آماده است.";
      } else {
        subtitle.textContent = "هر بازیکن یک آیتم برای دست بعد انتخاب می‌کند (" +
          pickedCount + "/" + seats.length + ").";
      }
    }

    const list = $("#shop-players");
    if (!list) return;
    list.innerHTML = "";

    seats.forEach((seat) => {
      const player = playerBySeat(state, seat);
      const entry = entries[seat] || {};
      const picked = entry.picked;
      const isViewer = !spectator && viewerSeat != null && seat === viewerSeat;
      const canPick = !spectator && picked == null &&
        (viewerSeat == null || isViewer);
      const isBot = role === "test" && seat !== 1;

      const card = document.createElement("div");
      card.className = "shop-card shop-card-in" +
        (isViewer ? " shop-card-mine" : "") +
        (picked != null ? " shop-card-done" : "");
      card.style.animationDelay = (seats.indexOf(seat) * 40) + "ms";

      const head = document.createElement("div");
      head.className = "shop-card-head";
      const name = document.createElement("span");
      name.className = "shop-card-name";
      name.textContent = (isViewer ? "شما — " : "") +
        (player ? player.name : "جایگاه " + seat);
      const status = document.createElement("span");
      status.className = "shop-card-status";
      if (picked == null) {
        status.textContent = isBot ? "انتخاب خودکار…" :
          canPick ? "نوبت انتخاب" : "در انتظار…";
      } else if (picked === "__SKIP__") {
        status.textContent = "رد شد";
      } else {
        const info = def(picked);
        status.textContent = "✓ " + (info.icon || "") + " " + info.name;
      }
      head.appendChild(name);
      head.appendChild(status);
      card.appendChild(head);

      const offer = document.createElement("div");
      offer.className = "shop-offer";
      (entry.offer || []).forEach((itemId) => {
        const info = def(itemId);
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "offer-btn" +
          (picked === itemId ? " offer-picked" : "");
        btn.title = info.description || info.name;
        btn.disabled = !canPick;
        const icon = document.createElement("span");
        icon.className = "offer-icon";
        icon.textContent = info.icon || "?";
        const text = document.createElement("span");
        text.className = "offer-name";
        text.textContent = info.name || itemId;
        btn.appendChild(icon);
        btn.appendChild(text);
        btn.addEventListener("click", () => {
          if (handlers.onPick) handlers.onPick(seat, itemId);
        });
        offer.appendChild(btn);
      });

      if (canPick) {
        const skip = document.createElement("button");
        skip.type = "button";
        skip.className = "offer-skip";
        skip.textContent = "رد کردن";
        skip.addEventListener("click", () => {
          if (handlers.onPick) handlers.onPick(seat, null);
        });
        offer.appendChild(skip);
      }
      card.appendChild(offer);
      list.appendChild(card);
    });

    const finish = $("#btn-shop-finish");
    if (finish) {
      finish.disabled = spectator || role === "client" || !allPicked;
      finish.textContent = spectator
        ? "فقط تماشا"
        : role === "client"
          ? "در انتظار میزبان…"
          : "شروع مسابقه بعدی";
    }
  }

  function hideShop() {
    const overlay = $("#shop-overlay");
    if (overlay) overlay.classList.add("hidden");
  }

  function hideAll() {
    const panel = $("#inventory-panel");
    if (panel) panel.classList.add("hidden");
    hidePrivate();
    hideShop();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  return {
    init,
    def,
    renderInventory,
    renderShop,
    showPrivate,
    hidePrivate,
    hideShop,
    hideAll,
  };
})();

window.Items = Items;
