/**
 * Путь: Бесконечная RPG 4.0
 * Главный модуль клиентского приложения и координатор интерфейса.
 */

import {
    CONFIG,
    isPreviewMode,
    isValidTheme,
    normalizeFontSize
} from "./config.js";

import {
    initializeTelegram,
    setBackHandler,
    syncTelegramColors,
    haptic
} from "./telegram.js";

import {
    initializeAuth,
    activateInvite,
    getAuthState,
    canPlay,
    isAdmin,
    getPlayerName,
    getPlayerInitial
} from "./auth.js";

import { initializeStories } from "./stories.js";
import { initializeStoryCreation } from "./story-creation.js";

const state = {
    page: "home",
    folder: "active",
    initialized: false,
    connecting: false,
    access: false
};

const pages = new Map();

export function showToast(message, type = "info", duration = null) {
    const container = document.getElementById("toast-container");
    if (!container) return;

    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;
    toast.setAttribute("role", type === "error" ? "alert" : "status");
    toast.textContent = String(message).slice(0, 500);

    while (container.children.length >= CONFIG.limits.maximumToasts) {
        container.firstElementChild?.remove();
    }

    container.append(toast);

    const time = duration || CONFIG.limits.toastDuration;
    setTimeout(() => {
        toast.remove();
    }, time);
}

export function applyTheme(theme) {
    if (!isValidTheme(theme)) return;

    document.documentElement.dataset.theme = theme;

    document.querySelectorAll(".theme-option").forEach((btn) => {
        const isSelected = btn.dataset.selectTheme === theme;
        btn.classList.toggle("selected", isSelected);
        btn.setAttribute("aria-pressed", isSelected ? "true" : "false");
    });

    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) {
        metaTheme.setAttribute("content", theme === "light" ? "#f4f5fa" : "#090a10");
    }

    syncTelegramColors();
}

export function applyAppearance(settings = {}) {
    if (settings.theme) {
        applyTheme(settings.theme);
    }

    if (settings.font_size) {
        const size = normalizeFontSize(settings.font_size);
        document.documentElement.style.setProperty("--game-font-size", `${size}px`);

        const fontInput = document.getElementById("font-size");
        const fontValue = document.getElementById("font-size-value");
        if (fontInput) fontInput.value = size;
        if (fontValue) fontValue.textContent = `${size} px`;
    }

    if (typeof settings.animations === "boolean") {
        document.documentElement.dataset.animations = settings.animations ? "true" : "false";
        const animToggle = document.getElementById("animations-toggle");
        if (animToggle) animToggle.checked = settings.animations;
    }
}

export function getCurrentPage() {
    return state.page;
}

export function getCurrentFolder() {
    return state.folder;
}

export function navigate(targetPage) {
    const pageName = pages.has(targetPage) ? targetPage : "home";

    if (pageName === "admin" && !isAdmin()) {
        showToast("Раздел доступен только администраторам", "error");
        navigate("home");
        return;
    }

    if (pageName === "chat" && !document.documentElement.dataset.activeStory) {
        navigate("stories");
        return;
    }

    const previousPage = state.page;
    state.page = pageName;

    pages.forEach((section, name) => {
        section.hidden = name !== pageName;
    });

    document.querySelectorAll("[data-nav]").forEach((link) => {
        const isActive = link.dataset.nav === pageName;
        link.classList.toggle("active", isActive);
        if (isActive) {
            link.setAttribute("aria-current", "page");
        } else {
            link.removeAttribute("aria-current");
        }
    });

    const heading = document.getElementById("page-heading");
    if (heading) {
        const titles = {
            home: "Главная",
            create: "Новая история",
            stories: "Мои истории",
            chat: "История",
            profile: "Профиль",
            achievements: "Достижения",
            settings: "Настройки",
            admin: "Администрирование"
        };
        heading.textContent = titles[pageName] || "Путь RPG";
    }

    if (window.location.hash !== `#${pageName}`) {
        window.location.hash = pageName;
    }

    window.scrollTo({ top: 0, behavior: "instant" });

    document.dispatchEvent(
        new CustomEvent("rpg:page", {
            detail: { page: pageName, previous: previousPage }
        })
    );
}

