"use strict";

/**
 * Общие помощники интерфейса. Только безопасное создание DOM.
 */

export const byId = (id) => document.getElementById(id);

export function el(tag, className = "", text = "") {
    const node = document.createElement(tag);

    if (className) node.className = className;
    if (text !== "" && text !== null && text !== undefined) {
        node.textContent = String(text);
    }

    return node;
}

export function button(text, handler, variant = "secondary") {
    const node = el("button", `button button-${variant}`, text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
}

export function formatDate(value) {
    const date = new Date(value);

    if (!value || Number.isNaN(date.getTime())) return "";

    return date.toLocaleString("ru-RU", {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit"
    });
}

export function openModal(title) {
    document.querySelector("[data-ui-modal]")?.remove();

    const backdrop = el("div", "modal-backdrop");
    backdrop.dataset.uiModal = "true";

    const card = el("div", "modal-card modal-wide");
    card.setAttribute("role", "dialog");
    card.setAttribute("aria-modal", "true");
    card.setAttribute("aria-label", title);

    const header = el("div", "modal-header");
    header.append(el("h3", "", title));

    const body = el("div", "modal-body");
    const footer = el("div", "modal-footer");

    function onKey(event) {
        if (event.key === "Escape") close();
    }

    function close() {
        backdrop.remove();
        document.removeEventListener("keydown", onKey);
    }

    backdrop.addEventListener("click", (event) => {
        if (event.target === backdrop) close();
    });
    document.addEventListener("keydown", onKey);
    window.addEventListener("hashchange", close, { once: true });

    footer.append(button("Закрыть", close));
    card.append(header, body, footer);
    backdrop.append(card);
    document.body.append(backdrop);

    return { body, close };
}
