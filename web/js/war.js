"use strict";

/**
 * Стратегия стран: секретные приказы, разведка, депеши.
 * Сервер присылает игроку только то, что ему положено видеть.
 */

import { api } from "./api.js";
import { CONFIG } from "./config.js";
import { showToast } from "./app.js";
import { el } from "./ui.js";

const POLL_MS = 8000;
const STAT_TITLES = {
    army: "Армия", economy: "Экономика", intel: "Разведка",
    counter: "Контрразведка", stability: "Стабильность", prestige: "Авторитет"
};
const RULES = [
    "Каждый игрок ведёт свою страну. Вводную задаёт история владельца комнаты.",
    "Ход: все отдают приказы ведомствам. Когда готовы все, мастер считает их одновременно. Владелец может рассчитать ход раньше.",
    "Приказы секретны. Все видят только новости и публичные заявления, свой закрытый доклад видишь только ты.",
    "Чужие планы узнают двумя путями: дипломатией (депеши, по желанию адресата) или разведкой.",
    "Разведка: выбери цель. Сервер бросает D20, учитывая твою разведку и чужую контрразведку: полный перехват, обрывки, ничего или провал агентуры.",
    "Депеша видна только тебе и получателю. Обещания в депешах никто не обязан выполнять.",
    "Действия ограничены силами, деньгами и временем. Показатели меняются максимум на 10 за ход.",
    "Мастер это ИИ. Сервер скрывает чужие приказы, но пересказ своими словами он отследить не может."
];

let dialog = null;
let data = null;
let reference = null;
let formKey = "";
let timer = null;
let busy = false;

