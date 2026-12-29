"use strict";

/**
 * 3D-карта внутри игрового чата: окно над перепиской или весь экран.
 * Показывает державу игрока, страны, хронику и даёт ходить прямо с карты.
 */

import { api } from "./api.js";
import { getChatState, sendAction, sendChoice } from "./chat.js";
import { depthOn, toggleDepth } from "./depth.js";
import { createGlobe, loadWorld } from "./globe.js";
import { buildWorld } from "./gameworld.js";
import { loadEra, snapshotFor, storyYear } from "./era.js";
import { openRealm } from "./realm.js";
import { openFront } from "./front.js";
import { CITY_GENRES } from "./citymap.js";
import { createCityPlay } from "./cityplay.js";
import { setFullscreen } from "./screen.js";
import { showToast } from "./app.js";
import { byId, el } from "./ui.js";

const MODE_KEY = "path_rpg_v4_map";
const FAVORITE_KEY = "path_rpg_v4_favorites";
// Коды стран игры и коды на карте.
const ISO = {
    ru: "RUS", us: "USA", uk: "GBR", de: "DEU", fr: "FRA", cn: "CHN", jp: "JPN",
    tr: "TUR", it: "ITA", ua: "UKR", pl: "POL", es: "ESP", in: "IND", ir: "IRN",
    il: "ISR", br: "BRA", kz: "KAZ", by: "BLR", kp: "PRK", kr: "KOR", sa: "SAU",
    eg: "EGY", ca: "CAN", au: "AUS"
};
const LIBRARY = ["ru", "us", "uk", "de", "fr", "cn", "jp", "tr", "it", "ua", "pl", "es", "in"];
const SECTIONS = [
    ["focus", "🎯", "Фокусы"], ["industry", "🏭", "Заводы"], ["research", "🔬", "Наука"],
    ["mobil", "🪖", "Призыв"],
    ["power", "🏛", "Страна"], ["constitution", "📖", "Законы"], ["reforms", "🏗", "Реформы"],
    ["diplomacy", "🤝", "Дипл."], ["army", "⚔️", "Армия"], ["orgs", "🌐", "Союзы"],
    ["advisors", "🧭", "Совет"], ["log", "📰", "Мир"]
];
const LAYERS = [["countries", "🌍 Страны"], ["people", "👥 Население"], ["gdp", "💰 Экономика"],
    ["relations", "🤝 Отношения"]];
// Насколько продвинуть время одним нажатием.
const STEPS = ["один час", "один день", "одна неделя", "один месяц", "один год", "десять лет"];
const ORDERS = [
    ["Дипломатия", (name) => `Отправляю дипломатов в страну ${name} и предлагаю переговоры.`],
    ["Торговля", (name) => `Предлагаю стране ${name} торговое соглашение.`],
    ["Разведка", (name) => `Поручаю разведке собрать сведения о стране ${name}.`]
];
const number = new Intl.NumberFormat("ru-RU");

let root = null;
let globe = null;
let world = null;
let earth = null;
let realm = null;
let realmStory = null;
let worldKey = "";
let mode = "off";
let layer = "countries";
let picked = null;
let tab = "overview";
let cloudy = true;
let orbit = false;
let pace = 2;
let loading = 0;
let city = null;          // карта и меню жанров обычной жизни
let inCity = false;

const parts = {};

function read(key, fallback) {
    try {
        return JSON.parse(localStorage.getItem(key)) ?? fallback;
    } catch {
        return fallback;
    }
}

function write(key, value) {
    try {
        localStorage.setItem(key, JSON.stringify(value));
    } catch { /* Без хранилища выбор живёт до закрытия игры. */ }
}

