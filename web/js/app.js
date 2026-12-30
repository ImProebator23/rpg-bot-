"use strict";

import { initializeScreen } from "./screen.js";

import {
    CONFIG,
    isPreviewMode,
    isValidTheme,
    normalizeFontSize,
    getFolderTitle
} from "./config.js";

import {
    initializeTelegram,
    notifyTelegramReady,
    syncTelegramColors,
    setBackHandler,
    setHapticEnabled,
    haptic
} from "./telegram.js";

import {
    APIError,
    getErrorMessage
} from "./api.js";

import {
    initializeAuth,
    activateInvite,
    getAuthState,
    getPlayerName,
    getPlayerInitial,
    getActionLimit,
    onAuthChange,
    isAdmin,
    canPlay
} from "./auth.js";

import { initializeStories } from "./stories.js";
import { initializeStoryCreation } from "./story-creation.js";
import { initializeChat } from "./chat.js";
import { initializeChatActions } from "./chat-actions.js";
import { initializeChatBranches } from "./chat-branches.js";
import { initializeProfile } from "./profile.js";
import { initializeAchievements } from "./achievements.js";
import { initializeSettings } from "./settings.js";
import { initializeAdmin } from "./admin.js";
import { initializeExtras } from "./extras.js";
import { initializeSheet } from "./sheet.js";
import { initializeCoop } from "./coop.js";
import { initializeBunker } from "./bunker.js";
import { initializeShop } from "./shop.js";
import { initializeRealm } from "./realm.js";
import { initializeGameMap } from "./gamemap.js";
import { initializeScene } from "./scene3d.js";
import { registerOffline } from "./pwa.js";
import { punctuate } from "./punctuate.js";
import { initializeFrames } from "./frames.js";
import { initializeInstall } from "./install.js";
import { initializeStart } from "./start.js";

const root = document.documentElement;

const byId = id => document.getElementById(id);

const pages = new Map();

const state = {
    page: "home",
    folder: "active",
    initialized: false,
    connecting: false,
    access: false
};

let connectionScreen = null;
let connectionTitle = null;
let connectionMessage = null;
let connectionActions = null;
let toastId = 0;

function createElement(tag, className = "", text = "") {
    const element = document.createElement(tag);

    if (className) {
        element.className = className;
    }

    if (text) {
        element.textContent = text;
    }

    return element;
}

function setText(id, value) {
    const element = byId(id);

    if (element) {
        element.textContent = String(value ?? "");
    }
}

function setHidden(id, hidden) {
    const element = byId(id);

    if (element) {
        element.hidden = hidden;
    }
}

function initializePages() {
    document.querySelectorAll("section[data-page]").forEach(page => {
        pages.set(page.dataset.page, page);
    });

    const required = [
        "home",
        "create",
        "stories",
        "profile",
        "settings",
        "chat",
        "admin",
        "achievements"
    ];

    for (const name of required) {
        if (!pages.has(name)) {
            throw new Error("Несовместимая структура index.html.");
        }
    }
}

export function showToast(message, type = "info", duration = null) {
    const container = byId("toast-container");

    if (!container || !message) {
        return;
    }

    const allowedTypes = [
        "info",
        "success",
        "warning",
        "error",
        "achievement"
    ];

    const safeType = allowedTypes.includes(type)
        ? type
        : "info";

    const colors = {
        info: "var(--accent)",
        success: "var(--success)",
        warning: "var(--warning)",
        error: "var(--danger)",
        achievement: "var(--gold)"
    };

    const toast = createElement(
        "div",
        `toast ${safeType}`,
        String(message).slice(0, 500)
    );

    toast.dataset.toastId = String(++toastId);
    toast.style.borderLeft = `4px solid ${colors[safeType]}`;

    toast.setAttribute(
        "role",
        safeType === "error" ? "alert" : "status"
    );

    while (
        container.children.length >= CONFIG.limits.maximumToasts
    ) {
        container.firstElementChild?.remove();
    }

    container.append(toast);

    // Открытое модальное окно лежит поверх страницы: поднимаем уведомление выше него.
    if (container.showPopover) {
        container.popover = "manual";
        if (container.matches(":popover-open")) {
            container.hidePopover();
        }
        container.showPopover();
    }

    const delay = Number.isFinite(duration)
        ? Math.min(15000, Math.max(1000, duration))
        : CONFIG.limits.toastDuration;

    const timer = setTimeout(() => {
        toast.classList.add("leaving");

        setTimeout(() => {
            toast.remove();
        }, 220);
    }, delay);

    toast.addEventListener("click", () => {
        clearTimeout(timer);
        toast.remove();
    }, {
        once: true
    });
}

