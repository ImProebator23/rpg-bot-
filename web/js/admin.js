"use strict";

/**
 * Панель администратора: статистика и коды приглашения.
 * Права проверяет сервер на каждом запросе.
 */

import { api } from "./api.js";
import { isPreviewMode } from "./config.js";
import { isAdmin } from "./auth.js";
import { showToast } from "./app.js";
import { byId, el, button, formatDate } from "./ui.js";

let freshCode = "";

function panel(title, ...children) {
    const node = el("div", "panel");
    node.append(el("h3", "", title), ...children);
    return node;
}

function facts(entries) {
    const list = el("div", "list-stack");

    for (const [label, value] of entries) {
        const line = el("div", "list-row");
        line.append(el("span", "", label), el("strong", "", value ?? "—"));
        list.append(line);
    }

    return list;
}

function numberField(id, label, value, max) {
    const field = el("div", "field");
    const caption = el("label", "", label);
    caption.htmlFor = id;

    const input = el("input");
    input.id = id;
    input.type = "number";
    input.min = "1";
    input.max = String(max);
    input.value = String(value);

    field.append(caption, input);
    return { field, input };
}

function inviteCreator() {
    const uses = numberField("invite-uses", "Количество активаций", 1, 1000);
    const days = numberField("invite-days", "Срок действия, дней", 7, 365);

    const create = button("Создать код", async () => {
        create.disabled = true;

        try {
            const result = await api.post("/api/admin/invites", {
                max_uses: Number(uses.input.value),
                expiration_days: Number(days.input.value),
                confirmed: true
            });
            freshCode = result.code;
            await loadAdmin();
        } catch (error) {
            showToast(error.message, "error");
            create.disabled = false;
        }
    }, "primary");

    const node = panel("Новый код приглашения", uses.field, days.field, create);

    if (freshCode) {
        const copy = button("Скопировать", async () => {
            try {
                await navigator.clipboard.writeText(freshCode);
                showToast("Код скопирован", "success");
            } catch {
                showToast("Выделите код и скопируйте вручную", "warning");
            }
        });

        node.append(
            el("p", "muted", "Код показывается только один раз:"),
            el("p", "invite-code", freshCode),
            copy
        );
    }

    return node;
}

function inviteList(items) {
    const list = el("div", "list-stack");

    if (!items.length) {
        list.append(el("p", "muted", "Кодов пока нет."));
    }

    for (const item of items) {
        const line = el("div", "list-row");
        line.append(el(
            "div",
            "",
            `…${item.code_hint} · ${item.used_count}/${item.max_uses} · ${item.status} · до ${formatDate(item.expires_at)}`
        ));

        if (item.available) {
            const revoke = button("Отозвать", async () => {
                if (!window.confirm("Отозвать этот код?")) return;

                revoke.disabled = true;

                try {
                    await api.post(`/api/admin/invites/${item.id}/revoke`, { confirmed: true });
                    await loadAdmin();
                } catch (error) {
                    showToast(error.message, "error");
                    revoke.disabled = false;
                }
            }, "danger");
            line.append(revoke);
        }

        list.append(line);
    }

    return panel("Последние коды", list);
}

async function loadAdmin() {
    const container = byId("admin-content");
    if (!container || !isAdmin()) return;

    const [dashboard, server, invites] = await Promise.allSettled([
        api.get("/api/admin/dashboard"),
        api.get("/api/admin/server"),
        api.get("/api/admin/invites", { limit: 20 })
    ]);

    const nodes = [inviteCreator()];

    if (dashboard.status === "fulfilled") {
        const { players = {}, stories = {}, ai = {}, world = {} } = dashboard.value;

        nodes.push(panel("Статистика", facts([
            ["Игроков всего", players.total],
            ["С доступом", players.with_access],
            ["Ожидают доступа", players.waiting_access],
            ["Историй", stories.total],
            ["Ходов", stories.total_turns],
            ["Сообщений", world.messages],
            ["Запросов к ИИ сегодня", ai.used_today],
            ["Ошибок ИИ сегодня", ai.failed]
        ])));
    }

    if (server.status === "fulfilled") {
        const data = server.value;

        nodes.push(panel("Сервер", facts([
            ["Версия", data.application?.version],
            ["База данных", data.database?.available ? "доступна" : "недоступна"],
            ["ИИ", data.ai?.enabled ? "включён" : "выключен"],
            ["Общий дневной лимит ИИ", data.ai?.global_daily_limit],
            ["Регистрация", data.registration?.open ? "открыта" : "закрыта"],
            ["Техработы", data.registration?.maintenance ? "да" : "нет"]
        ])));
    }

    if (invites.status === "fulfilled") {
        nodes.push(inviteList(invites.value.items || []));
    }

    const failed = [dashboard, server, invites].find((item) => item.status === "rejected");

    if (failed) {
        nodes.push(panel(
            "Ошибка загрузки",
            el("p", "", failed.reason.message),
            button("Повторить", loadAdmin)
        ));
    }

    container.className = "admin-stack";
    container.replaceChildren(...nodes);
}

export function initializeAdmin() {
    document.addEventListener("rpg:page", (event) => {
        if (event.detail?.page === "admin") {
            if (!isPreviewMode()) loadAdmin();
        } else {
            freshCode = "";
        }
    });
}
