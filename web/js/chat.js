"use strict";

/**
 * Игровой чат: состояние истории, сообщения и ходы.
 * Сервер отдаёт ход целиком (без стриминга); долгий ход отслеживается опросом.
 */

import { api } from "./api.js";
import { CONFIG, createRequestId, isPreviewMode } from "./config.js";
import { canPlay, refreshUsage } from "./auth.js";
import { showToast } from "./app.js";
import { getPendingStoryAction } from "./story-creation.js";
import { byId, el } from "./ui.js";
import { autoImageEnabled, speechButton } from "./extras.js";

const chat = {
    storyId: null,
    game: null,
    messages: [],
    nextBeforeId: null,
    extras: {},
    busy: false,
    loading: false
};

export function getChatState() {
    return chat;
}

function emit() {
    document.dispatchEvent(
        new CustomEvent("rpg:chat-state", {
            detail: { genre: chat.game?.genre }
        })
    );
}

const storyPath = (storyId) => `/api/stories/${storyId}`;

const isCurrent = (storyId) => chat.storyId === storyId;

function scrollToBottom() {
    const list = byId("chat-messages");
    if (list) list.scrollTop = list.scrollHeight;
    updateScrollButton();
}

function updateScrollButton() {
    const list = byId("chat-messages");
    const scrollButton = byId("chat-scroll-down");
    if (!list || !scrollButton) return;

    scrollButton.hidden =
        list.scrollHeight - list.scrollTop - list.clientHeight < 120;
}

async function toggleBookmark(message, control) {
    const storyId = chat.storyId;
    control.disabled = true;

    try {
        const enabled = !message.is_bookmarked;
        await api.patch(
            `${storyPath(storyId)}/messages/${message.id}/bookmark`,
            { enabled }
        );
        message.is_bookmarked = enabled;
        control.textContent = enabled ? "★ В закладках" : "☆ В закладки";
    } catch (error) {
        showToast(error.message, "error");
    } finally {
        control.disabled = false;
    }
}

// Картинки живут, пока открыта игра: в базе они не хранятся.
const illustrations = new Map();
const drawing = new Set();

function addIllustration(node, meta, message) {
    const key = `${chat.storyId}:${message.id}`;
    const source = illustrations.get(key);

    if (source) {
        const image = el("img", "chat-illustration");
        image.src = source;
        image.alt = "Иллюстрация к сцене";
        node.insertBefore(image, meta);
        return;
    }

    const button = el(
        "button",
        "text-link",
        drawing.has(key) ? "Рисую…" : "🖼 Нарисовать"
    );
    button.dataset.draw = "true";
    button.type = "button";
    button.disabled = drawing.has(key);
    button.addEventListener("click", async () => {
        const storyId = chat.storyId;
        drawing.add(key);
        button.disabled = true;
        button.textContent = "Рисую…";

        try {
            const data = await api.post(
                `/api/stories/${encodeURIComponent(storyId)}/illustration`,
                { message_id: message.id },
                { timeout: 90000 }
            );
            illustrations.set(key, data.image);
        } catch (error) {
            showToast(error.message, "error");
        } finally {
            drawing.delete(key);
        }

        // Обновляем только это сообщение, не сбивая прокрутку.
        if (node.isConnected && chat.storyId === storyId) {
            node.replaceWith(renderMessage(message));
        }
    });
    meta.insertBefore(button, meta.lastElementChild);
}

function renderMessage(message) {
    const fromPlayer = message.role === "user";
    const node = el(
        "article",
        `message ${fromPlayer ? "message-user" : "message-assistant"}`
    );

    if (fromPlayer) {
        node.textContent = message.content;
        return node;
    }

    String(message.content || "")
        .split(/\n+/)
        .filter(Boolean)
        .forEach((text) => node.append(el("p", "", text)));

    if (message.id) {
        const meta = el("div", "message-meta");
        meta.append(el("span", "", `Ход ${message.turn_number}`));

        const mark = el(
            "button",
            "text-link",
            message.is_bookmarked ? "★ В закладках" : "☆ В закладки"
        );
        mark.type = "button";
        mark.addEventListener("click", () => toggleBookmark(message, mark));
        meta.append(mark);
        node.append(meta);
        addIllustration(node, meta, message);
        meta.insertBefore(speechButton(message.content), meta.lastElementChild);
    }

    return node;
}