function setConnectionStatus(kind, message) {
    const element = byId("connection-status");

    if (element) {
        element.classList.remove(
            "online",
            "offline",
            "connecting"
        );

        if (kind) {
            element.classList.add(kind);
        }
    }

    setText("connection-label", message);
}

function createConnectionScreen() {
    connectionScreen = createElement(
        "section",
        "account-state-screen"
    );

    connectionScreen.id = "account-state-screen";
    connectionScreen.hidden = true;

    Object.assign(connectionScreen.style, {
        position: "fixed",
        inset: "0",
        zIndex: "500",
        display: "flex",
        overflowY: "auto",
        padding: "max(24px, var(--safe-top)) 18px max(24px, var(--safe-bottom))",
        background: "var(--bg)"
    });

    const card = createElement("div", "panel");

    Object.assign(card.style, {
        width: "min(100%, 440px)",
        margin: "auto",
        padding: "30px 24px",
        display: "grid",
        gap: "18px",
        textAlign: "center"
    });

    const emblem = createElement("div", "", "✦");

    Object.assign(emblem.style, {
        fontSize: "48px",
        color: "var(--gold)"
    });

    connectionTitle = createElement("h1");
    connectionTitle.style.fontSize = "26px";
    connectionTitle.tabIndex = -1;

    connectionMessage = createElement("p");
    connectionMessage.setAttribute("role", "status");

    connectionActions = createElement("div");

    Object.assign(connectionActions.style, {
        display: "grid",
        gap: "12px"
    });

    const version = createElement(
        "small",
        "muted",
        `${CONFIG.name} · ${CONFIG.version}`
    );

    card.append(
        emblem,
        connectionTitle,
        connectionMessage,
        connectionActions,
        version
    );

    connectionScreen.append(card);
    document.body.append(connectionScreen);
}

function showConnectionScreen(title, message) {
    const app = byId("app");

    if (app) {
        app.hidden = true;
    }

    connectionTitle.textContent = title;
    connectionMessage.textContent = message;
    connectionActions.replaceChildren();

    connectionScreen.hidden = false;
    connectionTitle.focus();

    state.access = false;
    setBackHandler(null);
}

function hideConnectionScreen() {
    connectionScreen.hidden = true;

    const app = byId("app");

    if (app) {
        app.hidden = false;
    }
}

function createActionButton(title, handler) {
    const button = createElement(
        "button",
        "button button-primary button-full",
        title
    );

    button.type = "button";
    button.addEventListener("click", handler);

    return button;
}

function showLoading(message = "Проверяем аккаунт…") {
    showConnectionScreen(
        "Путь: Бесконечная RPG",
        message
    );

    const spinner = createElement("span", "spinner");

    spinner.style.margin = "auto";
    spinner.setAttribute("aria-hidden", "true");

    connectionActions.append(spinner);

    setConnectionStatus(
        "connecting",
        "Подключение…"
    );
}

function showConnectionError(error) {
    let title = "Ошибка подключения";
    let message = getErrorMessage(error);

    if (error instanceof APIError) {
        if (error.code === "TELEGRAM_REQUIRED") {
            title = "Открой игру в Telegram";
        } else if (error.status === 401) {
            title = "Необходимо войти заново";
            message = "Закрой приложение и снова открой его через Telegram.";
        } else if (error.status === 403) {
            title = "Доступ ограничен";
        } else if (
            error.code === "MAINTENANCE" ||
            error.code === "MAINTENANCE_MODE"
        ) {
            title = "Технические работы";
        }
    }

    showConnectionScreen(title, message);

    connectionActions.append(
        createActionButton(
            "Повторить подключение",
            connect
        )
    );

    setConnectionStatus("offline", "Нет подключения");
}

function showMaintenance() {
    showConnectionScreen(
        "Технические работы",
        "Игра временно недоступна. Сохранения останутся на сервере."
    );

    connectionActions.append(
        createActionButton(
            "Проверить доступность",
            connect
        )
    );
}

