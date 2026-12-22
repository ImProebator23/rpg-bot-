"use strict";

/**
 * Статистика игрока на странице профиля.
 */

import { api } from "./api.js";
import { isPreviewMode } from "./config.js";
import { canPlay, refreshUsage } from "./auth.js";
import { showToast } from "./app.js";
import { byId } from "./ui.js";

async function loadProfile() {
    try {
        const [data] = await Promise.all([
            api.get("/api/account/statistics"),
            refreshUsage()
        ]);

        const statistics = data?.statistics || {};

        const set = (id, value) => {
            const node = byId(id);
            if (node) node.textContent = String(value ?? 0);
        };

        set("stat-stories", statistics.stories ?? statistics.total_stories);
        set("stat-turns", statistics.total_turns);
        set("stat-achievements", data?.achievements?.unlocked);
    } catch (error) {
        showToast(error.message, "error");
    }
}

export function initializeProfile() {
    document.addEventListener("rpg:page", (event) => {
        if (event.detail?.page === "profile" && canPlay() && !isPreviewMode()) {
            loadProfile();
        }
    });
}
