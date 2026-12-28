"use strict";

/** Фронт: провинции на настоящей карте, дивизии, приказы стрелками и мирные конференции. */

import { api } from "./api.js";
import { getChatState } from "./chat.js";
import { loadEra } from "./era.js";
import { loadWorld } from "./globe.js";
import { showToast } from "./app.js";
import { el } from "./ui.js";

const COLORS = ["#e2b33c", "#4f8fe6", "#d4574f", "#4fbf7f", "#a06fd6", "#e07fb0", "#48c0c8", "#c9824a"];
const TABS = [["army", "🪖 Дивизии"], ["design", "📐 Конструктор"], ["sky", "✈️ Небо и море"], ["peace", "🕊 Война и мир"]];
const MISSIONS = {
    air: [["fight", "Завоевать небо"], ["support", "Поддержка наступления"], ["bomb", "Бомбить тыл"]],
    navy: [["guard", "Охранять берега"], ["raid", "Перехватывать конвои"]]
};
const DEALS = [["annex", "Присоединить занятое"], ["puppet", "Сделать зависимым союзником"],
    ["reparations", "Взять репарации"], ["return", "Всё вернуть"]];

let dialog = null;
let canvas = null;
let side = null;
let head = null;
let data = null;
let outlines = null;
let outlineKey = "";
let storyId = null;
let tab = "army";
let busy = false;
let draft = [];
const selected = new Set();
const camera = { lon: 20, lat: 45, scale: 8 };

const path = (tail = "") => `/api/realm/${encodeURIComponent(storyId)}${tail}`;

