"use strict";

/**
 * Настоящая карта страны героя: все города, улицы и дома из OpenStreetMap.
 * Плитки берутся только для видимой части карты; поиск и списки — по нажатию.
 */

import { getChatState } from "./chat.js";
import { showToast } from "./app.js";
import { el } from "./ui.js";

// Жанры повседневной жизни: вместо фронта у них карта страны.
export const CITY_GENRES = new Set(["real_life", "romance", "detective", "crime",
    "business", "spy", "horror", "superheroes", "zombie"]);

const TILES = "https://tile.openstreetmap.org";
const SEARCH = "https://nominatim.openstreetmap.org";
const LISTS = ["https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter"];
const CODES = ("AD AE AF AG AI AL AM AO AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BW BY BZ " +
    "CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR " +
    "GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GT GU GW GY HK HN HR HT HU ID IE IL IM IN IQ IR IS IT JE JM JO JP " +
    "KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ " +
    "NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PR PS PT PW PY QA RE RO RS RU RW " +
    "SA SB SC SD SE SG SH SI SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TG TH TJ TK TL TM TN TO TR TT TV TW TZ " +
    "UA UG US UY UZ VA VC VE VG VI VN VU WF WS XK YE YT ZA ZM ZW").split(" ");
const SHOWN = 150;
const MAX_ZOOM = 19;

let dialog = null;
let canvas = null;
let side = null;
let head = null;
let storyId = null;
let place = null;         // выбранная точка: {title, lat, lon}
let view = "cities";      // cities | streets | found
let cities = null;
let streets = null;       // {city, items}; "wait", пока грузятся
let streetTurn = 0;
let found = [];
let filter = "";
let query = "";
let waiting = "";
let asked = 0;
let lastSearch = 0;
const saved = { cc: "", lon: 37.6, lat: 55.75, zoom: 3, home: null };
const camera = { lon: 37.6, lat: 55.75, zoom: 3 };
const tiles = new Map();
const lists = new Map();

const storageKey = () => `path_rpg_v4_city:${storyId}`;

function remember() {
    Object.assign(saved, { lon: camera.lon, lat: camera.lat, zoom: camera.zoom });
    try {
        localStorage.setItem(storageKey(), JSON.stringify(saved));
    } catch { /* Без хранилища выбор живёт до закрытия игры. */ }
}

function restore() {
    Object.assign(saved, { cc: "", lon: 37.6, lat: 55.75, zoom: 3, home: null });
    try {
        Object.assign(saved, JSON.parse(localStorage.getItem(storageKey())) || {});
    } catch { /* Начинаем с выбора страны. */ }
    Object.assign(camera, { lon: saved.lon, lat: saved.lat, zoom: saved.zoom });
}

function nameOf(code, language = "ru") {
    try {
        return new Intl.DisplayNames([language], { type: "region" }).of(code);
    } catch {
        return code;
    }
}

