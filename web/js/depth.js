"use strict";

/** Настройка «3D»: включена по умолчанию, общая для всех страниц. */

const KEY = "path_rpg_v4_3d";

export function depthOn() {
    try {
        return localStorage.getItem(KEY) !== "off";
    } catch {
        return true;
    }
}

export function toggleDepth() {
    const next = !depthOn();

    try {
        localStorage.setItem(KEY, next ? "on" : "off");
    } catch {
        // Настройка не сохранится, но страница продолжит работать.
    }

    document.documentElement.dataset.depth = next ? "on" : "off";
    window.dispatchEvent(new CustomEvent("rpg:depth", { detail: next }));

    return next;
}