function button(text, handler, className = "") {
    const node = el("button", className, text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
}

const isEarth = () => world !== null && (world === earth || world.history === true);

// Год берётся из игровой даты сюжета, а если её нет — из настроек державы.
function currentYear() {
    return storyYear(getChatState().game?.game_time) ??
        (realm?.configured && realm.setting === "world" ? realm.year : null);
}

// ------------------------------------------------------------
// Отношения с державой игрока
// ------------------------------------------------------------

function sideOf(country) {
    if (!realm?.configured) return "";
    if (!isEarth()) return country.id;
    return Object.keys(ISO).find((code) => ISO[code] === country.id) || "";
}

function relation(country) {
    const code = sideOf(country);
    if (!code) return "";
    if (code === realm.country) return "mine";
    if (realm.sanctions.includes(code)) return "sanctions";
    if (realm.treaties.some(([kind, , other]) => other === code && kind === "alliance")) return "alliance";
    if (realm.treaties.some(([, , other]) => other === code)) return "treaty";
    return "";
}

const RELATIONS = {
    mine: ["Твоя держава", "#f0c04c"],
    alliance: ["Союзник", "#3fbf8f"],
    treaty: ["Есть договор", "#5aa9d6"],
    sanctions: ["Под санкциями", "#d4574f"]
};

function colorOf(country, current) {
    const kind = relation(country);
    if (current === "relations") return RELATIONS[kind]?.[1] || "#47516b";
    return current === "countries" && kind === "mine" ? RELATIONS.mine[1] : null;
}

// ------------------------------------------------------------
// Панели
// ------------------------------------------------------------

function renderRail() {
    const nodes = [];

    if (realm?.configured) {
        const [title, value] = realm.stats[0] || ["", ""];
        const flag = el("div", "gm-flag", realm.name);
        flag.dataset.noDot = "";
        nodes.push(flag,
            el("div", "gm-figure", `${realm.funds}`), el("small", "", realm.money),
            el("div", "gm-figure", `${value}`), el("small", "", title));
    }

    const war = button("", () => openFront(), "gm-rail-button gm-front");
    war.append(el("span", "gm-icon", "🗺"), el("span", "", "Фронт"));
    nodes.push(war);

    for (const [key, icon, title] of SECTIONS) {
        const node = button("", () => openRealm(key), "gm-rail-button");
        node.append(el("span", "gm-icon", icon), el("span", "", title));
        nodes.push(node);
    }

    parts.rail.replaceChildren(...nodes);
}

function renderBanner() {
    const date = getChatState().game?.game_time || realm?.date ||
        (realm?.configured ? realm.government.era : "");
    parts.date.textContent = date || (inCity ? "★ Твоя история" : "★ Выбери эпоху и сторону");

    const step = el("span", "", STEPS[pace]);
    step.dataset.noDot = "";
    parts.clock.replaceChildren(
        button("−", () => changePace(-1), "gm-slower"),
        step,
        button("+", () => changePace(1), "gm-faster"),
        button("⏩ Пропустить", skipTime, "gm-skip"));
    parts.clock.querySelector(".gm-skip").disabled = getChatState().busy || !getChatState().game?.started;
}

function changePace(step) {
    pace = Math.max(0, Math.min(STEPS.length - 1, pace + step));
    renderBanner();
}

function skipTime() {
    const chat = getChatState();
    if (chat.busy || !chat.game?.started) return;
    const what = inCity ? "в жизни героя и вокруг" : "в мире";
    sendAction(`Проходит ${STEPS[pace]}. Перемотай время вперёд на этот срок и покажи, что изменилось ${what}.`);
}

function chronicle() {
    if (realm?.configured && realm.log.length) return [...realm.log].reverse().slice(0, 4);

    return getChatState().messages
        .filter((message) => message.role === "assistant")
        .slice(-4)
        .reverse()
        .map((message) => `Ход ${message.turn_number}. ${String(message.content).split(/(?<=[.!?…])\s/)[0]}`);
}

function renderNews() {
    const lines = chronicle();
    const head = el("div", "gm-news-head");
    head.append(el("strong", "", "ХРОНИКА МИРА"),
        button("Газета ›", () => (realm?.configured ? openRealm("log") : openRealm()), "gm-link"));
    const items = (lines.length ? lines : ["Пока событий нет."]).map((text) => {
        const node = el("p", "", text);
        node.dataset.noDot = "";
        return node;
    });
    parts.news.replaceChildren(head, ...items);
}

function meter(title, value) {
    const wrap = el("div", "gm-meter");
    const bar = el("i");
    bar.style.width = `${Math.max(0, Math.min(100, value))}%`;
    const track = el("div", "gm-track");
    track.append(bar);
    const head = el("div", "gm-row");
    head.append(el("span", "", title), el("strong", "", `${value}%`));
    wrap.append(head, track);
    return wrap;
}

function card(title, value) {
    const node = el("div", "gm-card");
    node.append(el("small", "", title), el("strong", "", value));
    return node;
}

// В окне поле хода — под картой, в полном экране — на самой карте.
function order(text) {
    const input = mode === "full" ? parts.input : byId("chat-input");
    if (!input) return;
    input.value = text;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();
    if (mode !== "full") showToast("Действие в поле ввода. Допиши и отправляй.", "success");
}

const titleOf = (country) => country.name || country.en || "Без названия";

function countryFacts(country) {
    const cities = world.cities.filter((city) => city[4] === country.id);
    const capital = cities.find((city) => city[3]);

    if (world.history) {
        return [card("Столица", capital ? capital[0] : "нет на карте"),
            card("Карта", world.year < 0 ? `${-world.year} год до н. э.` : `${world.year} год`)];
    }

    if (!isEarth()) {
        return tab === "region"
            ? cities.map((city) => card("Место", city[0]))
            : [card("Мир истории", country.name)];
    }

    if (tab === "society") {
        return [card("Население", `${number.format(country.people)} чел.`),
            card("Крупных городов на карте", String(cities.length))];
    }

    if (tab === "economy") {
        const each = country.people ? Math.round((country.gdp * 1e6) / country.people) : 0;
        return [card("ВВП", `${number.format(Math.round(country.gdp / 1000))} млрд $`),
            card("ВВП на человека", `${number.format(each)} $`)];
    }

    if (tab === "region") {
        return cities.length
            ? cities.map((city) => card(city[3] ? "Столица" : "Город", city[0]))
            : [card("Города", "нет данных")];
    }

    return [card("Столица", capital ? capital[0] : "нет данных"),
        card("Население", `${number.format(country.people)} чел.`),
        card("ВВП", `${number.format(Math.round(country.gdp / 1000))} млрд $`)];
}

function renderPanel() {
    const country = picked;
    parts.panel.hidden = !country;
    root.classList.toggle("has-panel", Boolean(country));
    if (!country) return;

    const kind = relation(country);
    const title = el("div", "gm-row");
    const name = el("h3", "", titleOf(country));
    name.dataset.noDot = "";
    title.append(name, button("×", () => {
        picked = null;
        renderPanel();
    }, "gm-close"));

    const tabs = el("div", "gm-tabs");
    for (const [key, text] of [["overview", "Обзор"], ["society", "Общество"],
        ["economy", "Хозяйство"], ["region", "Регион"]]) {
        tabs.append(button(text, () => {
            tab = key;
            renderPanel();
        }, key === tab ? "is-on" : ""));
    }

    const nodes = [title, el("p", "gm-muted", RELATIONS[kind]?.[0] || "Отношения нейтральные"), tabs,
        ...countryFacts(country)];

    if (kind === "mine" && tab === "overview") {
        nodes.push(...realm.stats.map(([label, value]) => meter(label, value)));
    }

    if (world.history) {
        nodes.push(el("p", "gm-muted", "Исторические границы приблизительные."));
    }

    if (kind !== "mine") {
        nodes.push(...ORDERS.map(([text, make]) => button(text, () => order(make(titleOf(country))), "gm-wide")));
    }

    const favorites = read(FAVORITE_KEY, []);
    const liked = favorites.includes(country.id);
    nodes.push(button(liked ? "★ В избранном" : "☆ В избранное", () => {
        write(FAVORITE_KEY, liked ? favorites.filter((id) => id !== country.id) : [...favorites, country.id]);
        renderPanel();
    }, "gm-wide"), button("🔍 Приблизить", () => {
        globe.focus(country);
        globe.zoom(1.6);
    }, "gm-wide"));

    const code = sideOf(country) || Object.keys(ISO).find((key) => ISO[key] === country.id);

    if (isEarth() && LIBRARY.includes(code)) {
        const link = el("a", "gm-wide", "📖 Конституции страны");
        link.href = `./library?country=${code}`;
        nodes.push(link);
    }

    parts.panel.replaceChildren(...nodes);
}

function renderTalk() {
    const chat = getChatState();
    const last = [...chat.messages].reverse().find((message) => message.role === "assistant");

    parts.answer.textContent = chat.busy ? "Мастер пишет продолжение…"
        : chat.turnError ? `Ход не отправлен: ${chat.turnError.message}`
            : last?.content || "Напиши первое действие, чтобы начать приключение.";

    parts.choices.replaceChildren(...(chat.game?.choices || []).map((text, index) => {
        const node = button(`${index + 1}. ${text}`, () => sendChoice(index + 1));
        node.disabled = chat.busy;
        node.dataset.noDot = "";
        return node;
    }));
    parts.send.disabled = chat.busy || !chat.game;
}

function renderBars() {
    const list = world === earth ? LAYERS : LAYERS.filter(([key]) => key !== "people" && key !== "gdp");
    if (!list.some(([key]) => key === layer)) layer = "countries";

    parts.layers.replaceChildren(...list.map(([key, text]) => button(text, () => {
        layer = key;
        globe.setLayer(key);
        renderBars();
    }, key === layer ? "is-on" : "")), button("☁️ Облака", () => {
        cloudy = !cloudy;
        globe.setClouds(cloudy);
        renderBars();
    }, cloudy ? "is-on" : ""));

    parts.tools.replaceChildren(
        button("Орбита", () => {
            orbit = !orbit;
            if (orbit) globe.start();
            else globe.stop();
            renderBars();
        }, orbit ? "is-on gm-extra" : "gm-extra"),
        button(depthOn() ? "3D" : "2D", () => {
            toggleDepth();
            renderBars();
        }, "gm-extra"),
        button("🔍−", () => globe.zoom(1 / 1.3)),
        button("Моя страна", () => focusMine(), "gm-extra"),
        button("🔍+", () => globe.zoom(1.3)),
        button(mode === "full" ? "⤡ Свернуть" : "⤢ Весь экран",
            () => setMode(mode === "full" ? "window" : "full")),
        button("✕", () => setMode("off"))
    );
}

function focusMine() {
    const mine = world.countries.find((country) => relation(country) === "mine");
    if (!mine) return;
    picked = mine;
    globe.focus(mine);
    renderPanel();
}

function renderCity() {
    renderBanner();
    renderTalk();
    city.renderTools(mode === "full", () => setMode(mode === "full" ? "window" : "full"), () => setMode("off"));
    city.render();
}

function renderAll() {
    if (inCity) {
        renderCity();
        return;
    }

    if (!globe) return;
    renderRail();
    renderBanner();
    renderNews();
    renderTalk();
    renderBars();
    renderPanel();
    globe.redraw();
}

// ------------------------------------------------------------
// Окно карты
// ------------------------------------------------------------

function build() {
    root = el("section", "game-map");
    root.hidden = true;
    root.setAttribute("aria-label", "Карта мира");

    for (const name of ["stage", "rail", "banner", "panel", "news", "tools", "layers", "talk"]) {
        parts[name] = el("div", `gm-${name}`);
        root.append(parts[name]);
    }

    parts.date = button("", () => (inCity ? city.open("city") : openRealm()), "gm-date");
    parts.date.dataset.noDot = "";
    parts.clock = el("div", "gm-clock");
    parts.banner.append(parts.date, parts.clock);

    // Обе полосы кнопок стоят одна над другой и не перекрываются при переносе.
    parts.dock = el("div", "gm-dock");
    parts.dock.append(parts.tools, parts.layers);
    root.append(parts.dock);

    const details = el("details", "gm-reply");
    details.append(el("summary", "", "Ответ мастера"));
    parts.answer = el("p", "gm-answer");
    parts.answer.dataset.noDot = "";
    parts.choices = el("div", "gm-choices");
    details.append(parts.answer, parts.choices);

    parts.input = el("textarea", "gm-input");
    parts.input.rows = 1;
    parts.input.maxLength = 2000;
    parts.input.placeholder = "Что ты сделаешь?";
    parts.input.setAttribute("aria-label", "Твоё действие");

    const send = async () => {
        const text = parts.input.value.trim();
        if (!text || parts.send.disabled) return;
        parts.input.value = "";
        details.open = true;
        if (!await sendAction(text)) parts.input.value = text;
    };
    parts.send = button("➤", send, "gm-send");
    parts.send.setAttribute("aria-label", "Отправить действие");
    parts.input.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            send();
        }
    });

    const line = el("div", "gm-line");
    line.append(parts.input, parts.send);
    parts.talk.append(details, line);
    parts.reply = details;

    parts.root = root;
    city = createCityPlay({
        parts,
        order,
        circle: () => openRealm("quests"),
        changed: () => inCity && mode !== "off" && city.render()
    });

    new ResizeObserver(() => globe?.redraw()).observe(parts.stage);
    window.addEventListener("rpg:depth", () => globe && renderBars());
    place();
}

