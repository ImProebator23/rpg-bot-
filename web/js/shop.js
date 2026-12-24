"use strict";

/**
 * Магазин: платные темы и особые герои.
 */

import { api } from "./api.js";
import { getTelegram } from "./telegram.js";
import { showToast } from "./app.js";
import { byId, el } from "./ui.js";

const STORAGE_KEY = "path_rpg_v4_premium";

const HEROES = {
    hero_mage: {
        title: "Изгнанный архимаг",
        description: "Мой герой — архимаг, изгнанный из Академии за запретный эксперимент. " +
            "Половина силы запечатана в треснувшем посохе, за ним следят бывшие ученики.",
        action: "Я просыпаюсь в придорожной таверне и понимаю, что печать на посохе треснула ещё сильнее."
    },
    hero_agent: {
        title: "Агент без памяти",
        description: "Мой герой — оперативник, потерявший память. Навыки остались, имя и задание — нет. " +
            "Кто-то очень не хочет, чтобы он вспомнил.",
        action: "Я открываю глаза в номере дешёвой гостиницы. На столе три паспорта и заряженный телефон."
    }
};

let dialog = null;
let busy = false;

function stored() {
    try {
        return localStorage.getItem(STORAGE_KEY) || "";
    } catch {
        return "";
    }
}

function applyPremium(id) {
    if (id) document.documentElement.dataset.premium = id;
    else delete document.documentElement.dataset.premium;

    try {
        localStorage.setItem(STORAGE_KEY, id);
    } catch {
        // Тема применится только до перезагрузки.
    }
}

function button(text, handler, disabled = false) {
    const node = el("button", "button button-secondary", text);
    node.type = "button";
    node.disabled = disabled;
    node.addEventListener("click", handler);
    return node;
}

function playHero(id) {
    const hero = HEROES[id];
    const fill = (field, value) => {
        const node = byId(field);
        if (!node) return;
        node.value = value;
        node.dispatchEvent(new Event("input", { bubbles: true }));
    };

    dialog.close();
    window.location.hash = "create";
    fill("story-title", hero.title);
    fill("story-description", hero.description);
    fill("story-action", hero.action);
}

async function run(action) {
    if (busy) return;
    busy = true;

    try {
        await action();
    } catch (error) {
        showToast(error.message, "error");
    } finally {
        busy = false;
    }
}

function pay(item) {
    return run(async () => {
        const telegram = getTelegram();

        if (!telegram?.openInvoice) {
            showToast("Оплата доступна только внутри Telegram", "warning");
            return;
        }

        const { link } = await api.post(`/api/shop/${item}/invoice`, {});

        telegram.openInvoice(link, (status) => {
            if (status !== "paid") return;
            showToast("Оплачено. Покупка появится через несколько секунд.", "success");
            setTimeout(load, 3000);
        });
    });
}

function render(data) {
    const body = dialog.querySelector(".sheet-body");

    body.replaceChildren(el("p", "sheet-line", `Бонусные звёзды за приглашения: ${data.bonus}`));

    for (const item of data.items) {
        const row = el("div", "sheet-item");
        const actions = el("div", "sheet-actions");
        row.append(el("strong", "", item.title));

        if (item.owned && item.kind === "theme") {
            const active = stored() === item.id;
            actions.append(button(active ? "Выключить" : "Включить", () => {
                applyPremium(active ? "" : item.id);
                render(data);
            }));
        } else if (item.owned) {
            actions.append(button("Играть этим героем", () => playHero(item.id)));
        } else {
            actions.append(button(`За бонусы: ${item.price}`, () => run(async () => {
                render(await api.post(`/api/shop/${item.id}/redeem`, {}));
            }), data.bonus < item.price));

            if (data.stars_enabled) {
                actions.append(button(`Купить за ${item.price} ⭐`, () => pay(item.id)));
            }
        }

        row.append(actions);
        body.append(row);
    }
}

async function load() {
    try {
        render(await api.get("/api/shop"));
    } catch (error) {
        dialog.querySelector(".sheet-body").replaceChildren(el("p", "sheet-line", error.message));
    }
}

function open() {
    if (!dialog) {
        dialog = el("dialog", "sheet-dialog panel");
        dialog.setAttribute("aria-label", "Магазин");
        dialog.append(el("h2", "", "Магазин"), el("div", "sheet-body"),
            button("Закрыть", () => dialog.close()));
        document.body.append(dialog);
    }

    dialog.querySelector(".sheet-body").replaceChildren(el("p", "sheet-line", "Загрузка…"));
    dialog.showModal();
    load();
}

export function initializeShop() {
    const saved = stored();
    if (saved) document.documentElement.dataset.premium = saved;

    byId("profile-shop")?.addEventListener("click", open);
}