function renderMessages({ keepPosition = false, pending = "" } = {}) {
    const list = byId("chat-messages");
    if (!list) return;

    const fromBottom = list.scrollHeight - list.scrollTop;
    const nodes = [];

    if (chat.nextBeforeId) {
        const more = el("button", "button button-secondary button-full", "Показать ранние ходы");
        more.type = "button";
        more.addEventListener("click", loadOlder);
        nodes.push(more);
    }

    nodes.push(...chat.messages.map(renderMessage));

    // Уже показанные ходы обновляются молча, без надписи под ними.
    if (chat.loading && !chat.messages.length) {
        nodes.push(el("p", "chat-note", "Загружаем историю…"));
    } else if (!chat.messages.length && !pending && chat.game && !chat.game.started) {
        nodes.push(el("p", "chat-note", "Напишите первое действие, чтобы начать приключение."));
    }

    if (pending) {
        nodes.push(renderMessage({ role: "user", content: pending }));
    }

    if (chat.busy) {
        const wait = el("p", "chat-note", "Мастер пишет продолжение…");
        wait.setAttribute("role", "status");
        nodes.push(wait);
    }

    if (!chat.busy && chat.turnError?.storyId === chat.storyId) {
        const failed = el("p", "chat-note", `Ход не отправлен: ${chat.turnError.message}`);
        failed.setAttribute("role", "alert");
        nodes.push(failed);
    }

    list.replaceChildren(...nodes);

    if (keepPosition) {
        list.scrollTop = list.scrollHeight - fromBottom;
        updateScrollButton();
    } else {
        scrollToBottom();
    }
}

function renderHeader() {
    const game = chat.game || {};
    const extras = chat.extras;

    const set = (id, text, hideEmpty = false) => {
        const node = byId(id);
        if (!node) return;
        node.textContent = text;
        if (hideEmpty) node.hidden = !text;
    };

    set("chat-title", game.title || "История");
    set("game-time", game.game_time || "Время не определено");
    set("game-location", game.location || "Местоположение неизвестно");
    set("game-elapsed", extras.elapsed_text || "", true);
    set(
        "game-countdown",
        extras.countdown_text || extras.next_event || "",
        true
    );
    set("game-turn", game.turn_number ? `Ход ${game.turn_number}` : "", true);
}

async function fetchChat(storyId) {
    const [game, history] = await Promise.all([
        api.get(`${storyPath(storyId)}/game`),
        api.get(`${storyPath(storyId)}/messages`, {
            limit: CONFIG.limits.historyPageSize
        })
    ]);

    if (!isCurrent(storyId)) return;

    chat.game = game;
    chat.messages = [...(history?.items || [])].sort(
        (a, b) => Number(a.id) - Number(b.id)
    );
    chat.nextBeforeId = history?.has_more ? history.next_before_id : null;
}

async function loadOlder() {
    const storyId = chat.storyId;
    if (!chat.nextBeforeId || chat.loading) return;

    try {
        const history = await api.get(`${storyPath(storyId)}/messages`, {
            limit: CONFIG.limits.historyPageSize,
            before_id: chat.nextBeforeId
        });
        if (!isCurrent(storyId)) return;

        chat.messages = [...(history?.items || []), ...chat.messages].sort(
            (a, b) => Number(a.id) - Number(b.id)
        );
        chat.nextBeforeId = history?.has_more ? history.next_before_id : null;
        renderMessages({ keepPosition: true });
    } catch (error) {
        showToast(error.message, "error");
    }
}

export async function reloadChat() {
    const storyId = chat.storyId;
    if (!storyId) return;

    chat.loading = true;
    renderMessages();

    try {
        await fetchChat(storyId);
    } catch (error) {
        showToast(error.message, "error");
    } finally {
        if (isCurrent(storyId)) {
            chat.loading = false;
            renderHeader();
            renderMessages();
            emit();
        }
    }
}

async function waitForRequest(storyId, requestId) {
    const deadline = Date.now() + CONFIG.network.requestStatusTimeout;

    while (Date.now() < deadline && isCurrent(storyId)) {
        await new Promise((resolve) =>
            setTimeout(resolve, CONFIG.network.requestStatusInterval)
        );

        const status = await api.get(
            `${storyPath(storyId)}/game/requests/${requestId}`
        );

        if (status.status !== "processing") return status;
    }

    return null;
}

