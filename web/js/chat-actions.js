"use strict";

/**
 * Ввод действий, варианты выбора, перегенерация и бросок D20.
 */

import { getChatState, sendAction, sendChoice, regenerate } from "./chat.js";
import { haptic } from "./telegram.js";
import { byId, el } from "./ui.js";

function rollD20() {
    // Отбрасываем хвост диапазона, чтобы все грани выпадали равновероятно.
    const buffer = new Uint32Array(1);
    const limit = Math.floor(0x100000000 / 20) * 20;

    do {
        crypto.getRandomValues(buffer);
    } while (buffer[0] >= limit);

    return (buffer[0] % 20) + 1;
}

// Варианты свёрнуты, чтобы текст истории занимал почти весь экран.
let choicesOpen = false;

function resizeInput() {
    const input = byId("chat-input");
    if (!input) return;

    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight + 2, 180)}px`;
}

function updateControls() {
    const { game, busy, loading } = getChatState();

    const ready = Boolean(game && !busy && !loading && !game.processing);
    const canType = ready && Boolean(game.can_start || game.can_custom_action);

    const input = byId("chat-input");
    const send = byId("chat-send");

    if (input) {
        input.disabled = !canType;
        input.placeholder = game?.archived
            ? "История в архиве"
            : "Что ты сделаешь?";
    }

    if (send) send.disabled = !canType || !input?.value.trim();

    const dice = byId("chat-dice");
    if (dice) dice.disabled = !canType;

    const again = byId("chat-regenerate");
    if (again) again.disabled = !ready || !game.can_regenerate;

    const choices = byId("chat-choices");

    if (choices) {
        choices.replaceChildren();

        if (ready && game.can_choose && game.choices.length) {
            const toggle = el(
                "button",
                "button button-secondary chat-choices-toggle",
                choicesOpen
                    ? "Скрыть варианты ▾"
                    : `Варианты действий (${game.choices.length}) ▴`
            );
            toggle.type = "button";
            toggle.setAttribute("aria-expanded", String(choicesOpen));
            toggle.addEventListener("click", () => {
                choicesOpen = !choicesOpen;
                haptic("selection");
                updateControls();
            });
            choices.append(toggle);
        }

        if (ready && game.can_choose && choicesOpen) {
            game.choices.forEach((text, index) => {
                const option = el("button", "button button-secondary", `${index + 1}. ${text}`);
                option.type = "button";
                option.addEventListener("click", () => {
                    haptic("selection");
                    choicesOpen = false;
                    sendChoice(index + 1);
                });
                choices.append(option);
            });
        }
    }
}

async function submit() {
    const input = byId("chat-input");
    const text = input?.value.trim();

    if (!text || byId("chat-send")?.disabled) return;

    haptic("light");
    input.value = "";
    resizeInput();

    const sent = await sendAction(text);

    // Неотправленный текст возвращаем игроку.
    if (!sent && !input.value) {
        input.value = text;
        resizeInput();
        updateControls();
    }
}

export function initializeChatActions() {
    const input = byId("chat-input");

    input?.addEventListener("input", () => {
        resizeInput();
        const send = byId("chat-send");
        if (send) send.disabled = input.disabled || !input.value.trim();
    });

    input?.addEventListener("keydown", (event) => {
        const desktop = window.matchMedia("(pointer: fine)").matches;

        if (event.key === "Enter" && !event.shiftKey && !event.isComposing && desktop) {
            event.preventDefault();
            submit();
        }
    });

    byId("chat-send")?.addEventListener("click", submit);
    byId("chat-regenerate")?.addEventListener("click", () => regenerate());

    byId("chat-dice")?.addEventListener("click", () => {
        const value = rollD20();
        const prefix = `[Бросок D20: ${value}] `;
        const rest = input.value.replace(/^\[Бросок D20: \d+\]\s*/, "");

        input.value = (prefix + rest).slice(0, input.maxLength);
        haptic("medium");
        input.dispatchEvent(new Event("input"));
        input.focus();
    });

    document.addEventListener("rpg:chat-state", updateControls);
}
