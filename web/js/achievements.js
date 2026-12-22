"use strict";

/**
 * Каталог открытых и заблокированных достижений.
 */

import { api } from "./api.js";
import { isPreviewMode } from "./config.js";
import { canPlay } from "./auth.js";
import { byId, el, button, formatDate } from "./ui.js";

function card(item) {
    const node = el("article", `panel achievement-card${item.unlocked ? "" : " locked"}`);

    node.append(
        el("h3", "", `${item.icon || "🏆"} ${item.title}`),
        el("p", "", item.description),
        el("small", "muted", `${item.rarity_title} · ${item.category_title} · ${item.points} очк.`)
    );

    if (item.unlocked) {
        node.append(el("small", "", `Получено: ${formatDate(item.unlocked_at)}`));
    } else if (item.progress) {
        const { current, target } = item.progress;

        if (Number.isFinite(current) && Number.isFinite(target)) {
            const bar = el("progress");
            bar.max = target;
            bar.value = current;
            node.append(bar, el("small", "muted", `${current} / ${target}`));
        }
    }

    return node;
}

async function loadCatalog() {
    const container = byId("achievements-list");
    if (!container) return;

    try {
        const data = await api.get("/api/achievements");
        const summary = data?.summary || {};

        const header = el(
            "p",
            "achievements-summary",
            `Открыто ${summary.unlocked ?? 0} из ${summary.total ?? 0} · ${summary.points ?? 0} очков`
        );

        const items = [...(data?.items || [])].sort(
            (a, b) => Number(b.unlocked) - Number(a.unlocked)
        );

        container.className = "achievements-grid";
        container.replaceChildren(header, ...items.map(card));
    } catch (error) {
        container.className = "panel empty-state";
        container.replaceChildren(
            el("p", "", error.message),
            button("Повторить", loadCatalog)
        );
    }
}

export function initializeAchievements() {
    document.addEventListener("rpg:page", (event) => {
        if (event.detail?.page === "achievements" && canPlay() && !isPreviewMode()) {
            loadCatalog();
        }
    });
}
