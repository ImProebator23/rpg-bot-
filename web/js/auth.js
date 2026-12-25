"use strict";

import {
    CONFIG,
    getDefaultSettings,
    isPreviewMode
} from "./config.js";

import {
    api,
    APIError,
    runExclusive
} from "./api.js";

import {
    isTelegramApp
} from "./telegram.js";

import {
    getWebToken
} from "./webtoken.js";

let currentSession = null;
let currentSettings = getDefaultSettings();
let currentUsage = null;

const listeners = new Set();

function notifyListeners() {
    const state = getAuthState();

    for (const listener of listeners) {
        try {
            listener(state);
        } catch {
            // Ошибка одного обработчика не ломает авторизацию.
        }
    }
}

export function onAuthChange(listener) {
    if (typeof listener !== "function") {
        throw new TypeError("Необходим обработчик авторизации.");
    }

    listeners.add(listener);

    return () => {
        listeners.delete(listener);
    };
}

export function getSession() {
    return currentSession
        ? structuredClone(currentSession)
        : null;
}

export function getProfile() {
    return currentSession?.profile
        ? { ...currentSession.profile }
        : null;
}

export function getSettings() {
    return { ...currentSettings };
}

export function getUsage() {
    return currentUsage
        ? { ...currentUsage }
        : null;
}

export function getLimits() {
    return currentSession?.limits
        ? { ...currentSession.limits }
        : {};
}

export function getFeatures() {
    return {
        ...(currentSession?.configuration?.features ?? {})
    };
}

export function isAuthenticated() {
    return currentSession?.authenticated === true;
}

export function isAdmin() {
    return (
        isAuthenticated() &&
        currentSession?.profile?.is_admin === true
    );
}

export function hasAccess() {
    return (
        isAuthenticated() &&
        currentSession?.access?.granted === true
    );
}

export function canPlay() {
    return (
        hasAccess() &&
        currentSession?.access?.can_play === true
    );
}

export function isMaintenance() {
    return currentSession?.access?.maintenance === true;
}

export function getAuthState() {
    return {
        preview: isPreviewMode(),
        authenticated: isAuthenticated(),
        administrator: isAdmin(),
        granted: hasAccess(),
        canPlay: canPlay(),
        maintenance: isMaintenance(),
        profile: getProfile(),
        limits: getLimits(),
        settings: getSettings(),
        usage: getUsage()
    };
}

export function getPlayerName() {
    const profile = getProfile();

    if (!profile) {
        return "Путешественник";
    }

    const fullName = [
        profile.first_name,
        profile.last_name
    ]
        .filter(value => typeof value === "string")
        .join(" ")
        .trim();

    if (fullName) {
        return fullName;
    }

    if (profile.username) {
        return `@${profile.username}`;
    }

    return "Игрок";
}

export function getPlayerInitial() {
    const name = getPlayerName().replace(/^@/, "");

    return Array.from(name)[0]?.toUpperCase() ?? "П";
}

export function getActionLimit() {
    const value = currentSession?.limits?.max_action_length;

    const maximum = isAdmin()
        ? CONFIG.limits.adminActionLength
        : CONFIG.limits.actionLength;

    if (!Number.isInteger(value) || value < 1) {
        return maximum;
    }

    return Math.min(maximum, value);
}

function validateSession(data) {
    if (
        !data ||
        data.authenticated !== true ||
        !data.profile ||
        !data.access ||
        !data.configuration ||
        typeof data.profile.telegram_id !== "string" ||
        !/^[1-9]\d{0,18}$/.test(data.profile.telegram_id) ||
        typeof data.profile.is_admin !== "boolean" ||
        typeof data.access.granted !== "boolean" ||
        typeof data.access.can_play !== "boolean"
    ) {
        throw new APIError(
            "INVALID_SESSION",
            "Сервер вернул некорректные данные аккаунта."
        );
    }

    return data;
}

function resetSession() {
    currentSession = null;
    currentSettings = getDefaultSettings();
    currentUsage = null;
}

export function clearSession() {
    resetSession();
    notifyListeners();
}

