"use strict";

/**
 * Полный экран и вход по коду из бота (браузер и программа для ПК).
 */

import { CONFIG } from "./config.js";
import { getWebToken, setWebToken } from "./webtoken.js";
import { el } from "./ui.js";

const inTelegram = () => Boolean(globalThis.Telegram?.WebApp?.initData);

function iconButton(text, label, handler) {
    const node = el("button", "icon-button screen-button", text);
    node.type = "button";
    node.title = label;
    node.setAttribute("aria-label", label);
    node.addEventListener("click", handler);
    return node;
}

function fullscreenControl() {
    const app = globalThis.Telegram?.WebApp;

    if (inTelegram() && app.isVersionAtLeast?.("8.0")) {
        return () => (app.isFullscreen ? app.exitFullscreen?.() : app.requestFullscreen?.());
    }

    if (!document.fullscreenEnabled) return null;

    return () => (document.fullscreenElement
        ? document.exitFullscreen()
        : document.documentElement.requestFullscreen()).catch(() => {});
}

/** Полный экран по желанию (кнопка на карте). */
export function setFullscreen(on) {
    const app = globalThis.Telegram?.WebApp;
    const active = inTelegram() ? Boolean(app?.isFullscreen) : Boolean(document.fullscreenElement);

    if (active !== on) fullscreenControl()?.();
}

function loginDialog() {
    const dialog = el("dialog", "sheet-dialog panel");
    dialog.setAttribute("aria-label", "Вход в игру");
    const input = el("input", "coop-input");
    input.placeholder = "XXXXX-XXXXX";
    input.maxLength = 11;
    input.autocomplete = "one-time-code";
    const status = el("p", "sheet-line");
    const submit = el("button", "button button-primary", "Войти");
    submit.type = "button";
    const close = el("button", "button button-secondary", "Закрыть");
    close.type = "button";
    close.addEventListener("click", () => dialog.close());

    submit.addEventListener("click", async () => {
        submit.disabled = true;
        status.textContent = "Проверяю…";

        try {
            const response = await fetch(`${location.origin}/api/login`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ code: input.value }),
                signal: AbortSignal.timeout(CONFIG.network.startupTimeout)
            });
            const result = await response.json();

            if (!result.success) throw new Error(result.error?.message || "Не получилось войти.");
            if (!setWebToken(result.data.token)) throw new Error("Браузер не даёт сохранить вход.");
            location.reload();
        } catch (error) {
            status.textContent = error.message;
            submit.disabled = false;
        }
    });

    dialog.append(el("h2", "", "Вход в игру"),
        el("p", "sheet-line", "Открой своего бота в Telegram, отправь команду /login и введи код сюда. Код действует 5 минут."),
        input, submit, status, close);
    document.body.append(dialog);

    return dialog;
}

export function initializeScreen() {
    const bar = document.querySelector(".topbar-actions");
    if (!bar) return;

    const toggle = fullscreenControl();
    if (toggle) bar.prepend(iconButton("⛶", "Во весь экран", toggle));

    if (inTelegram()) return;

    if (getWebToken()) {
        bar.prepend(iconButton("⎋", "Выйти из аккаунта", () => {
            if (!window.confirm("Выйти из аккаунта на этом устройстве?")) return;
            setWebToken("");
            location.reload();
        }));
        document.getElementById("profile-shop")?.setAttribute("hidden", "");
        return;
    }

    const dialog = loginDialog();
    const login = el("button", "button button-primary screen-login", "Войти");
    login.type = "button";
    login.addEventListener("click", () => dialog.showModal());
    bar.prepend(login);

    if (new URLSearchParams(location.search).get("app") === "desktop") dialog.showModal();
}