function button(text, handler, on = false) {
    const node = el("button", `button button-secondary${on ? " is-on" : ""}`, text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
}

function line(text) {
    return el("p", "sheet-line", text);
}

function row(...nodes) {
    const node = el("div", "front-tabs");
    node.append(...nodes);
    return node;
}

async function request(work, done) {
    if (busy) return;
    busy = true;

    try {
        data = await work();
        await loadOutlines();
        for (const id of [...selected]) {
            if (!data.divisions.some((item) => item.id === id && item.side === mySide())) selected.delete(id);
        }
        render();
        if (done) showToast(done, "success");
    } catch (error) {
        showToast(error.message, "error");
    } finally {
        busy = false;
    }
}

const order = (action, value = {}, done = "") =>
    request(() => api.post(path("/front"), { action, value }), done);

function nextTurn() {
    request(async () => {
        await api.post(path("/next"), {});
        return api.get(path("/front"));
    }, "Ход сделан");
}

async function loadOutlines() {
    const key = data.map || "";
    if (key === outlineKey && outlines) return;
    outlineKey = key;

    try {
        outlines = !key ? [] : (await (key === "now" ? loadWorld() : loadEra(key))).countries;
    } catch {
        outlines = [];
    }
}

const mySide = () => data.sides.findIndex((item) => item.code === data.me);

// ------------------------------------------------------------
// Карта
// ------------------------------------------------------------

function project(lon, lat) {
    return [canvas.clientWidth / 2 + (lon - camera.lon) * camera.scale,
        canvas.clientHeight / 2 - (lat - camera.lat) * camera.scale * 1.3];
}

function cellAt(x, y) {
    const lon = camera.lon + (x - canvas.clientWidth / 2) / camera.scale;
    const lat = camera.lat - (y - canvas.clientHeight / 2) / (camera.scale * 1.3);
    return data.cells.find((cell) => Math.abs(cell[2] - lat) <= 1.5 && Math.abs(cell[1] - lon) <= cell[3] / 2);
}

function draw() {
    if (!data || !canvas.clientWidth) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = canvas.clientWidth * ratio;
    canvas.height = canvas.clientHeight * ratio;
    const pen = canvas.getContext("2d");
    pen.scale(ratio, ratio);
    pen.fillStyle = "#0e1a33";
    pen.fillRect(0, 0, canvas.clientWidth, canvas.clientHeight);

    const byId = new Map(data.cells.map((cell) => [cell[0], cell]));

    for (const [, lon, lat, width, owner, supplied] of data.cells) {
        const [x, y] = project(lon - width / 2, lat + 1.5);
        const w = width * camera.scale;
        const h = 3 * camera.scale * 1.3;
        if (x + w < 0 || y + h < 0 || x > canvas.clientWidth || y > canvas.clientHeight) continue;
        pen.globalAlpha = owner < 0 ? 1 : 0.8;
        pen.fillStyle = owner < 0 ? "#39425c" : COLORS[owner % COLORS.length];
        pen.fillRect(x + 0.5, y + 0.5, w - 1, h - 1);
        pen.globalAlpha = 1;

        // Свои провинции без снабжения перечёркнуты.
        if (owner === mySide() && !supplied) {
            pen.strokeStyle = "#1a0505";
            pen.beginPath();
            pen.moveTo(x, y);
            pen.lineTo(x + w, y + h);
            pen.stroke();
        }
    }

    pen.strokeStyle = "rgba(8, 10, 20, .75)";
    pen.lineWidth = 1.2;

    for (const country of outlines || []) {
        for (const ring of country.rings) {
            pen.beginPath();
            for (let i = 0; i < ring.length; i += 2) {
                const [x, y] = project(ring[i] / 10, ring[i + 1] / 10);
                // Контур через край света не соединяем чертой.
                if (i && Math.abs(ring[i] - ring[i - 2]) < 1800) pen.lineTo(x, y);
                else pen.moveTo(x, y);
            }
            pen.stroke();
        }
    }

    pen.textAlign = "center";
    pen.textBaseline = "middle";

    data.capitals.forEach((id) => {
        const cell = byId.get(id);
        if (!cell) return;
        const [x, y] = project(cell[1], cell[2]);
        pen.font = "14px sans-serif";
        pen.fillStyle = "#fff";
        pen.fillText("★", x, y - 12);
    });

    // Стрелки приказов.
    pen.lineWidth = 3;
    pen.strokeStyle = pen.fillStyle = "#ffe27a";

    for (const unit of data.divisions) {
        if (!unit.to || !byId.has(unit.to)) continue;
        const from = byId.get(unit.cell);
        const goal = byId.get(unit.to);
        const [x1, y1] = project(from[1], from[2]);
        const [x2, y2] = project(goal[1], goal[2]);
        const angle = Math.atan2(y2 - y1, x2 - x1);
        pen.beginPath();
        pen.moveTo(x1, y1);
        pen.lineTo(x2, y2);
        pen.stroke();
        pen.beginPath();
        pen.moveTo(x2, y2);
        pen.lineTo(x2 - 12 * Math.cos(angle - 0.4), y2 - 12 * Math.sin(angle - 0.4));
        pen.lineTo(x2 - 12 * Math.cos(angle + 0.4), y2 - 12 * Math.sin(angle + 0.4));
        pen.fill();
    }

    const stacks = new Map();

    for (const unit of data.divisions) {
        const key = `${unit.cell}|${unit.side}`;
        if (!stacks.has(key)) stacks.set(key, []);
        stacks.get(key).push(unit);
    }

    pen.font = "bold 11px sans-serif";

    for (const units of stacks.values()) {
        const cell = byId.get(units[0].cell);
        const [x, y] = project(cell[1], cell[2]);
        const chosen = units.some((unit) => selected.has(unit.id));
        pen.fillStyle = "#10131f";
        pen.fillRect(x - 17, y - 9, 34, 18);
        pen.lineWidth = chosen ? 3 : 1.5;
        pen.strokeStyle = chosen ? "#ffffff" : COLORS[units[0].side % COLORS.length];
        pen.strokeRect(x - 17, y - 9, 34, 18);
        pen.fillStyle = "#fff";
        pen.fillText(`${units.some((unit) => unit.icon === "arm") ? "⬭" : "✕"} ${units.length}`, x, y);
    }
}

function tap(x, y) {
    const cell = cellAt(x, y);
    if (!cell) return;
    const mine = data.divisions.filter((unit) => unit.cell === cell[0] && unit.side === mySide());

    if (mine.length && !mine.every((unit) => selected.has(unit.id))) {
        selected.clear();
        mine.forEach((unit) => selected.add(unit.id));
        tab = "army";
        render();
    } else if (selected.size && !mine.length) {
        order("move", { ids: [...selected], to: cell[0] }, "Приказ отдан");
    } else {
        selected.clear();
        render();
    }
}

function zoom(factor) {
    camera.scale = Math.max(2.2, Math.min(40, camera.scale * factor));
    draw();
}

function controls() {
    const points = new Map();
    let moved = 0;
    let spread = 0;

    canvas.addEventListener("pointerdown", (event) => {
        canvas.setPointerCapture(event.pointerId);
        points.set(event.pointerId, [event.offsetX, event.offsetY]);
        if (points.size === 1) moved = 0;
        spread = 0;
    });
    canvas.addEventListener("pointermove", (event) => {
        const before = points.get(event.pointerId);
        if (!before) return;
        points.set(event.pointerId, [event.offsetX, event.offsetY]);

        // Два пальца меняют масштаб, один двигает карту.
        if (points.size > 1) {
            const [a, b] = [...points.values()];
            const now = Math.hypot(a[0] - b[0], a[1] - b[1]);
            if (spread) zoom(now / spread);
            spread = now;
            moved = 99;
            return;
        }

        const dx = event.offsetX - before[0];
        const dy = event.offsetY - before[1];
        moved += Math.abs(dx) + Math.abs(dy);
        camera.lon -= dx / camera.scale;
        camera.lat = Math.max(-60, Math.min(80, camera.lat + dy / (camera.scale * 1.3)));
        draw();
    });

    const up = (event) => {
        if (points.delete(event.pointerId) && event.type === "pointerup" && !points.size && moved < 8) {
            tap(event.offsetX, event.offsetY);
        }
        spread = 0;
    };
    canvas.addEventListener("pointerup", up);
    canvas.addEventListener("pointercancel", up);
    canvas.addEventListener("wheel", (event) => {
        event.preventDefault();
        zoom(event.deltaY < 0 ? 1.15 : 1 / 1.15);
    }, { passive: false });
}

// ------------------------------------------------------------
// Панель
// ------------------------------------------------------------

function focusCell(id) {
    const cell = data.cells.find((item) => item[0] === id);
    if (cell) [camera.lon, camera.lat] = [cell[1], cell[2]];
}

function armyTab() {
    const mine = data.divisions.filter((unit) => unit.side === mySide());
    const ids = () => ({ ids: [...selected] });
    return [
        line("Нажми на свою дивизию на карте, потом на провинцию, куда идти. Жёлтая стрелка — приказ."),
        line(`Дивизий: ${mine.length}. Выбрано: ${selected.size}.`),
        row(button("Выбрать все", () => {
            mine.forEach((unit) => selected.add(unit.id));
            render();
        }), ...(selected.size ? [
            button("Стоять", () => order("stop", ids())),
            button("Распустить", () => window.confirm("Распустить выбранные дивизии?") && order("disband", ids()))
        ] : [])),
        ...mine.map((unit) => button(
            `${unit.name} · сила ${unit.hp}% · боевой дух ${unit.org}%${unit.to ? " · в пути" : ""}`,
            () => {
                if (!selected.delete(unit.id)) selected.add(unit.id);
                focusCell(unit.cell);
                render();
            }, selected.has(unit.id)))
    ];
}

function designTab() {
    const nodes = [line(`${data.words.equipment}: ${data.equipment}. Людей: ${data.manpower} тыс. Власть: ${data.pp}.`),
        el("h4", "", "Шаблоны дивизий")];

    data.templates.forEach((item, index) => {
        const names = item.parts.map((code) => data.battalions.find((part) => part.code === code).title);
        nodes.push(line(`${item.name}: ${names.join(", ")}.`),
            line(`Атака ${item.attack}, оборона ${item.defense}, скорость ${item.speed}. Цена: ${item.gear} и ${item.men} тыс. людей.`),
            row(button("Сформировать", () => order("deploy", { t: index }, "Дивизия сформирована")),
                ...(index > 1 ? [button("Удалить шаблон", () => order("drop_template", { t: index }))] : [])));
    });

    const name = el("input", "coop-input");
    name.maxLength = 30;
    name.placeholder = "Название шаблона";
    const sum = (key) => draft.reduce((total, code) => total + data.battalions.find((part) => part.code === code)[key], 0);

    nodes.push(el("h4", "", `Конструктор (${draft.length} из ${data.max_battalions})`),
        row(...data.battalions.map((part) => button(`+ ${part.title}`, () => {
            if (draft.length < data.max_battalions) draft.push(part.code);
            render();
        }))),
        line(draft.length
            ? `${draft.map((code) => data.battalions.find((part) => part.code === code).title).join(", ")}. Атака ${sum("attack")}, оборона ${sum("defense")}, цена ${sum("gear")} и ${sum("men")} тыс. людей.`
            : "Добавь батальоны: пехота держит, танки прорывают, артиллерия бьёт, инженеры укрепляют."),
        name,
        row(button("Очистить", () => {
            draft = [];
            render();
        }), button(`Сохранить (${data.template_cost} власти)`, async () => {
            await order("template", { name: name.value, parts: draft }, "Шаблон сохранён");
        })));

    return nodes;
}

function skyTab() {
    const mine = data.sides[mySide()];
    const missions = (kind) => row(...MISSIONS[kind].map(([code, title]) =>
        button(title, () => order(kind, { mission: code }), data.missions[kind] === code)));
    return [
        el("h4", "", `${data.words.air}: ${mine.air}`), missions("air"),
        button(`Построить: ${data.words.plane} (${data.plane_cost})`, () => order("plane", {}, "Построено")),
        el("h4", "", `${data.words.navy}: ${mine.fleet}`), missions("navy"),
        button(`Построить: ${data.words.ship} (${data.ship_cost})`, () => order("ship", {}, "Построено")),
        line("Преимущество в небе усиливает атаку. Преимущество на море позволяет высаживать десант и подвозить снабжение."),
        el("h4", "", "Силы сторон"),
        ...data.sides.map((item) => line(`${item.name}: дивизий ${item.divisions}, ${data.words.air.toLowerCase()} ${item.air}, ${data.words.navy.toLowerCase()} ${item.fleet}.`))
    ];
}

function peaceTab() {
    const nodes = [];

    if (data.conference) {
        nodes.push(el("h4", "", `Мирная конференция: ${data.conference.name}`),
            line(`Занято провинций: ${data.conference.provinces}.`),
            ...DEALS.map(([code, title]) => button(title, () => order("deal", { mission: code }, "Мир заключён"))));
    }

    data.sides.forEach((item, index) => {
        if (item.code === data.me) return;
        const state = item.enemy ? "война" : item.ally ? "союзник" : "мир";
        const act = (action, done) => request(async () => {
            await api.post(path("/act"), { action, target: item.code, kind: "" });
            return api.get(path("/front"));
        }, done);
        const swatch = line(`■ ${item.name}: ${state}.`);
        swatch.style.color = COLORS[index % COLORS.length];
        nodes.push(swatch, row(...(item.enemy
            ? [button("Предложить мир", () => act("peace", "Предложение отправлено"))]
            : [button("Объявить войну", () => window.confirm(`Объявить войну: ${item.name}? Авторитет упадёт.`) && act("declare", "Война объявлена"))])));
    });

    nodes.push(line("Враг капитулирует, когда взята его столица и больше трети земель."),
        el("h4", "", "Сводка"), ...[...data.log].reverse().map(line));
    return nodes;
}

function render() {
    if (!data) return;
    head.replaceChildren(el("strong", "", "🗺 Фронт"),
        el("span", "", `🔫 ${data.equipment} · 👥 ${data.manpower}т · ⚜️ ${data.pp}`),
        button("⏭ Следующий ход", nextTurn), button("Моя столица", () => {
            focusCell(data.capitals[mySide()]);
            draw();
        }), button("Закрыть", () => dialog.close()));
    const views = { army: armyTab, design: designTab, sky: skyTab, peace: peaceTab };
    const scroll = side.scrollTop;
    side.replaceChildren(row(...TABS.map(([key, title]) => button(
        key === "peace" && data.conference ? `${title} ❗` : title, () => {
            tab = key;
            render();
        }, key === tab))), ...views[tab]());
    side.scrollTop = scroll;
    draw();
}

function build() {
    dialog = el("dialog", "front-dialog");
    dialog.setAttribute("aria-label", "Фронт");
    head = el("div", "front-head");
    const body = el("div", "front-body");
    const stage = el("div", "front-stage");
    canvas = el("canvas");
    canvas.setAttribute("aria-label", "Карта фронта");
    const zooms = el("div", "front-zoom");
    zooms.append(button("+", () => zoom(1.3)), button("−", () => zoom(1 / 1.3)));
    stage.append(canvas, zooms);
    side = el("div", "front-side");
    body.append(stage, side);
    dialog.append(head, body);
    document.body.append(dialog);
    controls();
    new ResizeObserver(draw).observe(stage);
}

export async function openFront() {
    const id = getChatState().storyId;
    if (!id) return;
    if (!dialog) build();

    const fresh = id !== storyId;
    storyId = id;

    if (fresh) {
        data = null;
        selected.clear();
        draft = [];
        head.replaceChildren(el("strong", "", "🗺 Фронт"), button("Закрыть", () => dialog.close()));
        side.replaceChildren(line("Загружаю карту…"));
    }

    dialog.showModal();
    await request(() => api.get(path("/front")));

    if (fresh && data) {
        camera.scale = data.map ? 8 : 12;
        if (data.map) focusCell(data.capitals[mySide()]);
        else [camera.lon, camera.lat] = [0, 0];
        draw();
    }
}
