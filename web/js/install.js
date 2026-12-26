"use strict";

/** Установка игры: две программы для ПК и значок на телефоне (PWA). */

import { el } from "./ui.js";
import { getTelegram, isTelegramApp } from "./telegram.js";

const RELEASE = "https://github.com/ImProebator23/rpg-bot-/releases/download/desktop-latest";

let dialog = null;
let prompt = null;

window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    prompt = event;
});

function openOutside(url) {
    const telegram = getTelegram();

    if (isTelegramApp() && typeof telegram?.openLink === "function") telegram.openLink(url);
    else window.open(url, "_blank", "noopener");
}

function button(text, handler) {
    const node = el("button", "button button-secondary", text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
}

function phone() {
    const nodes = [el("h3", "", "📱 На телефон")];

    if (isTelegramApp()) {
        nodes.push(
            el("p", "sheet-line", "Из Telegram значок поставить нельзя. Открой игру в браузере телефона, потом нажми «Установить» там."),
            button("Открыть игру в браузере", () => openOutside(window.location.origin + "/")),
            el("p", "sheet-line", "Для входа в браузере отправь боту команду /login и введи код.")
        );
    } else if (prompt) {
        nodes.push(button("Установить на это устройство", async () => {
            await prompt.prompt();
            prompt = null;
            dialog.close();
        }));
    } else {
        nodes.push(
            el("p", "sheet-line", "Android: в меню браузера выбери «Установить приложение» или «Добавить на главный экран»."),
            el("p", "sheet-line", "iPhone: в Safari нажми «Поделиться», затем «На экран Домой».")
        );
    }

    return nodes;
}

export function openInstall() {
    if (!dialog) {
        dialog = el("dialog", "sheet-dialog panel");
        dialog.setAttribute("aria-label", "Установить игру");
        dialog.append(el("h2", "", "⬇️ Установить игру"), el("div", "sheet-body"),
            button("Закрыть", () => dialog.close()));
        document.body.append(dialog);
    }

    dialog.querySelector(".sheet-body").replaceChildren(
        el("h3", "", "💻 На компьютер с Windows"),
        button("Скачать онлайн-версию (.exe)", () => openOutside(`${RELEASE}/PathRPG-online.exe`)),
        el("p", "sheet-line", "Отвечает ИИ, нужен интернет. Истории те же, что в Telegram, после входа по коду /login."),
        button("Скачать офлайн-версию (.exe)", () => openOutside(`${RELEASE}/PathRPG-offline.exe`)),
        el("p", "sheet-line", "Работает без интернета: сценарный рассказчик, карта, конструктор и библиотека."),
        el("p", "sheet-line", "Программа не подписана платным сертификатом, поэтому Windows может предупредить. Нажми «Подробнее», затем «Выполнить в любом случае»."),
        ...phone()
    );
    dialog.showModal();
}

export function initializeInstall() {
    document.addEventListener("click", (event) => {
        if (event.target.closest?.("[data-install]")) openInstall();
    });
}