function showInviteScreen() {
    showConnectionScreen(
        "Доступ к игре",
        "Введи полученный код приглашения."
    );

    const form = createElement("form");

    Object.assign(form.style, {
        display: "grid",
        gap: "14px"
    });

    const label = createElement(
        "label",
        "",
        "Код приглашения"
    );

    label.htmlFor = "invite-code";

    const input = createElement("input");

    input.id = "invite-code";
    input.type = "text";
    input.placeholder = "PATH-XXXXX-XXXXX-XXXXX";
    input.maxLength = CONFIG.limits.inviteLength;
    input.autocomplete = "off";
    input.spellcheck = false;
    input.required = true;

    input.setAttribute("autocapitalize", "characters");

    const errorText = createElement("p");

    errorText.hidden = true;
    errorText.style.color = "var(--danger)";
    errorText.setAttribute("role", "alert");

    const button = createElement(
        "button",
        "button button-primary button-full",
        "Активировать приглашение"
    );

    button.type = "submit";

    form.append(label, input, errorText, button);

    form.addEventListener("submit", async event => {
        event.preventDefault();

        if (button.disabled) {
            return;
        }

        button.disabled = true;
        input.disabled = true;

        button.textContent = "Проверяем…";
        errorText.hidden = true;

        try {
            const auth = await activateInvite(input.value);

            input.value = "";

            haptic("success");
            applyAccountState(auth);

        } catch (error) {
            haptic("error");

            errorText.textContent = getErrorMessage(error);
            errorText.hidden = false;

            if (error instanceof APIError && error.status === 401) {
                showConnectionError(error);
            }

        } finally {
            input.disabled = false;
            button.disabled = false;
            button.textContent = "Активировать приглашение";
        }
    });

    connectionActions.append(
        form,
        createActionButton(
            "Обновить состояние доступа",
            connect
        )
    );
}

export function applyTheme(theme) {
    if (!isValidTheme(theme)) {
        theme = CONFIG.defaults.theme;
    }

    root.dataset.theme = theme;

    document.querySelectorAll("[data-select-theme]").forEach(option => {
        const selected = option.dataset.selectTheme === theme;

        option.classList.toggle("selected", selected);

        option.setAttribute(
            "aria-pressed",
            String(selected)
        );
    });

    const background = getComputedStyle(root)
        .getPropertyValue("--bg")
        .trim();

    const meta = document.querySelector(
        'meta[name="theme-color"]'
    );

    if (meta && /^#[a-f0-9]{6}$/i.test(background)) {
        meta.content = background;
    }

    syncTelegramColors();
}

export function applyAppearance(settings) {
    applyTheme(settings.theme);

    const size = normalizeFontSize(settings.font_size);

    root.style.setProperty(
        "--game-font-size",
        `${size}px`
    );

    root.dataset.animations = String(
        settings.animations !== false
    );

    const fontSize = byId("font-size");
    const animations = byId("animations-toggle");

    if (fontSize) {
        fontSize.value = String(size);
    }

    if (animations) {
        animations.checked = settings.animations !== false;
    }

    setText("font-size-value", `${size} px`);

    setHapticEnabled(
        settings.haptic_feedback !== false
    );

    const storyLength = byId("story-length");

    if (
        storyLength &&
        ["short", "medium", "long"].includes(settings.response_length)
    ) {
        storyLength.value = settings.response_length;
    }
}

function updateAccountDisplay(auth) {
    const name = getPlayerName();
    const initial = getPlayerInitial();

    setText("header-name", name);
    setText("profile-name", name);

    setText("header-avatar", initial);
    setText("profile-avatar", initial);

    const username = auth.profile?.username;

    if (username) {
        setText("profile-username", `@${username}`);
    } else if (auth.profile?.telegram_id) {
        setText(
            "profile-username",
            `ID: ${auth.profile.telegram_id}`
        );
    } else {
        setText(
            "profile-username",
            "Режим предпросмотра"
        );
    }

    setHidden("admin-nav", !auth.administrator);
    setHidden("profile-admin-link", !auth.administrator);

    const remaining = auth.usage?.remaining_today;

    setText(
        "stat-generations",
        Number.isInteger(remaining) ? remaining : "—"
    );

    const maximum = getActionLimit();

    for (const id of ["story-action", "chat-input"]) {
        const input = byId(id);

        if (input) {
            input.maxLength = maximum;
        }
    }

    updateActionCounter();
}

function updateActionCounter() {
    const action = byId("story-action");

    if (!action) {
        return;
    }

    setText(
        "story-action-count",
        `${action.value.length} / ${action.maxLength}`
    );
}