function button(text, handler, on = false) {
    const node = el("button", `button button-secondary${on ? " is-on" : ""}`, text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
}

// Названия с карты пишутся как есть, без добавленной точки.
function named(node) {
    node.dataset.noDot = "";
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

// ------------------------------------------------------------
// Данные карты
// ------------------------------------------------------------

async function search(path, params) {
    // Правила сервиса: не чаще одного запроса в секунду.
    const wait = lastSearch + 1100 - Date.now();
    lastSearch = Date.now() + Math.max(0, wait);
    if (wait > 0) await new Promise((done) => setTimeout(done, wait));

    const url = `${SEARCH}/${path}?${new URLSearchParams({ ...params, format: "jsonv2", "accept-language": "ru" })}`;
    const response = await fetch(url, { referrerPolicy: "origin" });
    if (!response.ok) throw new Error("Поиск сейчас недоступен. Попробуй позже.");
    return response.json();
}

async function overpass(text) {
    if (lists.has(text)) return lists.get(text);

    for (const server of LISTS) {
        try {
            const response = await fetch(server, {
                method: "POST", referrerPolicy: "origin",
                body: new URLSearchParams({ data: text })
            });
            if (!response.ok) continue;
            const answer = await response.json();
            // При перегрузке сервер отвечает пустым списком с пометкой.
            if (answer.remark && !answer.elements.length) continue;
            lists.set(text, answer.elements);
            return answer.elements;
        } catch { /* Пробуем следующий сервер. */ }
    }

    throw new Error("Список сейчас не загрузился. Карта и поиск работают, попробуй позже.");
}

const titleOf = (tags) => tags["name:ru"] || tags.name;

async function loadCities() {
    const code = saved.cc;
    const elements = await overpass(
        `[out:json][timeout:60];area["ISO3166-1"="${code}"]->.a;node["place"~"^(city|town)$"]["name"](area.a);out body qt;`);
    if (code !== saved.cc) return;

    cities = elements.map((item) => ({
        title: titleOf(item.tags), lat: item.lat, lon: item.lon, kind: item.tags.place,
        people: Number(item.tags.population) || 0,
        capital: item.tags.capital === "yes"
    })).sort((a, b) => b.capital - a.capital || b.people - a.people || a.title.localeCompare(b.title, "ru"));
}

async function loadStreets(city) {
    const radius = city.kind === "city" ? 12000 : 4000;
    const turn = ++streetTurn;
    const elements = await overpass(
        `[out:json][timeout:60];way(around:${radius},${city.lat},${city.lon})["highway"]["name"];for (t["name"]){out tags center 1;}`);

    // Пока грузилось, могли выбрать другой город.
    if (turn !== streetTurn) return;

    streets = {
        city: city.title, radius: radius / 1000,
        items: elements.filter((item) => item.center && item.tags?.name)
            .map((item) => ({ title: titleOf(item.tags), lat: item.center.lat, lon: item.center.lon }))
            .sort((a, b) => a.title.localeCompare(b.title, "ru"))
    };
}

/** Долгая работа с подписью «загружаю» и понятной ошибкой. */
async function busy(text, work) {
    const turn = ++asked;
    waiting = text;
    render();

    try {
        await work();
    } catch (error) {
        showToast(error instanceof TypeError ? "Нет связи с картой. Проверь интернет." : error.message, "error");
    }

    if (turn === asked) {
        waiting = "";
        render();
    }
}

// ------------------------------------------------------------
// Карта
// ------------------------------------------------------------

const worldSize = (zoom) => 256 * 2 ** zoom;

function toWorld(lon, lat, zoom) {
    const size = worldSize(zoom);
    const sin = Math.sin(Math.max(-85, Math.min(85, lat)) * Math.PI / 180);
    return [(lon + 180) / 360 * size, (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * size];
}

function fromWorld(x, y, zoom) {
    const size = worldSize(zoom);
    return [((x / size * 360) % 360 + 360) % 360 - 180,
        Math.atan(Math.sinh(Math.PI * (1 - 2 * y / size))) * 180 / Math.PI];
}

function pointAt(x, y) {
    const [cx, cy] = toWorld(camera.lon, camera.lat, camera.zoom);
    return fromWorld(cx + x - canvas.clientWidth / 2, cy + y - canvas.clientHeight / 2, camera.zoom);
}

function screenAt(lon, lat) {
    const [cx, cy] = toWorld(camera.lon, camera.lat, camera.zoom);
    const [x, y] = toWorld(lon, lat, camera.zoom);
    return [x - cx + canvas.clientWidth / 2, y - cy + canvas.clientHeight / 2];
}

function tile(z, x, y) {
    const key = `${z}/${x}/${y}`;
    let image = tiles.get(key);

    if (!image) {
        image = new Image();
        image.referrerPolicy = "origin";
        image.onload = draw;
        image.onerror = () => setTimeout(() => tiles.delete(key), 5000);
        image.src = `${TILES}/${key}.png`;
        tiles.set(key, image);
        if (tiles.size > 300) tiles.delete(tiles.keys().next().value);
    }

    return image;
}

function draw() {
    if (!dialog?.open || !canvas.clientWidth) return;
    const ratio = window.devicePixelRatio || 1;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    const pen = canvas.getContext("2d");
    pen.scale(ratio, ratio);
    pen.fillStyle = "#aad3df";
    pen.fillRect(0, 0, width, height);

    const z = Math.max(0, Math.min(MAX_ZOOM, Math.round(camera.zoom)));
    const size = 256 * 2 ** (camera.zoom - z);
    const [cx, cy] = toWorld(camera.lon, camera.lat, camera.zoom);
    const left = cx - width / 2;
    const top = cy - height / 2;
    const count = 2 ** z;

    for (let x = Math.floor(left / size); x * size < left + width; x += 1) {
        for (let y = Math.floor(top / size); y * size < top + height; y += 1) {
            if (y < 0 || y >= count) continue;
            const image = tile(z, ((x % count) + count) % count, y);
            if (image.complete && image.naturalWidth) {
                pen.drawImage(image, x * size - left, y * size - top, size + 0.5, size + 0.5);
            }
        }
    }

    const mark = (point, icon) => {
        if (!point) return;
        const [x, y] = screenAt(point.lon, point.lat);
        pen.font = "26px sans-serif";
        pen.textAlign = "center";
        pen.textBaseline = "bottom";
        pen.fillText(icon, x, y);
    };
    mark(saved.home, "🏠");
    mark(place, "📍");
}

function zoomBy(step, x = canvas.clientWidth / 2, y = canvas.clientHeight / 2) {
    const [lon, lat] = pointAt(x, y);
    camera.zoom = Math.max(2, Math.min(MAX_ZOOM, camera.zoom + step));
    // Точка под пальцем остаётся на месте.
    const [px, py] = toWorld(lon, lat, camera.zoom);
    [camera.lon, camera.lat] = fromWorld(px - x + canvas.clientWidth / 2, py - y + canvas.clientHeight / 2, camera.zoom);
    draw();
}

function go(point, zoom) {
    Object.assign(camera, { lon: point.lon, lat: point.lat, zoom });
    place = { title: point.title, lat: point.lat, lon: point.lon };
    remember();
    render();
}

/** Нажатие по карте узнаёт адрес этого места. */
function tap(x, y) {
    const [lon, lat] = pointAt(x, y);
    const zoom = Math.max(3, Math.min(18, Math.round(camera.zoom)));
    busy("Узнаю адрес…", async () => {
        const answer = await search("reverse", { lat: lat.toFixed(6), lon: lon.toFixed(6), zoom });
        if (!answer.display_name) throw new Error("Здесь нет адреса. Приблизь карту.");
        place = { title: answer.display_name, lat, lon };
    });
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

        if (points.size > 1) {
            const [a, b] = [...points.values()];
            const now = Math.hypot(a[0] - b[0], a[1] - b[1]);
            if (spread && now) zoomBy(Math.log2(now / spread), (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
            spread = now;
            moved = 99;
            return;
        }

        const dx = event.offsetX - before[0];
        const dy = event.offsetY - before[1];
        moved += Math.abs(dx) + Math.abs(dy);
        const [cx, cy] = toWorld(camera.lon, camera.lat, camera.zoom);
        [camera.lon, camera.lat] = fromWorld(cx - dx, cy - dy, camera.zoom);
        draw();
    });

    const up = (event) => {
        if (!points.delete(event.pointerId) || points.size) return;
        if (event.type === "pointerup" && moved < 8) tap(event.offsetX, event.offsetY);
        else remember();
        spread = 0;
    };
    canvas.addEventListener("pointerup", up);
    canvas.addEventListener("pointercancel", up);
    canvas.addEventListener("wheel", (event) => {
        event.preventDefault();
        zoomBy(event.deltaY < 0 ? 0.5 : -0.5, event.offsetX, event.offsetY);
    }, { passive: false });
}

// ------------------------------------------------------------
// Панель
// ------------------------------------------------------------

async function chooseCountry(code) {
    saved.cc = code;
    cities = null;
    streets = null;
    found = [];
    place = null;
    filter = "";
    view = "cities";
    remember();
    if (!code) return render();

    await busy(`Загружаю страну: ${nameOf(code)}…`, async () => {
        const [area] = await search("search", { q: nameOf(code, "en"), countrycodes: code.toLowerCase(), featureType: "country", limit: 1 });

        if (area && saved.cc === code) {
            const [south, north, west, east] = area.boundingbox.map(Number);
            const span = Math.max(east - west, (north - south) * 2);
            // Страны через край света показываются по центру.
            camera.zoom = span > 180 ? 3 : Math.max(3, Math.min(11, Math.floor(Math.log2(360 / span) + 1)));
            camera.lon = Number(area.lon);
            camera.lat = Number(area.lat);
            remember();
            draw();
        }

        await loadCities();
    });
}

function find() {
    const text = query.trim();
    if (!text) return;
    view = "found";
    busy("Ищу…", async () => {
        const answer = await search("search", { q: text, countrycodes: saved.cc.toLowerCase(), limit: 20 });
        found = answer.map((item) => ({ title: item.display_name, lat: Number(item.lat), lon: Number(item.lon) }));
    });
}

function input(placeholder, value, onInput, onEnter) {
    const node = el("input", "coop-input");
    node.placeholder = placeholder;
    node.value = value;
    node.maxLength = 100;
    node.addEventListener("input", () => onInput(node.value));
    node.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && onEnter) onEnter();
    });
    return node;
}

