"use strict";

/** Главное меню при входе в игру: поверх вращающегося глобуса. */

import { el } from "./ui.js";
import { createGlobe, loadWorld } from "./globe.js";
import { depthOn, toggleDepth } from "./depth.js";
import { openPage } from "./frames.js";
import { openInstall } from "./install.js";

const KEY = "path_rpg_v4_start";

let screen = null;
let globe = null;

function seen() {
    try {
        return sessionStorage.getItem(KEY) === "seen";
    } catch {
        return false;
    }
}

function close() {
    screen.hidden = true;
    globe?.stop();

    try {
        sessionStorage.setItem(KEY, "seen");
    } catch {
        // Меню просто появится снова при следующем открытии.
    }
}

function item(icon, title, note, handler) {
    const node = el("button", "start-item");
    node.type = "button";
    const text = el("span", "start-text");
    text.append(el("strong", "", title), el("small", "", note));
    node.append(el("span", "start-icon", icon), text, el("span", "start-arrow", "›"));
    node.addEventListener("click", handler);
    return node;
}

function go(hash) {
    close();
    window.location.hash = hash;
}

function build() {
    screen = el("section", "start-screen");
    screen.setAttribute("aria-label", "Главное меню");

    const canvas = el("canvas", "start-globe");
    const menu = el("div", "start-menu");
    const depth = item("🧊", "", "Объёмный глобус и эффекты", () => {
        toggleDepth();
        label();
    });
    const label = () => {
        depth.querySelector("strong").textContent = depthOn() ? "3D: включено" : "3D: выключено";
    };

    menu.append(
        el("h2", "", "Путь: Бесконечная RPG"),
        item("▶️", "Продолжить", "Твои истории и приключения", () => go("stories")),
        item("✨", "Новая история", "Выбери жанр и мир", () => go("create")),
        item("🌍", "Мир на карте", "Глобус, страны и их конституции", () => openPage("./world")),
        item("🏛", "Конструктор", "Свои конституции и организации", () => openPage("./studio")),
        item("📖", "Библиотека законов", "Конституции разных эпох", () => openPage("./library")),
        item("📴", "Игра без интернета", "Сценарный рассказчик на устройстве", () => openPage("./offline")),
        item("⬇️", "Установить игру", "На компьютер или телефон", openInstall),
        item("⚙️", "Настройки", "Темы, звук и текст", () => go("settings")),
        depth,
        item("✖️", "Закрыть меню", "Перейти на главную страницу", close)
    );
    label();
    screen.append(canvas, menu);
    document.body.append(screen);

    loadWorld().then((world) => {
        globe = createGlobe(canvas, world, { spin: true });
        if (screen.hidden) globe.stop();
    }).catch(() => {
        // Без карты меню остаётся на тёмном фоне.
    });
}

export function openStart() {
    if (!screen) build();
    screen.hidden = false;
    globe?.start();
}

export function initializeStart() {
    document.addEventListener("click", (event) => {
        if (event.target.closest?.("[data-start]")) openStart();
    });

    // Приглашения и ссылки с адресом раздела открываются сразу.
    const hash = window.location.hash.slice(1);
    if (!seen() && (!hash || hash === "home" || hash.startsWith("tgWebApp"))) openStart();
}
