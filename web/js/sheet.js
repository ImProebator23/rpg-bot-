"use strict";

/**
 * Лист персонажа и инвентарь текущей истории.
 */

import { api } from "./api.js";
import { getChatState } from "./chat.js";
import { showToast } from "./app.js";
import { byId, el } from "./ui.js";

const STATS = { strength: "Сила", agility: "Ловкость", intellect: "Интеллект" };

let dialog = null;
let storyId = null;
let busy = false;

function button(text, handler, disabled = false) {
    const node = el("button", "button button-secondary", text);
    node.type = "button";
    node.disabled = disabled;
    node.addEventListener("click", handler);
    return node;
}

function meter(kind, value) {
    const bar = el("div", `sheet-meter ${kind}`);
    const fill = document.createElement("i");

    fill.style.width = `${Math.max(0, Math.min(100, Number(value) || 0))}%`;
    bar.append(fill);
    return bar;
}

function render(data) {
    const { sheet, items } = data;
    const body = dialog.querySelector(".sheet-body");

    body.replaceChildren(
        el("p", "sheet-line", `Уровень ${sheet.level}`),
        el("p", "sheet-line", `❤️ Здоровье: ${sheet.health}/100`),
        meter("health", sheet.health),
        el("p", "sheet-line", `⚡ Энергия: ${sheet.energy}/100`),
        meter("energy", sheet.energy)
    );

    if (sheet.free_points > 0) {
        body.append(el("p", "sheet-line", `Свободных очков: ${sheet.free_points}`));
    }

    for (const [key, label] of Object.entries(STATS)) {
        const row = el("div", "sheet-row");
        row.append(el("span", "", `${label}: ${sheet.stats[key]}`));

        if (sheet.free_points > 0) {
            row.append(button("+1", () => act("sheet/upgrade", { stat: key })));
        }

        body.append(row);
    }

    body.append(el("h3", "", "Инвентарь"));

    if (!items.length) {
        body.append(el("p", "sheet-line", "Пока пусто. Добыча появится по ходу истории."));
    }

    for (const item of items) {
        const row = el("div", "sheet-item");
        const equipped = item.is_equipped ? " · надето" : "";

        row.append(el("strong", "", `${item.name} ×${item.quantity}${equipped}`));
        if (item.description) row.append(el("span", "", item.description));

        const actions = el("div", "sheet-actions");

        if (item.usable) {
            actions.append(button("Использовать", () => act(`inventory/${item.id}/use`, {})));
        }

        actions.append(button(item.is_equipped ? "Снять" : "Надеть", () =>
            act(`inventory/${item.id}/equip`, { equipped: !item.is_equipped })));

        row.append(actions);
        body.append(row);
    }
}

async function act(path, payload) {
    if (busy) return;
    busy = true;

    try {
        render(await api.post(`/api/stories/${encodeURIComponent(storyId)}/${path}`, payload));
    } catch (error) {
        showToast(error.message, "error");
    } finally {
        busy = false;
    }
}

function createDialog() {
    const node = el("dialog", "sheet-dialog panel");
    node.setAttribute("aria-label", "Персонаж и инвентарь");
    node.append(
        el("h2", "", "Персонаж"),
        el("div", "sheet-body"),
        button("Закрыть", () => node.close())
    );
    document.body.append(node);
    return node;
}

async function open() {
    const state = getChatState();
    if (!state.storyId) return;

    storyId = state.storyId;
    dialog ||= createDialog();
    dialog.querySelector(".sheet-body").replaceChildren(el("p", "sheet-line", "Загрузка…"));
    dialog.showModal();

    try {
        render(await api.get(`/api/stories/${encodeURIComponent(storyId)}/sheet`));
    } catch (error) {
        dialog.querySelector(".sheet-body").replaceChildren(el("p", "sheet-line", error.message));
    }
}

export function initializeSheet() {
    byId("chat-sheet")?.addEventListener("click", open);

    document.addEventListener("rpg:chat-state", () => {
        const control = byId("chat-sheet");
        if (control) control.disabled = !getChatState().game;
    });

    document.addEventListener("rpg:page", (event) => {
        if (event.detail?.page !== "chat") dialog?.close();
    });
}
