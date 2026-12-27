"use strict";

/**
 * Ввод действий, варианты выбора, перегенерация и бросок D20.
 */

import {
    getChatState, sendAction, sendChoice, regenerate, setCheck, getCheck
} from "./chat.js";
import { showToast } from "./app.js";
import { haptic } from "./telegram.js";
import { byId, el } from "./ui.js";

// Бросок делает сервер: здесь только выбор характеристики для проверки.
const CHECKS = [
    [null, "🎲", ""],
    ["strength", "🎲 Сила", "силы"],
    ["agility", "🎲 Ловк.", "ловкости"],
    ["intellect", "🎲 Инт.", "интеллекта"]
];

function showCheck() {
    const dice = byId("chat-dice");
    if (!dice) return;

    const [stat, label] = CHECKS.find(([key]) => key === getCheck()) || CHECKS[0];
    dice.textContent = label;
    dice.classList.toggle("is-active", Boolean(stat));
    dice.setAttribute("aria-pressed", String(Boolean(stat)));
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
    showCheck();

    const again = byId("chat-regenerate");
    if (again) again.disabled = !ready || !game.can_regenerate;

    const choices = byId("chat-choices");

    if (choices) {
        choices.replaceChildren();

        // Рядом с картой на широком экране варианты стоят справа и всегда открыты.
        const aside = byId("page-chat")?.classList.contains("has-map") &&
            window.matchMedia("(min-width: 1100px)").matches;

        if (ready && game.can_choose && game.choices.length && !aside) {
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

        if (ready && game.can_choose && (choicesOpen || aside)) {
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
        const index = CHECKS.findIndex(([key]) => key === getCheck());
        const [stat, , name] = CHECKS[(index + 1) % CHECKS.length];

        setCheck(stat);
        showCheck();
        haptic("medium");
        showToast(
            stat ? `Следующее действие пройдёт проверку ${name} (D20)` : "Без проверки",
            "info"
        );
    });

    document.addEventListener("rpg:chat-state", updateControls);
    document.addEventListener("rpg:layout", updateControls);
}
