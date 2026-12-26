"use strict";

/** Общее для отдельных страниц: стрелка «Назад», точки, офлайн-копия. */

import { punctuate } from "./punctuate.js";
import { registerOffline } from "./pwa.js";

export const framed = window.self !== window.top;

export function startPage() {
    registerOffline();
    punctuate(document.body);

    for (const link of document.querySelectorAll("[data-back]")) {
        // Внутри игры есть своя кнопка «Назад», она ничего не перезагружает.
        if (framed) {
            link.hidden = true;
            // Разделитель после скрытой ссылки не должен висеть в начале строки.
            if (link.nextSibling?.nodeType === Node.TEXT_NODE) link.nextSibling.textContent = "";
            continue;
        }

        link.addEventListener("click", (event) => {
            if (window.history.length > 1 && document.referrer.startsWith(window.location.origin)) {
                event.preventDefault();
                window.history.back();
            }
        });
    }
}
