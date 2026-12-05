/* ui.js — small UI helpers: page navigation, toasts, dom utilities */
"use strict";

const UI = (function () {
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.from((root || document).querySelectorAll(sel)); }

  /* ---- Page router: show one .page section, hide the rest ---- */
  function showPage(name) {
    const pages = $$("#pages .page");
    let found = false;
    for (const page of pages) {
      if (page.dataset.page === name) {
        page.classList.add("active");
        found = true;
      } else {
        page.classList.remove("active");
      }
    }
    return found;
  }

  /* ---- Toasts ---- */
  function toast(message, type, duration) {
    const container = $("#toast-container");
    if (!container) return;
    const el = document.createElement("div");
    el.className = "toast" + (type === "error" ? " toast-error" : "");
    el.textContent = message;
    container.appendChild(el);
    requestAnimationFrame(() => el.classList.add("toast-show"));
    setTimeout(() => {
      el.classList.remove("toast-show");
      setTimeout(() => el.remove(), 200);
    }, duration || 2600);
  }

  /* ---- Connection status chip ---- */
  function setConnStatus(state, label) {
    const chip = $("#conn-status");
    if (!chip) return;
    chip.dataset.state = state;
    chip.textContent = label || state;
  }

  return { $, $$, showPage, toast, setConnStatus };
})();

/* Classic scripts share global lexical bindings, but window.X is only
   defined for var/function declarations. Expose the helpers explicitly so
   feature checks like `if (window.SFX)` work in every browser. */
window.UI = UI;