// В окне карта стоит над перепиской, на весь экран — поверх всей игры.
function place() {
    if (mode === "full") {
        if (root.parentElement !== document.body) document.body.append(root);
    } else {
        const list = byId("chat-messages");
        if (list && root.nextElementSibling !== list) list.before(root);
    }
}

async function load() {
    const storyId = getChatState().storyId;
    if (!storyId || mode === "off") return;

    // Пока игра не загрузилась, жанр неизвестен.
    const { game } = getChatState();
    if (!game) return;
    const { genre } = game;

    const turn = ++loading;

    if (CITY_GENRES.has(genre)) {
        showCity(storyId, genre);
        return;
    }

    leaveCity();

    try {
        const data = await api.get(`/api/realm/${encodeURIComponent(storyId)}`);
        if (turn !== loading) return;
        realm = data;
    } catch (error) {
        if (turn !== loading) return;
        realm = null;
        showToast(error.message, "error");
    }

    const setting = realm?.configured ? realm.setting : realm?.options?.setting;
    const onEarth = !setting || setting === "world";
    const year = onEarth ? currentYear() : null;
    const era = onEarth ? snapshotFor(year) : null;
    const names = realm?.configured
        ? [[realm.country, realm.name], ...realm.sides].map(([code, name]) => [code, name.replace(/^[^\p{L}]+/u, "")])
        : [];
    const key = onEarth ? `earth:${era || "now"}` : `${storyId}:${setting}:${names.map(([code]) => code).join()}`;
    let map = null;

    try {
        if (era) map = await loadEra(era);
        else if (onEarth) map = earth ||= await loadWorld();
    } catch {
        showToast("Карта не загрузилась. Проверь интернет.", "error");
        return;
    }

    if (turn !== loading) return;

    if (key !== worldKey || storyId !== realmStory || !globe) {
        globe?.destroy();
        picked = null;
        worldKey = key;
        realmStory = storyId;
        world = onEarth ? map : buildWorld(`${storyId}:${setting}`, names, realm.regions || []);
        const canvas = el("canvas");
        canvas.setAttribute("aria-label", "Глобус");
        parts.stage.replaceChildren(canvas);
        globe = createGlobe(canvas, world, {
            onPick: (country) => {
                picked = country;
                renderPanel();
            }
        });
        globe.setColorer(colorOf);
        globe.setClouds(cloudy);
        globe.setLayer(layer);
        if (orbit) globe.start();
        // Без настроенной державы карта смотрит на страну героя.
        const hero = ISO[realm?.options?.hero];
        const mine = world.countries.find((country) => relation(country) === "mine") ||
            world.countries.find((country) => country.id === hero);
        if (mine) globe.focus(mine);
        globe.focus(null);
    }

    renderAll();
}

