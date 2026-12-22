"use strict";

/**
 * Сохранение темы, размера шрифта и анимаций:
 * в Telegram на сервере, в предпросмотре в браузере.
 */

import { CONFIG, isPreviewMode } from "./config.js";
import { canPlay, saveSettings, getSettings } from "./auth.js";
import { applyAppearance, showToast } from "./app.js";
import { byId } from "./ui.js";

let queued = {};
let timer = null;
let saving = false;

function readLocal() {
    try {
        return JSON.parse(localStorage.getItem(CONFIG.storage.appearance)) || {};
    } catch {
        return {};
    }
}

function writeLocal(changes) {
    try {
        localStorage.setItem(
            CONFIG.storage.appearance,
            JSON.stringify({ ...readLocal(), ...changes })
        );
    } catch {
        // Хранилище может быть недоступно.
    }
}

function setNotice(text) {
    const notice = byId("settings-notice");
    if (notice) notice.textContent = text;
}

async function flush() {
    if (saving || !Object.keys(queued).length) return;

    const changes = queued;
    queued = {};
    saving = true;
    let failed = false;

    try {
        await saveSettings(changes);
        setNotice("Настройки сохранены.");
    } catch (error) {
        failed = true;
        showToast(error.message, "error");
        setNotice("Не удалось сохранить настройки на сервере.");
    } finally {
        saving = false;
    }

    if (Object.keys(queued).length) {
        flush();
    } else if (failed) {
        applyAppearance(getSettings());
    }
}

export function initializeSettings() {
    document.addEventListener("rpg:appearance", (event) => {
        const changes = { ...event.detail };

        if (isPreviewMode()) {
            writeLocal(changes);
            return;
        }

        if (!canPlay()) return;

        Object.assign(queued, changes);
        clearTimeout(timer);
        timer = setTimeout(flush, 500);
    });

    document.addEventListener("rpg:ready", () => {
        const saved = readLocal();

        if (isPreviewMode() && Object.keys(saved).length) {
            applyAppearance({ ...getSettings(), ...saved });
        }
    });
}