export async function refreshSession(options = {}) {
    return runExclusive("auth:session", async () => {
        if (isPreviewMode()) {
            resetSession();
            notifyListeners();

            return getAuthState();
        }

        if (!isTelegramApp() && !getWebToken()) {
            clearSession();

            throw new APIError(
                "TELEGRAM_REQUIRED",
                "Открой игру через Telegram."
            );
        }

        const data = await api.get("/api/session", null, {
            timeout: CONFIG.network.startupTimeout,
            attempts: 2,
            signal: options.signal,
            onRetry: options.onRetry
        });

        const session = validateSession(data);

        if (
            currentSession?.profile?.telegram_id !==
            session.profile.telegram_id
        ) {
            currentSettings = getDefaultSettings();
            currentUsage = null;
        }

        currentSession = structuredClone(session);

        if (!canPlay()) {
            currentUsage = null;
            currentSettings = getDefaultSettings();
        }

        notifyListeners();

        return getAuthState();
    });
}

export async function loadSettings() {
    if (!canPlay()) {
        return getSettings();
    }

    const playerId = currentSession.profile.telegram_id;

    const data = await api.get("/api/settings");

    if (
        data?.settings &&
        currentSession?.profile?.telegram_id === playerId &&
        canPlay()
    ) {
        currentSettings = {
            ...getDefaultSettings(),
            ...data.settings
        };

        notifyListeners();
    }

    return getSettings();
}

export async function saveSettings(changes) {
    if (!canPlay()) {
        throw new APIError(
            "ACCESS_REQUIRED",
            "Настройки доступны после входа в игру."
        );
    }

    return runExclusive("auth:settings", async () => {
        const playerId = currentSession.profile.telegram_id;

        const data = await api.patch(
            "/api/settings",
            changes
        );

        if (
            data?.settings &&
            currentSession?.profile?.telegram_id === playerId &&
            canPlay()
        ) {
            currentSettings = {
                ...getDefaultSettings(),
                ...data.settings
            };

            notifyListeners();
        }

        return getSettings();
    });
}

export async function refreshUsage() {
    if (!canPlay()) {
        return null;
    }

    const playerId = currentSession.profile.telegram_id;

    const data = await api.get("/api/account/usage");

    if (
        currentSession?.profile?.telegram_id === playerId &&
        canPlay()
    ) {
        currentUsage = {
            ...(data?.usage ?? data)
        };

        notifyListeners();
    }

    return getUsage();
}

export async function loadAccountDetails() {
    if (!canPlay()) {
        return [];
    }

    const results = await Promise.allSettled([
        loadSettings(),
        refreshUsage()
    ]);

    const authorizationError = results.find(result => {
        return (
            result.status === "rejected" &&
            result.reason instanceof APIError &&
            [401, 403].includes(result.reason.status)
        );
    });

    if (authorizationError) {
        clearSession();
        throw authorizationError.reason;
    }

    return results;
}

export async function initializeAuth(options = {}) {
    try {
        await refreshSession(options);

        if (canPlay()) {
            await loadAccountDetails();
        }

        return getAuthState();

    } catch (error) {
        clearSession();
        throw error;
    }
}

export async function activateInvite(value) {
    return runExclusive("auth:invite", async () => {
        if (isPreviewMode()) {
            throw new APIError(
                "PREVIEW_MODE",
                "Активация недоступна в режиме предпросмотра."
            );
        }

        if (!isAuthenticated()) {
            throw new APIError(
                "AUTH_REQUIRED",
                "Сначала необходимо подключить аккаунт."
            );
        }

        const code = String(value ?? "")
            .trim()
            .toUpperCase();

        if (
            code.length < 1 ||
            code.length > CONFIG.limits.inviteLength ||
            /[\u0000-\u001f]/.test(code)
        ) {
            throw new APIError(
                "INVALID_INVITE",
                "Введи корректный код приглашения."
            );
        }

        await api.post("/api/access/activate", {
            code
        });

        await refreshSession();

        if (canPlay()) {
            await loadAccountDetails();
        }

        return getAuthState();
    });
}

export function requirePlayableAccount() {
    if (isPreviewMode()) {
        throw new APIError(
            "PREVIEW_MODE",
            "Сейчас доступен только предпросмотр интерфейса."
        );
    }

    if (!isAuthenticated()) {
        throw new APIError(
            "AUTH_REQUIRED",
            "Необходимо войти через Telegram."
        );
    }

    if (!hasAccess()) {
        throw new APIError(
            "ACCESS_REQUIRED",
            "Необходимо активировать приглашение."
        );
    }

    if (!canPlay()) {
        throw new APIError(
            "GAME_UNAVAILABLE",
            "Игра временно недоступна."
        );
    }

    return getAuthState();
}
