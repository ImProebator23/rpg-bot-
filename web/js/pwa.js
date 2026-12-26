"use strict";

/** Сохраняет игру на устройстве, чтобы она открывалась без интернета. */

export function registerOffline() {
    if (!("serviceWorker" in navigator) || window.location.protocol === "app:") return;

    navigator.serviceWorker.register("./sw.js").catch(() => {
        // Некоторые встроенные браузеры это запрещают: онлайн-игра не страдает.
    });
}