function applyAccountState(auth) {
    updateAccountDisplay(auth);
    applyAppearance(auth.settings);

    if (auth.preview) {
        state.access = true;

        hideConnectionScreen();

        setConnectionStatus(
            "",
            "Режим предпросмотра"
        );

        setText(
            "creation-notice",
            "В режиме предпросмотра создание историй отключено."
        );

        navigateFromLocation();
        return;
    }

    if (!auth.authenticated) {
        showConnectionError(
            new APIError(
                "AUTH_REQUIRED",
                "Не удалось подтвердить аккаунт."
            )
        );
        return;
    }

    if (auth.maintenance && !auth.administrator) {
        showMaintenance();
        return;
    }

    if (!auth.granted) {
        showInviteScreen();
        return;
    }

    if (!auth.canPlay) {
        showConnectionScreen(
            "Игра недоступна",
            "Проверь статус доступа к аккаунту."
        );

        connectionActions.append(
            createActionButton("Обновить доступ", connect)
        );

        return;
    }

    state.access = true;

    hideConnectionScreen();

    setConnectionStatus(
        "online",
        "Подключено"
    );

    navigateFromLocation();

    document.dispatchEvent(
        new CustomEvent("rpg:authenticated", {
            detail: auth
        })
    );
}

function configureBackButton() {
    if (state.page === "home") {
        setBackHandler(null);
        return;
    }

    setBackHandler(() => {
        if (state.page === "chat") {
            navigate("stories");
            return;
        }

        if (
            state.page === "settings" ||
            state.page === "admin"
        ) {
            navigate("profile");
            return;
        }

        navigate("home");
    });
}

function validatePage(requested) {
    if (!pages.has(requested)) {
        return "home";
    }

    if (requested === "admin" && !isAdmin()) {
        return "home";
    }

    if (
        requested === "chat" &&
        (!canPlay() || !root.dataset.activeStory)
    ) {
        return "stories";
    }

    return requested;
}

function renderPage(name) {
    if (!state.access) {
        return;
    }

    const target = validatePage(name);
    const previous = state.page;

    pages.forEach((page, key) => {
        page.hidden = key !== target;
    });

    document.querySelectorAll("[data-nav]").forEach(link => {
        const active = link.dataset.nav === target;

        link.classList.toggle("active", active);

        if (active) {
            link.setAttribute("aria-current", "page");
        } else {
            link.removeAttribute("aria-current");
        }
    });

    state.page = target;
    root.dataset.page = target;

    const title = CONFIG.pages[target] ?? CONFIG.name;

    setText("page-heading", title);

    document.title = `${title} — ${CONFIG.name}`;

    if (previous !== target) {
        window.scrollTo({
            top: 0,
            left: 0,
            behavior: "auto"
        });
    }

    configureBackButton();

    document.dispatchEvent(
        new CustomEvent("rpg:page", {
            detail: {
                page: target,
                previous
            }
        })
    );
}

function navigateFromLocation() {
    const requested = location.hash.slice(1);

    if (!state.access) {
        return;
    }

    const target = validatePage(requested);

    renderPage(target);

    if (requested !== target) {
        history.replaceState(
            null,
            "",
            `#${target}`
        );
    }
}

export function navigate(name) {
    if (!state.access) {
        return;
    }

    const target = validatePage(name);

    if (location.hash === `#${target}`) {
        renderPage(target);
        return;
    }

    location.hash = target;
}

export function getCurrentPage() {
    return state.page;
}

export function getCurrentFolder() {
    return state.folder;
}

function selectFolder(button) {
    const folder = button.dataset.folder;

    if (!Object.prototype.hasOwnProperty.call(CONFIG.folders, folder)) {
        return;
    }

    state.folder = folder;

    document.querySelectorAll("[data-folder]").forEach(item => {
        const active = item.dataset.folder === folder;

        item.classList.toggle("active", active);

        item.setAttribute(
            "aria-pressed",
            String(active)
        );
    });

    setText(
        "stories-empty-title",
        getFolderTitle(folder)
    );

    document.dispatchEvent(
        new CustomEvent("rpg:folder", {
            detail: {
                folder
            }
        })
    );
}

function initializeNavigation() {
    window.addEventListener("hashchange", navigateFromLocation);

    document.querySelectorAll("[data-genre]").forEach(button => {
        button.addEventListener("click", () => {
            const genre = button.dataset.genre;
            const select = byId("story-genre");

            if (
                select &&
                Object.prototype.hasOwnProperty.call(
                    CONFIG.genres,
                    genre
                )
            ) {
                select.value = genre;

                haptic("selection");
                navigate("create");
            }
        });
    });

    document.querySelectorAll("[data-folder]").forEach(button => {
        button.addEventListener("click", () => {
            haptic("selection");
            selectFolder(button);
        });
    });

    byId("story-action")?.addEventListener(
        "input",
        updateActionCounter
    );

    document.querySelector(".skip-link")?.addEventListener(
        "click",
        event => {
            event.preventDefault();
            byId("main-content")?.focus();
        }
    );

    updateActionCounter();
}

