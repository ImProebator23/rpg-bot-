import { config } from "./config.js";
import { auth, isPreviewMode } from "./auth.js";
import { api } from "./api.js";

class App {
  constructor() {
    this.currentPage = "home";
    this.pages = {};
    this.navButtons = {};
    this.toastContainer = null;
  }

  async init() {
    try {
      this.cacheDomElements();
      this.bindEvents();
      this.initTheme();

      await auth.init();

      if (isPreviewMode()) {
        this.renderPreviewBadge();
      }

      this.updateAdminVisibility();
      this.navigateTo("home");

      console.info("Путь 4.0 SPA клиент инициализирован");
    } catch (err) {
      console.error("Ошибка при инициализации приложения:", err);
      this.showToast("Ошибка запуска приложения: " + err.message, "error");
    }
  }

  cacheDomElements() {
    this.toastContainer = document.getElementById("toast-container");

    const pageNames = ["home", "chat", "profile", "achievements", "settings", "admin"];
    for (const name of pageNames) {
      const el = document.getElementById(`page-${name}`);
      if (el) {
        this.pages[name] = el;
      }
    }

    const navNames = ["home", "chat", "profile", "achievements", "settings", "admin"];
    for (const name of navNames) {
      const el = name === "admin"
        ? document.getElementById("admin-nav")
        : document.getElementById(`nav-${name}`);
      if (el) {
        this.navButtons[name] = el;
      }
    }
  }

  bindEvents() {
    for (const [pageName, btn] of Object.entries(this.navButtons)) {
      btn.addEventListener("click", () => {
        this.navigateTo(pageName);
      });
    }

    const themeSelect = document.getElementById("setting-theme");
    if (themeSelect) {
      themeSelect.addEventListener("change", (e) => {
        this.setTheme(e.target.value);
      });
    }

    const fontSelect = document.getElementById("setting-font");
    if (fontSelect) {
      fontSelect.addEventListener("change", (e) => {
        this.setFont(e.target.value);
      });
    }

    const genreCards = document.querySelectorAll(".genre-card");
    for (const card of genreCards) {
      card.addEventListener("click", () => {
        const genre = card.getAttribute("data-genre");
        const select = document.getElementById("story-genre");
        if (select && genre) {
          select.value = genre;
          const formCard = document.querySelector(".form-card");
          if (formCard) {
            formCard.scrollIntoView({ behavior: "smooth" });
          }
        }
      });
    }

    const newStoryForm = document.getElementById("new-story-form");
    if (newStoryForm) {
      newStoryForm.addEventListener("submit", (e) => {
        e.preventDefault();
        this.startStoryFromForm(newStoryForm);
      });
    }

    const copyInviteBtn = document.getElementById("btn-copy-invite");
    if (copyInviteBtn) {
      copyInviteBtn.addEventListener("click", () => {
        const codeInput = document.getElementById("invite-code");
        if (codeInput && navigator.clipboard) {
          navigator.clipboard.writeText(codeInput.value)
            .then(() => this.showToast("Код скопирован!", "success"))
            .catch(() => this.showToast("Не удалось скопировать код", "error"));
        }
      });
    }
  }

  navigateTo(pageName) {
    if (!this.pages[pageName]) {
      return;
    }

    for (const [name, el] of Object.entries(this.pages)) {
      if (name === pageName) {
        el.classList.add("active");
      } else {
        el.classList.remove("active");
      }
    }

    for (const [name, btn] of Object.entries(this.navButtons)) {
      if (name === pageName) {
        btn.classList.add("active");
      } else {
        btn.classList.remove("active");
      }
    }

    this.currentPage = pageName;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  setTheme(themeName) {
    if (config.themes.includes(themeName)) {
      document.body.setAttribute("data-theme", themeName);
      localStorage.setItem("rpg_theme", themeName);
    }
  }

  setFont(fontName) {
    if (config.fonts.includes(fontName)) {
      document.body.setAttribute("data-font", fontName);
      localStorage.setItem("rpg_font", fontName);
    }
  }

  initTheme() {
    const savedTheme = localStorage.getItem("rpg_theme") || config.defaultTheme;
    const savedFont = localStorage.getItem("rpg_font") || config.defaultFont;
    this.setTheme(savedTheme);
    this.setFont(savedFont);

    const themeSelect = document.getElementById("setting-theme");
    if (themeSelect) {
      themeSelect.value = savedTheme;
    }
    const fontSelect = document.getElementById("setting-font");
    if (fontSelect) {
      fontSelect.value = savedFont;
    }
  }

  updateAdminVisibility() {
    const adminNav = document.getElementById("admin-nav");
    if (!adminNav) return;

    if (auth.isAdmin()) {
      adminNav.removeAttribute("hidden");
    } else {
      adminNav.setAttribute("hidden", "");
    }
  }

  renderPreviewBadge() {
    const headerStatus = document.querySelector(".header-status");
    if (!headerStatus) return;

    const badge = document.createElement("span");
    badge.className = "preview-mode-badge";
    badge.textContent = "Демо-режим";
    headerStatus.appendChild(badge);
  }

  startStoryFromForm(form) {
    const formData = new FormData(form);
    const storyParams = {
      genre: formData.get("genre"),
      difficulty: formData.get("difficulty"),
      length: formData.get("length"),
      perspective: formData.get("perspective"),
      style: formData.get("style"),
      description: formData.get("description"),
      action: formData.get("action")
    };

    this.showToast("Создаём мир...", "info");
    this.navigateTo("chat");
  }

  showToast(message, type = "info") {
    if (!this.toastContainer) return;

    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;
    toast.textContent = String(message);

    this.toastContainer.appendChild(toast);

    setTimeout(() => {
      toast.classList.add("toast-fadeout");
      setTimeout(() => {
        if (toast.parentNode) {
          toast.parentNode.removeChild(toast);
        }
      }, 300);
    }, 3000);
  }
}

export const app = new App();

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => app.init());
} else {
  app.init();
}