/** Список с отбором по названию; показывает первые строки, остальное — по отбору. */
function listing(items, pick, label) {
    const box = el("div", "city-list");
    const fill = () => {
        const text = filter.trim().toLowerCase();
        const match = items.filter((item) => item.title.toLowerCase().includes(text));
        box.replaceChildren(...match.slice(0, SHOWN).map((item) => named(button(label(item), () => pick(item)))),
            ...(match.length > SHOWN ? [line(`Показано ${SHOWN} из ${match.length}. Введи часть названия.`)] : []),
            ...(match.length ? [] : [line("Ничего не нашлось.")]));
    };
    fill();
    return [input("Отбор по названию", filter, (value) => {
        filter = value;
        fill();
    }), box];
}

function placeCard() {
    if (!place) return [];
    const where = place.title;
    const box = el("div", "city-place");
    box.append(named(el("strong", "", where)), row(
        button("🚶 Отправиться сюда", () => {
            dialog.close();
            document.dispatchEvent(new CustomEvent("rpg:order", {
                detail: `Отправляюсь по адресу: ${where}. Опиши дорогу и что там происходит.`
            }));
        }),
        button("🏠 Здесь мой дом", () => {
            saved.home = { ...place };
            remember();
            render();
        }),
        ...(view === "streets" || !cities ? [] : [button("🛣 Улицы рядом", () => openStreets({ ...place, kind: "town" }))])));
    return [box];
}

