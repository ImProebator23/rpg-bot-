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

async function loadReferral() {
    const card = byId("referral-card");
    if (!card) return;

    try {
        const data = await api.get("/api/referral");
        if (!data?.code) return;

        byId("referral-stats").textContent =
            `Друзей: ${data.invited} · их друзей: ${data.invited_indirect} · баллов: ${data.points}`;
        byId("referral-link").textContent = data.link || `/start ${data.code}`;
        card.hidden = false;
    } catch {
        // Профиль работает и без реферального блока.
        card.hidden = true;
    }
}

export function initializeProfile() {
    byId("referral-copy")?.addEventListener("click", async () => {
        try {
            await navigator.clipboard.writeText(byId("referral-link").textContent);
            showToast("Ссылка скопирована", "success");
        } catch {
            showToast("Выдели ссылку и скопируй вручную", "warning");
        }
    });

    document.addEventListener("rpg:page", (event) => {
        if (event.detail?.page === "profile" && canPlay() && !isPreviewMode()) {
            loadProfile();
            loadReferral();
        }
    });
}
