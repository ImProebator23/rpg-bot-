"use strict";

/**
 * Страницы (карта, конструктор, библиотека, офлайн) открываются поверх игры.
 * Игра не перезагружается, кнопка «Назад» возвращает туда, где был игрок.
 */

import { el } from "./ui.js";

const PAGES = { world: "Мир на карте", studio: "Конструктор", library: "Библиотека законов", offline: "Игра без интернета" };

let dialog = null;

function close() {
    dialog.close();
    dialog.querySelector("iframe").remove();
}

export function openPage(href) {
    const url = new URL(href, window.location.href);
    const name = url.pathname.split("/").pop();

    if (!dialog) {
        dialog = el("dialog", "page-frame");
        const bar = el("div", "page-frame-bar");
        const back = el("button", "button button-secondary", "← Назад");
        back.type = "button";
        back.addEventListener("click", close);
        bar.append(back, el("strong", "", ""));
        dialog.append(bar);
        dialog.addEventListener("cancel", (event) => {
            event.preventDefault();
            close();
        });
        document.body.append(dialog);
    }

    dialog.querySelector("iframe")?.remove();
    dialog.querySelector("strong").textContent = PAGES[name] || "";

    const frame = el("iframe");
    frame.title = PAGES[name] || "Страница игры";
    frame.src = url.href;
    dialog.append(frame);
    if (!dialog.open) dialog.showModal();
}

export function initializeFrames() {
    document.addEventListener("click", (event) => {
        const link = event.target.closest?.("a[href]");
        if (!link || event.ctrlKey || event.metaKey) return;

        const url = new URL(link.getAttribute("href"), window.location.href);
        if (url.origin !== window.location.origin || !(url.pathname.split("/").pop() in PAGES)) return;

        event.preventDefault();
        openPage(url.href);
    });
}