function openStreets(city) {
    view = "streets";
    filter = "";
    streets = "wait";
    busy(`Загружаю улицы: ${city.title}…`, async () => {
        try {
            await loadStreets(city);
        } finally {
            if (streets === "wait") streets = null;
        }
    });
}

function body() {
    const select = el("select", "coop-input");
    select.setAttribute("aria-label", "Страна героя");
    select.append(new Option("Выбери страну героя", ""), ...CODES.map((code) => [nameOf(code), code])
        .sort((a, b) => a[0].localeCompare(b[0], "ru"))
        .map(([title, code]) => new Option(title, code)));
    select.value = saved.cc;
    select.addEventListener("change", () => chooseCountry(select.value));

    if (!saved.cc) {
        return [select, line("Выбери страну, где живёт герой. Появятся все её города, а на карте — улицы и дома."),
            ...placeCard()];
    }

    const nodes = [select,
        input("Город, улица, дом, место", query, (value) => { query = value; }, find),
        row(button("🔎 Найти", find),
            button("Города", () => {
                view = "cities";
                filter = "";
                if (cities) render();
                else busy("Загружаю города…", loadCities);
            }, view === "cities"),
            ...(saved.home ? [button("🏠 Домой", () => go(saved.home, 17))] : [])),
        ...placeCard()];

    if (waiting) return [...nodes, line(waiting)];

    if (view === "found") {
        nodes.push(...(found.length
            ? found.map((item) => named(button(item.title, () => go(item, 17))))
            : [line("Ничего не нашлось. Уточни запрос.")]));
    } else if (view === "streets") {
        if (streets === "wait") nodes.push(line("Загружаю улицы…"));
        else nodes.push(...(streets
            ? [line(`Улицы в радиусе ${streets.radius} км: ${streets.city}. Всего: ${streets.items.length}.`),
                ...listing(streets.items, (item) => go({ ...item, title: `${item.title}, ${streets.city}, ${nameOf(saved.cc)}` }, 17), (item) => item.title)]
            : [line("Улицы не загрузились.")]));
    } else if (cities) {
        nodes.push(line(`Городов: ${cities.length}. Нажми на город, чтобы увидеть его улицы.`),
            ...listing(cities, (city) => {
                go({ ...city, title: `${city.title}, ${nameOf(saved.cc)}` }, city.kind === "city" ? 12 : 14);
                openStreets(city);
            }, (city) => `${city.capital ? "★ " : ""}${city.title}${city.people ? ` · ${city.people.toLocaleString("ru-RU")}` : ""}`));
    } else {
        nodes.push(button("Загрузить города", () => busy("Загружаю города…", loadCities)));
    }

    return nodes;
}

function render() {
    if (!dialog) return;
    const scroll = side.scrollTop;
    side.replaceChildren(...body());
    side.scrollTop = scroll;
    draw();
}

function build() {
    dialog = el("dialog", "front-dialog city-dialog");
    dialog.setAttribute("aria-label", "Карта страны");
    head = el("div", "front-head");
    head.append(el("strong", "", "🏙 Моя страна"), button("Закрыть", () => dialog.close()));
    const frame = el("div", "front-body");
    const stage = el("div", "front-stage");
    canvas = el("canvas");
    canvas.setAttribute("aria-label", "Карта с городами и улицами");
    const zooms = el("div", "front-zoom");
    zooms.append(button("+", () => zoomBy(1)), button("−", () => zoomBy(-1)));
    const credit = el("a", "city-credit", "© участники OpenStreetMap");
    credit.href = "https://www.openstreetmap.org/copyright";
    credit.target = "_blank";
    credit.rel = "noopener";
    credit.dataset.noDot = "";
    stage.append(canvas, zooms, credit);
    side = el("div", "front-side");
    frame.append(stage, side);
    dialog.append(head, frame);
    document.body.append(dialog);
    controls();
    new ResizeObserver(draw).observe(stage);
    dialog.addEventListener("close", remember);
}

export function openCity() {
    const id = getChatState().storyId;
    if (!id) return;
    if (!dialog) build();

    if (id !== storyId) {
        storyId = id;
        restore();
        cities = null;
        streets = null;
        found = [];
        place = null;
        query = "";
        filter = "";
        view = "cities";
    }

    dialog.showModal();
    render();
    if (saved.cc && !cities && view === "cities") busy("Загружаю города…", loadCities);
}
