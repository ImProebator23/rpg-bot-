"use strict";

/**
 * Кооператив: комната для 2–3 игроков в одной истории.
 */

import { api } from "./api.js";
import { CONFIG } from "./config.js";
import { getChatState, reloadChat } from "./chat.js";
import { showToast } from "./app.js";
import { openWar } from "./war.js";
import { byId, el } from "./ui.js";

const POLL_MS = 6000;

let dialog = null;
let room = null;
let timer = null;
let busy = false;

function button(text, handler) {
    const node = el("button", "button button-secondary", text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
}

function stopPolling() {
    clearInterval(timer);
    timer = null;
}

function ensureDialog() {
    if (dialog) return dialog;

    dialog = el("dialog", "sheet-dialog panel");
    dialog.setAttribute("aria-label", "Совместная игра");
    dialog.addEventListener("close", () => {
        stopPolling();
        const state = getChatState();
        if (room && state.storyId === room.story_id) reloadChat();
        room = null;
    });
    document.body.append(dialog);
    return dialog;
}

async function call(action) {
    if (busy) return;
    busy = true;
    dialog?.classList.add("is-busy");

    try {
        await action();
    } catch (error) {
        showToast(error.message, "error");
    } finally {
        busy = false;
        dialog?.classList.remove("is-busy");
    }
}

function show(...nodes) {
    ensureDialog().replaceChildren(...nodes, button("Закрыть", () => dialog.close()));
    if (!dialog.open) dialog.showModal();
}

// Обновляет всё, кроме поля ввода, чтобы не стирать набранный текст.
function update(data) {
    room = data;
    const state = dialog.querySelector(".coop-state");
    if (!state) return;

    const players = data.players.map((player) =>
        el("p", "sheet-line",
            `${player.ready ? "✅" : "⏳"} ${player.name}${player.you ? " (ты)" : ""}`));

    const messages = data.messages.map((message) =>
        el("p", `coop-message coop-${message.role}`, message.content));

    state.replaceChildren(
        el("h2", "", data.title),
        el("p", "sheet-line", `Игроки: ${data.players.length}/${data.max_players}`),
        ...players,
        ...(data.started ? messages : [el("p", "sheet-line", "Владелец ещё не начал историю.")])
    );
}

function send(path, body) {
    return api.post(`/api/coop/${encodeURIComponent(room.story_id)}/${path}`, body,
        { timeout: CONFIG.network.generationTimeout });
}

function openStrategy(storyId) {
    dialog?.close();
    return openWar(storyId);
}

function showRoom(data) {
    if (data.strategy) {
        openStrategy(data.story_id).catch((error) => showToast(error.message, "error"));
        return;
    }

    const state = el("div", "coop-state");
    const input = el("textarea", "coop-input");
    input.rows = 2;
    input.maxLength = 500;
    input.placeholder = "Что делает твой персонаж?";

    const actions = el("div", "sheet-actions");
    actions.append(button("Отправить ход", () => call(async () => {
        const action = input.value.trim();
        if (!action) return;
        update(await send("action", { action, revision: room.revision }));
        input.value = "";
    })));

    if (data.is_owner) {
        actions.append(button("Разрешить ход сейчас", () => call(async () => {
            update(await send("resolve", { revision: room.revision }));
        })));
    }

    if (data.is_owner) {
        actions.append(button(data.war_title || "⚔️ Партия сторон", () => call(async () => {
            await openStrategy(data.story_id);
        })));
    }

    const link = data.link || data.code;
    const invite = el("p", "referral-link", link);

    actions.append(
        button("Скопировать приглашение", () => call(async () => {
            await navigator.clipboard.writeText(link);
            showToast("Приглашение скопировано", "success");
        })),
        button(data.is_owner ? "Закрыть комнату" : "Выйти из комнаты", () => call(async () => {
            await send("leave", {});
            dialog.close();
        }))
    );

    room = data;
    show(state, input, actions, invite);
    update(data);

    stopPolling();
    timer = setInterval(async () => {
        if (busy || !room || document.hidden) return;

        try {
            const fresh = await api.get(`/api/coop/${encodeURIComponent(room.story_id)}`);
            if (room && !busy) {
                if (fresh.strategy) await openStrategy(fresh.story_id);
                else update(fresh);
            }
        } catch {
            stopPolling();
        }
    }, POLL_MS);
}

// Принимает и сам код, и всю ссылку-приглашение целиком.
function extractCode(value) {
    const text = value.trim();
    const linked = /coop[_=]([A-Za-z0-9_-]{8,32})/.exec(text);

    if (linked) return linked[1];

    return /^[A-Za-z0-9_-]{8,32}$/.test(text) ? text : "";
}

function join(code) {
    return call(async () => {
        showRoom(await api.post("/api/coop/join", { code }));
    });
}

async function showList() {
    const list = el("div", "coop-list");
    const input = el("input", "coop-input");
    input.placeholder = "Ссылка или код друга";
    input.maxLength = 300;

    show(
        el("h2", "", "Совместные игры"),
        list,
        input,
        button("Присоединиться", () => {
            const code = extractCode(input.value);

            if (code) join(code);
            else showToast("Вставь ссылку-приглашение или код целиком", "warning");
        })
    );

    try {
        const { items } = await api.get("/api/coop");

        list.replaceChildren(...(items.length
            ? items.map((item) => button(
                `${item.title}${item.is_owner ? " · моя" : ""}`,
                () => call(async () => {
                    showRoom(await api.get(`/api/coop/${encodeURIComponent(item.story_id)}`));
                })))
            : [el("p", "sheet-line",
                "Комнат пока нет. Открой историю и нажми 👥 или введи код друга.")]));
    } catch (error) {
        list.replaceChildren(el("p", "sheet-line", error.message));
    }
}

export function initializeCoop() {
    byId("profile-coop")?.addEventListener("click", showList);

    byId("chat-coop")?.addEventListener("click", () => call(async () => {
        const { storyId } = getChatState();
        if (storyId) showRoom(await api.post("/api/coop/open", { story_id: storyId }));
    }));

    // Ссылка-приглашение из бота открывает игру с ?coop=КОД.
    document.addEventListener("rpg:ready", () => {
        const url = new URL(window.location.href);
        const code = url.searchParams.get("coop");
        if (!code) return;

        url.searchParams.delete("coop");
        window.history.replaceState(null, "", url);
        join(code);
    }, { once: true });
}