/**
 * Один игровой ход. Возвращает true, если сервер выполнил его.
 */
async function runTurn(endpoint, fields, pendingText) {
    const storyId = chat.storyId;
    if (!storyId || chat.busy || !chat.game) return false;

    const requestId = createRequestId();
    let done = false;

    chat.busy = true;
    chat.turnError = null;
    renderMessages({ pending: pendingText });
    emit();

    try {
        let result = await api.post(
            `${storyPath(storyId)}/game/${endpoint}`,
            { request_id: requestId, ...fields },
            { timeout: CONFIG.network.generationTimeout }
        );

        if (result?.status === "processing") {
            result = await waitForRequest(storyId, requestId);
        }

        done = result?.status === "completed";

        if (!done) {
            showToast("Ход не завершён. Попробуйте ещё раз.", "warning");
        }

        if (done) pendingCheck = null;

        if (result?.scene && isCurrent(storyId)) {
            chat.extras = result.scene;
        }

        for (const award of result?.achievements?.newly_unlocked || []) {
            showToast(`Достижение: ${award.title}`, "achievement", 6000);
        }
    } catch (error) {
        // Связь могла оборваться уже после того, как сервер принял ход.
        if (["TIMEOUT", "NETWORK_ERROR"].includes(error.code)) {
            try {
                const status = await waitForRequest(storyId, requestId);
                done = status?.status === "completed";
            } catch {
                done = false;
            }
        }

        if (!done) {
            // Остаётся в чате, пока игрок не отправит следующий ход.
            chat.turnError = { storyId, message: error.message };
            showToast(error.message, "error");
        }
    }


    try {
        if (isCurrent(storyId)) await fetchChat(storyId);
        await refreshUsage();
    } catch (error) {
        showToast(error.message, "error");
    } finally {
        chat.busy = false;

        if (isCurrent(storyId)) {
            renderHeader();
            renderMessages();
            emit();
        } else if (chat.storyId) {
            reloadChat();
        }
    }

    if (done && isCurrent(storyId) && autoImageEnabled()) {
        const buttons = document.querySelectorAll("#chat-messages [data-draw]");
        buttons[buttons.length - 1]?.click();
    }

    return done;
}

let pendingCheck = null;

export function setCheck(stat) {
    pendingCheck = stat || null;
}

export function getCheck() {
    return pendingCheck;
}

function withCheck(fields) {
    return pendingCheck ? { ...fields, check: pendingCheck } : fields;
}

export function sendAction(text) {
    const action = String(text || "").trim();
    if (!action || !chat.game) return Promise.resolve(false);

    if (!chat.game.started) {
        return runTurn("start", { action }, action);
    }

    return runTurn(
        "action",
        withCheck({ action, expected_revision: chat.game.revision }),
        action
    );
}

export function sendChoice(number) {
    return runTurn(
        "choice",
        withCheck({ choice: number, expected_revision: chat.game?.revision }),
        chat.game?.choices?.[number - 1] || ""
    );
}

export function regenerate() {
    return runTurn(
        "regenerate",
        { expected_revision: chat.game?.revision },
        ""
    );
}

async function openStory(storyId) {
    if (chat.storyId !== storyId) {
        chat.storyId = storyId;
        chat.game = null;
        chat.messages = [];
        chat.nextBeforeId = null;
        chat.extras = {};
        renderHeader();
        emit();
    }

    // Во время хода список перерисует сам runTurn.
    if (chat.busy) return;

    await reloadChat();

    if (!isCurrent(storyId) || !chat.game) return;

    const pending = getPendingStoryAction(storyId);

    if (pending && !chat.game.started) {
        const sent = await sendAction(pending);
        const input = byId("chat-input");
        if (!sent && input) input.value = pending;
    }
}

export function initializeChat() {
    byId("chat-messages")?.addEventListener("scroll", updateScrollButton);
    byId("chat-scroll-down")?.addEventListener("click", scrollToBottom);

    document.addEventListener("rpg:page", (event) => {
        const storyId = document.documentElement.dataset.activeStory;

        if (event.detail?.page === "chat" && storyId && canPlay() && !isPreviewMode()) {
            openStory(storyId);
        }
    });
}