function button(text, handler) {
    const node = el("button", "button button-secondary", text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
}

function path(tail = "") {
    return `/api/war/${encodeURIComponent(data.story_id)}${tail}`;
}

function field(label, node) {
    const wrap = el("label", "war-field");
    wrap.append(el("span", "", label), node);
    return wrap;
}

function area(limit, placeholder) {
    const node = el("textarea", "coop-input");
    node.rows = 2;
    node.maxLength = limit;
    node.placeholder = placeholder;
    return node;
}

function select(options) {
    const node = el("select", "coop-input");

    for (const [value, text] of options) {
        const option = el("option", "", text);
        option.value = value;
        node.append(option);
    }

    return node;
}

function block(title, open, ...nodes) {
    const node = el("details", "war-block");
    node.open = open;
    node.append(el("summary", "", title), ...nodes);
    return node;
}

async function run(action) {
    if (busy) return;
    busy = true;
    dialog.classList.add("is-busy");

    try {
        await action();
    } catch (error) {
        showToast(error.message, "error");
    } finally {
        busy = false;
        dialog.classList.remove("is-busy");
    }
}

function post(tail, body) {
    return api.post(path(tail), body, { timeout: CONFIG.network.generationTimeout });
}

function countryForm() {
    const countries = select(reference.countries.map((item) =>
        [item.code, `${item.flag} ${item.name}`]));
    const name = el("input", "coop-input");
    name.placeholder = "Название своей страны";
    name.maxLength = 30;

    const info = el("p", "sheet-line");
    const describe = () => {
        const item = reference.countries.find(({ code }) => code === countries.value);
        name.hidden = item.code !== "custom";
        info.textContent = `Глава: ${item.head}. ` +
            Object.entries(item.offices)
                .map(([key, value]) => `${reference.sections[key]}: ${value}`)
                .join(". ");
    };
    countries.addEventListener("change", describe);
    if (data.me) countries.value = data.me.country;
    describe();

    return [field("Твоя страна", countries), name, info,
        button(data.me ? "Сменить страну" : "Занять страну", () => run(async () => {
            update(await post("/country", { country: countries.value, name: name.value }));
        }))];
}

function ordersForm() {
    const mine = reference.countries.find(({ code }) => code === data.me.country);
    const inputs = {};

    const nodes = Object.entries(reference.sections).map(([key, title]) => {
        inputs[key] = area(800, `Приказ: ${mine.offices[key]}`);
        inputs[key].value = data.me.orders[key] || "";
        return block(title, key === "army", inputs[key]);
    });

    const statement = area(500, "Увидят все игроки после расчёта хода");
    statement.value = data.me.orders.statement || "";

    const target = select([["", "Не вести разведку"],
        ...data.players.filter((player) => !player.you)
            .map((player) => [player.country, `${player.flag} ${player.name}`])]);
    target.value = data.me.orders.target || "";

    return [
        el("h3", "", `Приказы на ход ${data.turn}`),
        ...nodes,
        field("🕵️ Цель разведки", target),
        field("📢 Публичное заявление", statement),
        button("Отдать приказы", () => run(async () => {
            const orders = {};
            for (const [key, input] of Object.entries(inputs)) orders[key] = input.value;

            update(await post("/orders", {
                turn: data.turn, orders, statement: statement.value, target: target.value
            }));
            showToast("Приказы приняты. Их видишь только ты.", "success");
        }))
    ];
}

function dispatchForm() {
    const to = select([...data.players.filter((player) => !player.you)
        .map((player) => [player.country, `${player.flag} ${player.name} (тайно)`]),
    ["all", "Всем открыто"]]);
    const text = area(500, "Например: предлагаем переговоры. Что вы делаете у границы?");

    return block("✉️ Дипломатическая депеша", false, field("Кому", to), text,
        button("Отправить депешу", () => run(async () => {
            if (!text.value.trim()) return;
            update(await post("/message", { country: to.value, text: text.value }));
            text.value = "";
            showToast("Депеша отправлена", "success");
        })));
}

function roomControls() {
    const nodes = [];

    if (data.is_owner) {
        nodes.push(button("🔗 Скопировать приглашение", () => run(async () => {
            const room = await api.get(`/api/coop/${encodeURIComponent(data.story_id)}`);
            const link = room.link || room.code;

            try {
                await navigator.clipboard.writeText(link);
                showToast("Приглашение скопировано", "success");
            } catch {
                showToast(link, "info");
            }
        })));
    }

    nodes.push(button(data.is_owner ? "Удалить комнату и партию" : "Выйти из комнаты", () => {
        if (!window.confirm("Точно выйти? Восстановить партию будет нельзя.")) return;

        run(async () => {
            await api.post(`/api/coop/${encodeURIComponent(data.story_id)}/leave`, {});
            dialog.close();
        });
    }));

    return block("⚙️ Комната", data.status !== "active", ...nodes);
}

// Формы строятся заново только при смене этапа, чтобы не стирать набранное.
function renderForms() {
    const key = [data.status, data.turn, data.me?.country,
        data.players.map((player) => player.country).join()].join("|");
    if (key === formKey) return;
    formKey = key;

    const forms = dialog.querySelector(".war-forms");
    const nodes = [];

    if (data.status === "none" && !data.is_owner) {
        nodes.push(el("p", "sheet-line", "Жди: владелец комнаты создаёт партию."));
    } else if (data.status !== "active" || !data.me) {
        nodes.push(...countryForm());

        if (data.is_owner && data.status === "lobby") {
            nodes.push(button("Начать партию", () => run(async () => {
                update(await post("/start", {}));
            })));
        }
    } else {
        nodes.push(...ordersForm(), dispatchForm());

        if (data.is_owner) {
            nodes.push(button("Рассчитать ход сейчас", () => run(async () => {
                update(await post("/resolve", { turn: data.turn }));
            })));
        }
    }

    forms.replaceChildren(...nodes, roomControls());
}

function renderState() {
    const state = dialog.querySelector(".war-state");
    const nodes = [
        el("h2", "", `🌍 ${data.title}`),
        el("p", "sheet-line", data.status === "active"
            ? `Ход ${data.turn}${data.game_date ? ` · ${data.game_date}` : ""}${data.resolving ? " · мастер считает…" : ""}`
            : "Подготовка партии"),
        ...data.players.map((player) => el("p", "sheet-line",
            `${data.status === "active" ? (player.ready ? "✅" : "⏳") : "•"} ` +
            `${player.flag} ${player.name}${player.you ? " (ты)" : ""}`))
    ];

    if (data.me) {
        nodes.push(el("p", "war-stats", Object.entries(STAT_TITLES)
            .map(([key, title]) => `${title} ${data.me.state[key]}`).join(" · ")));
    }

    if (data.scenario) {
        nodes.push(block("📜 Вводная", !data.history.length,
            el("p", "coop-message", data.scenario)));
    }

    data.history.forEach((turn, index) => {
        nodes.push(block(`Ход ${turn.turn} · ${turn.game_date}`, index === 0,
            el("h3", "", "📰 Новости"), el("p", "coop-message", turn.news),
            el("h3", "", "🔒 Закрытый доклад"), el("p", "coop-message", turn.report)));
    });

    if (data.dispatches.length) {
        nodes.push(block(`✉️ Депеши (${data.dispatches.length})`, false,
            ...data.dispatches.map((item) => el("p", "coop-message",
                `Ход ${item.turn}. ${item.from} → ${item.to}: ${item.text}`))));
    }

    // Раскрытые игроком разделы остаются раскрытыми после обновления.
    const opened = new Map([...state.querySelectorAll("details")]
        .map((node) => [node.firstChild.textContent, node.open]));

    for (const node of nodes) {
        if (node.tagName === "DETAILS" && opened.has(node.firstChild.textContent)) {
            node.open = opened.get(node.firstChild.textContent);
        }
    }

    state.replaceChildren(...nodes);
}

function update(fresh) {
    data = fresh;
    renderState();
    renderForms();
}

function ensureDialog() {
    if (dialog) return;

    dialog = el("dialog", "sheet-dialog war-dialog panel");
    dialog.setAttribute("aria-label", "Стратегия стран");
    dialog.addEventListener("close", () => {
        clearInterval(timer);
        data = null;
    });
    document.body.append(dialog);
}

export async function openWar(storyId) {
    ensureDialog();
    reference ||= await api.get("/api/war/countries");
    data = { story_id: storyId };
    const fresh = await api.get(path());

    formKey = "";
    dialog.replaceChildren(
        el("div", "war-state"),
        el("div", "war-forms"),
        block("📖 Правила", false, ...RULES.map((rule) => el("p", "coop-message", rule))),
        button("Закрыть", () => dialog.close())
    );
    update(fresh);
    dialog.showModal();

    clearInterval(timer);
    timer = setInterval(async () => {
        if (busy || !data || document.hidden) return;

        try {
            const next = await api.get(path());
            if (data && !busy) update(next);
        } catch {
            clearInterval(timer);
        }
    }, POLL_MS);
}