function showCity(storyId, genre) {
    if (!inCity) {
        globe?.destroy();
        globe = null;
        world = null;
        worldKey = "";
        realm = null;
        picked = null;
        inCity = true;
        root.classList.add("is-city");
        root.setAttribute("aria-label", "Карта города");
        parts.news.replaceChildren();
    }

    realmStory = storyId;
    city.sync(storyId, genre);
    renderAll();
}

function leaveCity() {
    if (!inCity) return;
    inCity = false;
    city.reset();
    root.classList.remove("is-city", "has-panel");
    root.setAttribute("aria-label", "Карта мира");
    parts.panel.hidden = true;
    parts.stage.replaceChildren();
}

// Показана ли уже карта этой истории.
const ready = (storyId) => (inCity ? city !== null : Boolean(globe)) && realmStory === storyId;

function setMode(next, remember = true) {
    const before = mode;
    mode = next;
    if (remember) write(MODE_KEY, next);
    if (!root) build();

    root.hidden = mode === "off";
    root.classList.toggle("is-full", mode === "full");
    byId("page-chat")?.classList.toggle("has-map", mode === "window");
    byId("chat-map")?.setAttribute("aria-pressed", String(mode !== "off"));
    place();
    // На широком экране варианты действий сразу открыты справа.
    if (mode === "full" && window.matchMedia("(min-width: 1100px)").matches) parts.reply.open = true;
    document.dispatchEvent(new CustomEvent("rpg:layout"));

    if (remember && (mode === "full") !== (before === "full")) setFullscreen(mode === "full");

    if (mode !== "off") {
        if (ready(getChatState().storyId)) renderAll();
        else load();
    }
}

