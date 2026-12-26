"use strict";

import { getWebToken } from "./webtoken.js";

export const CONFIG = Object.freeze({
    name: "Путь: Бесконечная RPG",
    version: "4.0.0",
    language: "ru",

    previewMode: true,

    apiOrigin: "https://rpg-bot-iq7g.onrender.com",

    network: Object.freeze({
        requestTimeout: 25000,
        startupTimeout: 75000,
        generationTimeout: 210000,
        downloadTimeout: 60000,

        readAttempts: 3,
        retryDelay: 1500,
        maximumRetryDelay: 6000,

        requestStatusInterval: 3000,
        requestStatusTimeout: 300000
    }),

    limits: Object.freeze({
        storyTitle: 100,
        storyDescription: 5000,
        actionLength: 2000,
        adminActionLength: 5000,
        inviteLength: 128,

        historyPageSize: 30,
        storiesPageSize: 30,

        minimumFontSize: 12,
        maximumFontSize: 32,
        defaultFontSize: 16,

        maximumToasts: 4,
        toastDuration: 4000
    }),

    defaults: Object.freeze({
        theme: "midnight",
        fontSize: 16,
        animations: true,
        hapticFeedback: true,
        soundEnabled: false,
        autoScroll: true,
        showTimestamps: true,
        responseLength: "medium"
    }),

    themes: Object.freeze([
        "midnight",
        "telegram",
        "obsidian",
        "royal",
        "forest",
        "ocean",
        "crimson",
        "light"
    ]),

    genres: Object.freeze({
        custom: "Свободный сюжет",
        real_life: "Реальная жизнь",
        historical: "Исторический",
        alternative_history: "Альтернативная история",
        fantasy: "Фэнтези",
        science_fiction: "Научная фантастика",
        cyberpunk: "Киберпанк",
        survival: "Выживание",
        post_apocalypse: "Постапокалипсис",
        detective: "Детектив",
        horror: "Ужасы",
        romance: "Романтика",
        adventure: "Приключения",
        military: "Военный",
        medieval: "Средневековье",
        space: "Космос",
        western: "Дикий Запад",
        pirates: "Пираты",
        mythology: "Мифология",
        superheroes: "Супергерои",
        steampunk: "Стимпанк",
        wuxia: "Боевые искусства",
        spy: "Шпионский триллер",
        crime: "Криминальная драма",
        business: "Бизнес",
        isekai: "Попаданцы",
        ancient: "Античность",
        zombie: "Зомби-апокалипсис"
    }),

    difficulties: Object.freeze({
        story: "Сюжетная",
        easy: "Лёгкая",
        normal: "Обычная",
        hard: "Сложная",
        realistic: "Реалистичная"
    }),

    folders: Object.freeze({
        active: "Активные",
        favorites: "Избранное",
        archive: "Архив",
        trash: "Корзина"
    }),

    pages: Object.freeze({
        home: "Главная",
        create: "Новая история",
        stories: "Мои истории",
        chat: "Игровой чат",
        achievements: "Достижения",
        profile: "Профиль",
        settings: "Настройки",
        admin: "Администрирование"
    }),

    storage: Object.freeze({
        appearance: "path_rpg_v4_appearance",
        preferences: "path_rpg_v4_preferences"
    })
});

export function isPreviewMode() {
    // Внутри Telegram (есть подписанные данные) игра всегда работает с сервером.
    return (
        CONFIG.previewMode === true &&
        !globalThis.Telegram?.WebApp?.initData &&
        !getWebToken()
    );
}

export function getApiOrigin() {
    const url = new URL(CONFIG.apiOrigin);

    if (
        url.protocol !== "https:" ||
        url.username ||
        url.password ||
        url.search ||
        url.hash ||
        url.pathname !== "/"
    ) {
        throw new Error("Некорректный адрес игрового сервера.");
    }

    return url.origin;
}

export function isValidTheme(theme) {
    return CONFIG.themes.includes(theme);
}

export function normalizeFontSize(value) {
    const number = Number(value);

    if (!Number.isFinite(number)) {
        return CONFIG.defaults.fontSize;
    }

    return Math.min(
        CONFIG.limits.maximumFontSize,
        Math.max(
            CONFIG.limits.minimumFontSize,
            Math.round(number)
        )
    );
}

export function getGenreTitle(genre) {
    if (Object.prototype.hasOwnProperty.call(CONFIG.genres, genre)) {
        return CONFIG.genres[genre];
    }

    return CONFIG.genres.custom;
}

export function getDifficultyTitle(difficulty) {
    if (
        Object.prototype.hasOwnProperty.call(
            CONFIG.difficulties,
            difficulty
        )
    ) {
        return CONFIG.difficulties[difficulty];
    }

    return CONFIG.difficulties.normal;
}

export function getFolderTitle(folder) {
    if (Object.prototype.hasOwnProperty.call(CONFIG.folders, folder)) {
        return CONFIG.folders[folder];
    }

    return CONFIG.folders.active;
}

export function createRequestId() {
    if (globalThis.crypto?.randomUUID) {
        return globalThis.crypto.randomUUID();
    }

    if (!globalThis.crypto?.getRandomValues) {
        throw new Error("Безопасная генерация идентификатора недоступна.");
    }

    const bytes = new Uint8Array(16);

    globalThis.crypto.getRandomValues(bytes);

    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;

    const hex = Array.from(
        bytes,
        byte => byte.toString(16).padStart(2, "0")
    ).join("");

    return [
        hex.slice(0, 8),
        hex.slice(8, 12),
        hex.slice(12, 16),
        hex.slice(16, 20),
        hex.slice(20)
    ].join("-");
}

export function getDefaultSettings() {
    return {
        theme: CONFIG.defaults.theme,
        font_size: CONFIG.defaults.fontSize,
        animations: CONFIG.defaults.animations,
        haptic_feedback: CONFIG.defaults.hapticFeedback,
        sound_enabled: CONFIG.defaults.soundEnabled,
        auto_scroll: CONFIG.defaults.autoScroll,
        show_timestamps: CONFIG.defaults.showTimestamps,
        response_length: CONFIG.defaults.responseLength
    };
}