function handleHashChange() {
    const rawHash = window.location.hash.replace(/^#/, "").trim();
    if (rawHash && pages.has(rawHash)) {
        if (rawHash !== state.page) {
            navigate(rawHash);
        }
    } else if (!rawHash) {
        navigate("home");
    }
}

function initializeNavigation() {
    document.querySelectorAll("section[data-page]").forEach((sec) => {
        pages.set(sec.dataset.page, sec);
    });

    window.addEventListener("hashchange", handleHashChange);

    document.querySelectorAll(".genre-card[data-genre]").forEach((card) => {
        card.addEventListener("click", () => {
            const genre = card.dataset.genre;
            const select = document.getElementById("story-genre");
            if (select && genre) {
                select.value = genre;
            }
            navigate("create");
        });
    });

    document.querySelectorAll(".folder-tab[data-folder]").forEach((tab) => {
        tab.addEventListener("click", () => {
            document.querySelectorAll(".folder-tab").forEach((t) => {
                t.classList.remove("active");
                t.setAttribute("aria-pressed", "false");
            });
            tab.classList.add("active");
            tab.setAttribute("aria-pressed", "true");
            state.folder = tab.dataset.folder;

            document.dispatchEvent(
                new CustomEvent("rpg:folder", {
                    detail: { folder: state.folder }
                })
            );
        });
    });

    document.querySelectorAll("[data-select-theme]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const theme = btn.dataset.selectTheme;
            applyTheme(theme);
            haptic("selection");
        });
    });

    const fontInput = document.getElementById("font-size");
    if (fontInput) {
        fontInput.addEventListener("input", (e) => {
            const size = normalizeFontSize(e.target.value);
            document.documentElement.style.setProperty("--game-font-size", `${size}px`);
            const fontValue = document.getElementById("font-size-value");
            if (fontValue) fontValue.textContent = `${size} px`;
        });
    }

    const animToggle = document.getElementById("animations-toggle");
    if (animToggle) {
        animToggle.addEventListener("change", (e) => {
            document.documentElement.dataset.animations = e.target.checked ? "true" : "false";
        });
    }

    setBackHandler(() => {
        if (state.page !== "home") {
            navigate("home");
        }
    });
}

function updateAccountDisplay(auth) {
    const headerAvatar = document.getElementById("header-avatar");
    const headerName = document.getElementById("header-name");
    const profileAvatar = document.getElementById("profile-avatar");
    const profileName = document.getElementById("profile-name");
    const profileUsername = document.getElementById("profile-username");
    const adminNav = document.getElementById("admin-nav");
    const profileAdminLink = document.getElementById("profile-admin-link");
    const connLabel = document.getElementById("connection-label");
    const connStatus = document.getElementById("connection-status");

    const name = getPlayerName();
    const initial = getPlayerInitial();

    if (headerAvatar) headerAvatar.textContent = initial;
    if (headerName) headerName.textContent = name;
    if (profileAvatar) profileAvatar.textContent = initial;
    if (profileName) profileName.textContent = name;

    if (profileUsername) {
        profileUsername.textContent = auth.profile?.username
            ? `@${auth.profile.username}`
            : "Игрок";
    }

    const showAdmin = Boolean(auth.administrator);
    if (adminNav) adminNav.hidden = !showAdmin;
    if (profileAdminLink) profileAdminLink.hidden = !showAdmin;

    if (connLabel) {
        connLabel.textContent = auth.preview
            ? "Режим предпросмотра"
            : auth.authenticated
            ? "Подключено"
            : "Не авторизован";
    }

    if (connStatus) {
        connStatus.classList.remove("online", "offline");
        connStatus.classList.add(auth.authenticated || auth.preview ? "online" : "offline");
    }
}

export async function connect() {
    const appShell = document.getElementById("app");

    if (isPreviewMode()) {
        state.access = true;
        if (appShell) appShell.hidden = false;
        updateAccountDisplay({ preview: true });
        handleHashChange();
        return;
    }

    try {
        const auth = await initializeAuth();
        if (appShell) appShell.hidden = false;
        updateAccountDisplay(auth);

        if (auth.settings) {
            applyAppearance(auth.settings);
        }

        handleHashChange();

        document.dispatchEvent(
            new CustomEvent("rpg:authenticated", { detail: auth })
        );
    } catch (error) {
        showToast(error.message || "Ошибка подключения", "error");
    } finally {
        document.dispatchEvent(
            new CustomEvent("rpg:ready", { detail: getAuthState() })
        );
    }
}

async function launch() {
    if (state.initialized) return;
    state.initialized = true;

    initializeTelegram();
    initializeNavigation();
    initializeStoryCreation();
    initializeStories();

    await connect();
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", launch, { once: true });
} else {
    launch();
}