function initializeAppearanceControls() {
    document.querySelectorAll("[data-select-theme]").forEach(option => {
        option.addEventListener("click", () => {
            applyTheme(option.dataset.selectTheme);
            haptic("selection");

            document.dispatchEvent(
                new CustomEvent("rpg:appearance", {
                    detail: {
                        theme: option.dataset.selectTheme
                    }
                })
            );
        });
    });

    byId("font-size")?.addEventListener("input", event => {
        const size = normalizeFontSize(event.target.value);

        root.style.setProperty(
            "--game-font-size",
            `${size}px`
        );

        setText("font-size-value", `${size} px`);
    });

    byId("font-size")?.addEventListener("change", event => {
        document.dispatchEvent(
            new CustomEvent("rpg:appearance", {
                detail: {
                    font_size: normalizeFontSize(event.target.value)
                }
            })
        );
    });

    byId("animations-toggle")?.addEventListener("change", event => {
        const enabled = event.target.checked;

        root.dataset.animations = String(enabled);

        document.dispatchEvent(
            new CustomEvent("rpg:appearance", {
                detail: {
                    animations: enabled
                }
            })
        );
    });
}

function initializeNetworkEvents() {
    window.addEventListener("offline", () => {
        if (isPreviewMode()) {
            return;
        }

        setConnectionStatus(
            "offline",
            "Нет интернета"
        );

        showToast(
            "Подключение к интернету потеряно.",
            "warning"
        );

        document.dispatchEvent(
            new CustomEvent("rpg:offline")
        );
    });

    window.addEventListener("online", () => {
        if (isPreviewMode()) {
            return;
        }

        setConnectionStatus(
            "connecting",
            "Сеть доступна"
        );

        showToast(
            "Интернет снова доступен.",
            "success"
        );

        document.dispatchEvent(
            new CustomEvent("rpg:online")
        );

        if (!state.access && !state.connecting) {
            connect();
        }
    });
}

export async function connect() {
    if (state.connecting) {
        return;
    }

    state.connecting = true;

    let slowTimer = null;

    try {
        if (!isPreviewMode()) {
            showLoading();

            slowTimer = setTimeout(() => {
                connectionMessage.textContent =
                    "Сервер может пробуждаться после простоя. Подожди немного.";
            }, 8000);
        }

        const auth = await initializeAuth({
            onRetry: ({ nextAttempt, maximumAttempts }) => {
                connectionMessage.textContent =
                    `Повторное подключение: ${nextAttempt} из ${maximumAttempts}…`;
            }
        });

        applyAccountState(auth);

    } catch (error) {
        showConnectionError(error);

    } finally {
        clearTimeout(slowTimer);
        state.connecting = false;
        notifyTelegramReady();
    }
}

async function startApplication() {
    if (state.initialized) {
        return;
    }

    state.initialized = true;

    initializePages();
    createConnectionScreen();

    initializeTelegram();
    initializeNavigation();
    initializeAppearanceControls();
    initializeNetworkEvents();

    initializeStories();
    initializeStoryCreation();
    initializeChat();
    initializeChatActions();
    initializeChatBranches();
    initializeProfile();
    initializeAchievements();
    initializeSettings();
    initializeExtras();
    initializeSheet();
    initializeCoop();
    initializeBunker();
    initializeShop();
    initializeRealm();
    initializeGameMap();
    initializeScene();
    registerOffline();
    punctuate(document.body);
    initializeFrames();
    initializeInstall();
    initializeStart();
    window.addEventListener("offline", () =>
        showToast("Нет интернета. В профиле есть «Игра без интернета».", "warning"));
    initializeAdmin();
    initializeScreen();

    onAuthChange(auth => {
        updateAccountDisplay(auth);
    });

    await connect();

    document.dispatchEvent(
        new CustomEvent("rpg:ready", {
            detail: getAuthState()
        })
    );
}

function handleStartupError() {
    const app = byId("app");

    if (app) {
        app.hidden = true;
    }

    const container = createElement("main", "panel empty-state");

    Object.assign(container.style, {
        maxWidth: "500px",
        margin: "60px auto",
        padding: "30px"
    });

    const title = createElement(
        "h1",
        "",
        "Не удалось запустить игру"
    );

    const message = createElement(
        "p",
        "",
        "Проверь совместимость файлов сайта и обнови страницу."
    );

    const button = createActionButton(
        "Обновить страницу",
        () => location.reload()
    );

    container.append(title, message, button);

    document.body.append(container);

    notifyTelegramReady();
}

function launch() {
    startApplication().catch(handleStartupError);
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", launch, {
        once: true
    });
} else {
    launch();
}
