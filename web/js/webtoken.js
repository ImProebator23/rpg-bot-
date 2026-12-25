"use strict";

/** Ключ входа вне Telegram. Хранится только на этом устройстве. */

const KEY = "path_rpg_v4_session";

export function getWebToken() {
    try {
        const value = localStorage.getItem(KEY) || "";
        return /^[\w-]{20,100}$/.test(value) ? value : "";
    } catch {
        return "";
    }
}

export function setWebToken(value) {
    try {
        if (value) localStorage.setItem(KEY, value);
        else localStorage.removeItem(KEY);
        return true;
    } catch {
        return false;
    }
}