export function initializeGameMap() {
    byId("chat-map")?.addEventListener("click", () => setMode(mode === "off" ? "window" : "off"));

    // Адрес, выбранный на карте страны, становится действием героя.
    document.addEventListener("rpg:order", (event) => {
        if (mode === "off") setMode("window");
        order(event.detail);
    });

    document.addEventListener("rpg:chat-state", () => {
        const chat = getChatState();
        if (mode === "off" || !chat.game) return;
        if (ready(chat.storyId)) renderTalk();
        if (!chat.busy) load();
    });

    document.addEventListener("rpg:page", (event) => {
        if (event.detail?.page !== "chat") {
            // Уход из чата убирает карту с экрана, но не забывает выбор игрока.
            if (mode !== "off") {
                mode = "off";
                root.hidden = true;
                byId("page-chat")?.classList.remove("has-map");
            }
            return;
        }

        if (!getChatState().storyId) return;

        const wide = window.matchMedia("(min-width: 900px)").matches;
        const saved = read(MODE_KEY, wide ? "window" : "off");
        // Настоящий полный экран браузер включает только по нажатию.
        if (saved !== "off") setMode(saved, false);
    });

    // Изменения в окне «Государство» сразу видны на карте.
    document.addEventListener("close", (event) => {
        if (event.target.getAttribute?.("aria-label") === "Государство" && mode !== "off") load();
    }, true);

    // Клавиши + и − меняют скорость времени, пробел пропускает выбранный срок.
    document.addEventListener("keydown", (event) => {
        if (mode === "off" || event.ctrlKey || event.metaKey || event.altKey ||
            event.target.closest?.("input, textarea, select, dialog")) return;

        if (event.key === "+" || event.key === "=") changePace(1);
        else if (event.key === "-") changePace(-1);
        else if (event.key === " " && event.target === document.body) {
            event.preventDefault();
            skipTime();
        }
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && mode === "full" && !document.querySelector("dialog[open]")) {
            setMode("window");
        }
    });
}
