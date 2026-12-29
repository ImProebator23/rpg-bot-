"use strict";

/**
 * Карта и меню для жанров обычной жизни (романтика, детектив и другие):
 * настоящая карта города героя с соседними городами и разделы по жанру.
 * Ничего военного и государственного здесь нет.
 */

import { api } from "./api.js";
import { getChatState } from "./chat.js";
import { openCity, overpass, search } from "./citymap.js";
import { cityNames } from "./citynames.js";
import { createTileMap, credit } from "./tilemap.js";
import { showToast } from "./app.js";
import { el } from "./ui.js";

const AROUND = 100000;      // соседние города, метры
const NEAR = 4000;          // места рядом, метры

// Разделы мест: [название, [[ключ карты, значения]]].
const CAFES = ["☕ Кафе и рестораны", [["amenity", "cafe|restaurant"]]];
const BARS = ["🍸 Бары и танцы", [["amenity", "bar|pub|nightclub"]]];
const PARKS = ["🌳 Парки и сады", [["leisure", "park|garden"]]];
const BANKS = ["🏦 Банки", [["amenity", "bank|bureau_de_change"]]];
const POLICE = ["🚓 Полиция", [["amenity", "police"]]];
const HOSPITALS = ["🏥 Больницы и аптеки", [["amenity", "hospital|clinic|pharmacy"]]];
const HOTELS = ["🏨 Гостиницы", [["tourism", "hotel|hostel|guest_house"]]];

const ROMANCE = {
    pin: "❤️",
    dates: [CAFES, ["🎭 Кино и театры", [["amenity", "cinema|theatre"]]], PARKS,
        ["🖼 Музеи и виды", [["tourism", "museum|gallery|viewpoint"]]], BARS],
    gifts: [["💐 Цветы", [["shop", "florist"]]], ["💍 Украшения", [["shop", "jewelry"]]],
        ["🍫 Сладости", [["shop", "confectionery|chocolate|pastry"]]], ["🎁 Подарки и книги", [["shop", "gift|books"]]]],
    style: [["👗 Одежда и обувь", [["shop", "clothes|boutique|shoes"]]],
        ["💇 Причёска и красота", [["shop", "hairdresser|beauty|cosmetics|perfumery"]]]]
};

// Жанр: значок дома, свои места и действия.
const GENRES = {
    detective: {
        places: [POLICE, ["⚖️ Суд и архивы", [["amenity", "courthouse|library"]]], HOSPITALS, HOTELS, BARS],
        acts: [["🔍 Осмотреть место", "Внимательно осматриваю место и ищу улики"],
            ["🗣 Опросить свидетелей", "Опрашиваю свидетелей и записываю показания"],
            ["🕶 Проследить", "Незаметно слежу за подозреваемым"],
            ["🧩 Сопоставить улики", "Сопоставляю все улики и строю версию"],
            ["👉 Назвать виновного", "Собираю всех и называю виновного, объясняя доказательства"]]
    },
    crime: {
        places: [BARS, BANKS, ["💎 Ломбарды и казино", [["shop", "pawnbroker"], ["amenity", "casino"]]], POLICE],
        acts: [["🔭 Разведать", "Разведываю обстановку и запасные выходы"],
            ["🤝 Встретиться со своими", "Встречаюсь со своими людьми и обсуждаю дело"],
            ["💬 Договориться", "Предлагаю сделку и торгуюсь о доле"],
            ["🌙 Залечь на дно", "Залегаю на дно и заметаю следы"]]
    },
    business: {
        places: [BANKS, ["🏢 Деловые центры", [["amenity", "coworking_space|conference_centre"], ["office", "company"]]],
            ["🛒 Рынки и торговые центры", [["amenity", "marketplace"], ["shop", "mall"]]], CAFES],
        acts: [["📈 Провести переговоры", "Провожу переговоры с партнёрами"],
            ["💰 Найти инвестора", "Презентую проект инвестору"],
            ["🧑‍💼 Нанять сотрудника", "Провожу собеседования и нанимаю сотрудника"],
            ["📣 Запустить рекламу", "Запускаю рекламную кампанию"]]
    },
    spy: {
        places: [["🏛 Посольства", [["amenity", "embassy"], ["office", "diplomatic"]]], HOTELS,
            ["🚉 Вокзалы и аэропорты", [["railway", "station"], ["aeroway", "aerodrome"]]], CAFES],
        acts: [["📨 Встретить связного", "Иду на встречу со связным"],
            ["👀 Проверить слежку", "Проверяю, нет ли за мной слежки"],
            ["🗃 Заложить тайник", "Оставляю сообщение в тайнике"],
            ["🎯 Получить задание", "Выхожу на связь и получаю новое задание"]]
    },
    horror: {
        places: [["🪦 Кладбища", [["landuse", "cemetery"], ["amenity", "grave_yard"]]],
            ["🏚 Старинные здания", [["historic", "ruins|castle|manor"]]],
            ["⛪ Храмы", [["amenity", "place_of_worship"]]], HOSPITALS],
        acts: [["🔦 Осмотреться", "Зажигаю свет и осматриваюсь"],
            ["🗣 Расспросить старожилов", "Расспрашиваю местных о том, что здесь случилось"],
            ["📖 Изучить записи", "Ищу старые записи об этом месте"],
            ["🏃 Бежать", "Не оглядываясь, бегу отсюда"]]
    },
    superheroes: {
        places: [POLICE, HOSPITALS, BANKS, ["🗼 Высокие точки", [["tourism", "viewpoint"], ["man_made", "tower"]]]],
        acts: [["🦸 Патрулировать", "Выхожу патрулировать город"],
            ["🆘 Спасти людей", "Спешу на помощь людям в беде"],
            ["🎭 Скрыть личность", "Возвращаюсь к обычной жизни и скрываю личность"],
            ["💪 Тренировать силу", "Тренирую свою способность"]]
    },
    zombie: {
        places: [HOSPITALS, ["🥫 Еда и вода", [["shop", "supermarket|convenience"]]],
            ["⛽ Топливо и инструменты", [["amenity", "fuel"], ["shop", "hardware|doityourself"]]],
            ["🚒 Убежища", [["amenity", "police|fire_station|school"]]]],
        acts: [["👣 Разведать", "Тихо разведываю округу"],
            ["🎒 Собрать припасы", "Ищу и собираю припасы"],
            ["🔨 Укрепить убежище", "Укрепляю наше убежище"],
            ["📻 Искать выживших", "Пытаюсь связаться с другими выжившими"]]
    },
    real_life: {
        places: [CAFES, PARKS, ["🏋 Спорт", [["leisure", "fitness_centre|sports_centre"]]],
            ["🎓 Учёба и книги", [["amenity", "university|college|library"]]],
            ["🛍 Магазины", [["shop", "mall|supermarket"]]]],
        acts: [["💼 Пойти на работу", "Отправляюсь на работу"],
            ["📞 Позвонить другу", "Звоню другу и зову встретиться"],
            ["🏃 Заняться спортом", "Иду заниматься спортом"],
            ["🛋 Отдохнуть", "Устраиваю себе отдых"]]
    }
};

// Признания и жесты: [кнопка, действие с именем].
const LETTERS = [
    ["💌 Написать записку", (who) => `Пишу тёплую записку для ${who}`],
    ["📞 Позвонить", (who) => `Звоню, чтобы услышать ${who}`],
    ["🌷 Сделать комплимент", (who) => `Делаю искренний комплимент для ${who}`],
    ["💃 Пригласить на танец", (who) => `Приглашаю на танец ${who}`],
    ["❤️ Признаться в чувствах", (who) => `Честно признаюсь в своих чувствах для ${who}`],
    ["🕊 Помириться", (who) => `Ищу примирения и прошу прощения у ${who}`],
    ["💍 Сделать предложение", (who) => `Делаю предложение руки и сердца для ${who}`]
];

const KINDS = {
    stranger: "Незнакомец", acquaintance: "Знакомство", friend: "Дружба", close_friend: "Близкая дружба",
    family: "Семья", partner: "Пара", spouse: "Брак", colleague: "Коллеги", companion: "Спутники",
    mentor: "Наставник", student: "Ученик", leader: "Начальство", subordinate: "Подчинённый",
    ally: "Союзники", rival: "Соперничество", enemy: "Вражда", neutral: "Нейтрально", custom: "Особые отношения"
};
const METRICS = [["affection", "❤️ Чувства"], ["sympathy", "😊 Симпатия"], ["trust", "🤝 Доверие"],
    ["respect", "🎖 Уважение"], ["jealousy", "😒 Ревность"], ["hostility", "⚡ Неприязнь"]];

function read(key) {
    try {
        return JSON.parse(localStorage.getItem(key));
    } catch {
        return null;
    }
}

function write(key, value) {
    try {
        localStorage.setItem(key, JSON.stringify(value));
    } catch { /* Без хранилища выбор живёт до закрытия игры. */ }
}

const townOf = (item) => ({
    name: item.name || String(item.display_name).split(",")[0],
    title: item.display_name, lat: Number(item.lat), lon: Number(item.lon),
    cc: String(item.address?.country_code || "").toUpperCase()
});

const lookup = (name) => search("search", { q: name, featureType: "settlement", addressdetails: 1, limit: 6 });

/** Первое название из текстов, которое действительно оказалось городом. */
async function detect(texts) {
    let tries = 0;

    for (const variants of cityNames(texts)) {
        for (const name of variants) {
            if (tries >= 6) return null;
            tries += 1;
            const match = (await lookup(name)).find((item) =>
                ["city", "town"].includes(item.addresstype) && item.name?.toLowerCase() === name.toLowerCase());
            if (match) return townOf(match);
        }
    }

    return null;
}

function distance(a, b) {
    const rad = Math.PI / 180;
    const x = (b.lon - a.lon) * rad * Math.cos((a.lat + b.lat) * rad / 2);
    const y = (b.lat - a.lat) * rad;
    return Math.round(Math.hypot(x, y) * 6371);
}

function button(text, handler, className = "") {
    const node = el("button", className, text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
}

// Названия из карты и истории пишутся как есть.
function named(node) {
    node.dataset.noDot = "";
    return node;
}

const note = (text) => el("p", "gm-muted", text);
const heading = (text) => el("h4", "city-sub", text);

/**
 * parts — части окна карты, order(text) — положить действие в поле ввода,
 * circle() — открыть команду жанра, changed() — перерисовать окно.
 */
export function createCityPlay({ parts, order, circle, changed }) {
    const camera = { lon: 45, lat: 55, zoom: 3 };
    let canvas = null;
    let map = null;
    let storyId = null;
    let genre = "";
    let town = null;          // город героя
    let around = [];          // соседние города
    let spots = [];           // найденные места открытого раздела
    let spot = null;          // выбранное место
    let person = "";          // выбранный знакомый
    let people = null;
    let peopleTurn = -1;
    let section = "";
    let category = "";
    let waiting = "";
    let options = [];         // варианты при поиске города вручную
    let query = "";
    let token = 0;
    let searchedTurn = -1;    // на каком ходу искали город в тексте

    const key = () => `path_rpg_v4_home:${storyId}`;
    const setup = () => (genre === "romance" ? ROMANCE : GENRES[genre] || GENRES.real_life);
    const pin = () => (genre === "romance" ? "❤️" : "🏠");

    function sections() {
        const tail = [["diary", "📔", "Дневник"]];
        const team = genre === "real_life" ? [] : [["circle", genre === "romance" ? "👭" : "🤝", "Круг"]];

        if (genre === "romance") {
            return [["city", "📍", "Город"], ["people", "💞", "Отношения"], ["dates", "🌹", "Свидания"],
                ["gifts", "💐", "Подарки"], ["style", "👗", "Образ"], ["letters", "💌", "Признания"],
                ...team, ...tail];
        }

        return [["city", "📍", "Город"], ["people", "👥", "Знакомые"], ["places", "📌", "Места"],
            ["acts", "⚡", "Действия"], ...team, ...tail];
    }

    // --------------------------------------------------------
    // Карта
    // --------------------------------------------------------

    function overlay(pen, screenAt, width, height) {
        const taken = [];

        const label = (point, text, size, color) => {
            const [x, y] = screenAt(point.lon, point.lat);
            if (x < -40 || y < -20 || x > width + 40 || y > height + 20) return;
            pen.font = `${size >= 15 ? "700 " : ""}${size}px sans-serif`;
            const half = pen.measureText(text).width / 2 + 3;
            const box = [x - half, y + 4, x + half, y + size + 9];
            if (taken.some((o) => box[0] < o[2] && box[2] > o[0] && box[1] < o[3] && box[3] > o[1])) return;
            taken.push(box);
            pen.beginPath();
            pen.arc(x, y, 3.5, 0, 2 * Math.PI);
            pen.fillStyle = color;
            pen.fill();
            pen.textAlign = "center";
            pen.textBaseline = "top";
            pen.lineWidth = 3.5;
            pen.strokeStyle = "#fff";
            pen.strokeText(text, x, y + 5);
            pen.fillStyle = color;
            pen.fillText(text, x, y + 5);
        };

        const mark = (point, icon) => {
            const [x, y] = screenAt(point.lon, point.lat);
            pen.font = "26px sans-serif";
            pen.textAlign = "center";
            pen.textBaseline = "bottom";
            pen.fillStyle = "#000";
            pen.fillText(icon, x, y);
        };

        if (town) {
            mark(town, pin());
            label(town, town.name, 16, "#8a1030");
        }

        for (const city of around) label(city, city.name, city.kind === "city" ? 13 : 11, "#1c2440");

        for (const item of spots) {
            const [x, y] = screenAt(item.lon, item.lat);
            if (camera.zoom >= 15) label(item, item.name, 11, "#7a1f6a");
            else {
                pen.beginPath();
                pen.arc(x, y, 4, 0, 2 * Math.PI);
                pen.fillStyle = "#c2247a";
                pen.fill();
            }
        }

        if (spot) mark(spot, "📍");
    }

    function show(point, zoom) {
        Object.assign(camera, { lon: point.lon, lat: point.lat, zoom });
        map?.draw();
    }

    function tap(x, y) {
        const near = [...spots, ...around].find((item) => {
            const [sx, sy] = map.screenAt(item.lon, item.lat);
            return Math.hypot(sx - x, sy - y) < 16;
        });

        if (near) {
            choose(near);
            return;
        }

        const [lon, lat] = map.pointAt(x, y);
        const zoom = Math.max(3, Math.min(18, Math.round(camera.zoom)));
        run("Узнаю адрес…", async () => {
            const answer = await search("reverse", { lat: lat.toFixed(6), lon: lon.toFixed(6), zoom });
            if (!answer.display_name) throw new Error("Здесь нет адреса. Приблизь карту.");
            spot = { name: answer.name || answer.display_name.split(",").slice(0, 2).join(","),
                full: answer.display_name, lat, lon };
            section ||= "city";
        });
    }

    function choose(item) {
        spot = item;
        section ||= "city";
        show(item, Math.max(camera.zoom, item.kind ? 12 : 16));
        changed();
    }

    // --------------------------------------------------------
    // Данные
    // --------------------------------------------------------

    /** Долгая работа: подпись ожидания, понятная ошибка, устаревший ответ отбрасывается. */
    async function run(text, work) {
        const turn = ++token;
        const story = storyId;
        waiting = text;
        changed();

        try {
            await work(() => turn === token && story === storyId);
        } catch (error) {
            if (story === storyId) {
                showToast(error instanceof TypeError ? "Нет связи с картой. Проверь интернет." : error.message, "error");
            }
        }

        if (turn === token && story === storyId) {
            waiting = "";
            changed();
        }
    }

    async function neighbours() {
        const home = town;
        const elements = await overpass(
            `[out:json][timeout:40];node(around:${AROUND},${home.lat},${home.lon})["place"~"^(city|town)$"]["name"];out body qt;`);
        if (home !== town) return;

        around = elements.map((item) => ({
            name: item.tags["name:ru"] || item.tags.name, lat: item.lat, lon: item.lon,
            kind: item.tags.place, people: Number(item.tags.population) || 0
        })).filter((item) => item.name !== home.name || distance(home, item) > 15)
            .sort((a, b) => b.people - a.people || distance(home, a) - distance(home, b)).slice(0, 80);
        map?.draw();
    }

    function settle(next, remember = true) {
        town = next;
        around = [];
        spots = [];
        spot = null;
        options = [];
        category = "";
        if (remember) write(key(), town);
        show(town, 10);
        changed();
        neighbours().then(changed, () => { /* Карта работает и без подписей соседей. */ });
    }

    async function loadPlaces(title, filters) {
        category = title;
        spots = [];
        const home = camera.zoom >= 12 ? { lat: camera.lat, lon: camera.lon } : town;
        const lines = filters.map(([tag, values]) =>
            `nwr(around:${NEAR},${home.lat.toFixed(5)},${home.lon.toFixed(5)})["${tag}"~"^(${values})$"]["name"];`);

        await run("Ищу места рядом…", async (fresh) => {
            const elements = await overpass(`[out:json][timeout:40];(${lines.join("")});out center 200;`);
            if (!fresh() || category !== title) return;

            const seen = new Set();
            spots = elements.map((item) => ({
                name: item.tags["name:ru"] || item.tags.name,
                lat: item.lat ?? item.center?.lat, lon: item.lon ?? item.center?.lon,
                street: [item.tags["addr:street"], item.tags["addr:housenumber"]].filter(Boolean).join(", ")
            })).filter((item) => item.lat !== undefined && !seen.has(item.name + item.street) &&
                seen.add(item.name + item.street))
                .map((item) => ({ ...item, far: distance(home, item) }))
                .sort((a, b) => a.far - b.far || a.name.localeCompare(b.name, "ru")).slice(0, 60);

            if (spots.length) show(home, 14);
        });
    }

    async function loadPeople() {
        const story = storyId;
        const path = `/api/stories/${encodeURIComponent(story)}/world`;
        peopleTurn = getChatState().game?.turn_number ?? 0;

        try {
            const [cast, bonds] = await Promise.all([
                api.get(`${path}/characters`, { limit: 100 }),
                api.get(`${path}/relationships`, { limit: 100 })
            ]);
            if (story !== storyId) return;

            const by = new Map((bonds?.items || []).map((item) => [String(item.character_id), item]));
            people = (cast?.items || []).filter((item) => !item.is_player && item.is_alive !== false)
                .map((item) => ({ ...item, bond: by.get(String(item.id)) || null }))
                .sort((a, b) => (b.bond?.affection || 0) + (b.bond?.sympathy || 0) -
                    (a.bond?.affection || 0) - (a.bond?.sympathy || 0));
        } catch (error) {
            if (story !== storyId) return;
            people = [];
            showToast(error.message, "error");
        }

        changed();
    }

    function findTown() {
        const text = query.trim();
        if (!text) return;
        run("Ищу город…", async (fresh) => {
            const answer = await lookup(text);
            if (!fresh()) return;
            options = answer.map(townOf);
            if (!options.length) showToast("Такой город не нашёлся. Проверь название.", "error");
            if (options.length === 1) settle(options[0]);
        });
    }

    // --------------------------------------------------------
    // Действия
    // --------------------------------------------------------

    const where = () => {
        if (spot) return ` Место: ${spot.name}${spot.street ? `, ${spot.street}` : ""}, ${town?.name || ""}.`;
        return town ? ` Город: ${town.name}.` : "";
    };
    const who = () => person || "человека, который мне нравится";

    function act(text) {
        order(`${text}.${where()}`);
        // На узком экране панель закрывала бы поле ввода.
        if (window.matchMedia("(max-width: 900px)").matches) open("");
    }

    function open(next) {
        section = next;
        category = "";
        spots = [];
        changed();
        map?.draw();
        if (next === "people" || next === "letters") loadPeople();
    }

    // --------------------------------------------------------
    // Панели
    // --------------------------------------------------------

    function townSearch() {
        const field = el("input", "coop-input");
        field.placeholder = "Название города";
        field.maxLength = 80;
        field.value = query;
        field.setAttribute("aria-label", "Город истории");
        field.addEventListener("input", () => { query = field.value; });
        field.addEventListener("keydown", (event) => {
            if (event.key === "Enter") findTown();
        });

        return [field, button("🔎 Найти город", findTown, "gm-wide"),
            ...options.map((item) => named(button(item.title, () => settle(item), "gm-wide")))];
    }

    function spotCard() {
        if (!spot) return [];
        const box = el("div", "city-place");
        box.append(named(el("strong", "", spot.name)));
        if (spot.street) box.append(named(el("small", "", spot.street)));
        if (genre === "romance") {
            box.append(button("🌹 Пригласить сюда", () =>
                act(`Приглашаю ${who()} на свидание`), "gm-wide"));
        }
        box.append(button("🚶 Отправиться сюда", () =>
            act("Отправляюсь туда и смотрю, что там происходит"), "gm-wide"));
        if (spot.kind) box.append(button("🏠 Теперь это мой город", () => settle({ ...spot, title: spot.name, cc: town?.cc || "" }), "gm-wide"));
        box.append(button("Убрать отметку", () => {
            spot = null;
            changed();
            map?.draw();
        }, "gm-wide"));
        return [box];
    }

    function cityPanel() {
        if (!town) {
            return [note("В каком городе происходит история? Напиши название — карта откроется прямо на нём."),
                ...townSearch()];
        }

        const near = [...around].sort((a, b) => distance(town, a) - distance(town, b)).slice(0, 25);

        return [named(el("p", "city-home", `${pin()} ${town.title}`)),
            button("🎯 Показать мой город", () => show(town, 12), "gm-wide"),
            button("🛣 Все улицы и адреса", () => openCity(town), "gm-wide"),
            heading("Города рядом"),
            ...(near.length ? near.map((city) => named(button(`${city.name} · ${distance(town, city)} км`,
                () => choose(city), "gm-wide"))) : [note("Список соседних городов загружается.")]),
            heading("Сменить город"),
            ...townSearch()];
    }

    function placesPanel(list) {
        if (!town) return [note("Сначала выбери город в разделе «Город».")];

        const nodes = [note("Ищу вокруг центра карты. Подвинь карту к нужному району и выбери раздел."),
            ...list.map(([title, filters]) => button(title, () => loadPlaces(title, filters),
                title === category ? "gm-wide is-on" : "gm-wide"))];

        if (category && !waiting) {
            nodes.push(heading(`Нашлось: ${spots.length}`),
                ...spots.map((item) => named(button(`${item.name}${item.far ? ` · ${item.far} км` : ""}`,
                    () => choose(item), "gm-wide"))));
        }

        return nodes;
    }

    function peoplePanel() {
        if (people === null) return [note("Загружаю знакомых…")];

        const meet = button(genre === "romance" ? "✨ Познакомиться с кем-то новым" : "✨ Завести знакомство",
            () => act("Выхожу в люди и знакомлюсь с новым интересным человеком"), "gm-wide");

        if (!people.length) {
            return [note("Знакомых пока нет. Они появятся здесь по ходу истории."), meet];
        }

        return [...people.map((item) => {
            const box = el("div", "gm-card");
            box.append(named(el("strong", "", item.name)));
            const about = [KINDS[item.bond?.relationship_type], item.occupation, item.mood].filter(Boolean).join(" · ");
            if (about) box.append(named(el("small", "", about)));

            for (const [metric, title] of METRICS) {
                const value = item.bond?.[metric] || 0;
                if (!value) continue;
                const bar = el("i");
                bar.style.width = `${Math.max(0, Math.min(100, value))}%`;
                const track = el("div", "gm-track");
                track.append(bar);
                box.append(el("small", "", `${title}: ${value}`), track);
            }

            const actions = el("div", "gm-tabs");
            actions.append(button("Поговорить", () => act(`Разговариваю по душам с ${item.name}`)),
                genre === "romance"
                    ? button("Свидание", () => {
                        person = item.name;
                        act(`Приглашаю на свидание ${item.name}`);
                    })
                    : button("Встретиться", () => act(`Назначаю встречу: ${item.name}`)),
                ...(genre === "romance" ? [button(person === item.name ? "✓ Выбран" : "Выбрать", () => {
                    person = item.name;
                    changed();
                }, person === item.name ? "is-on" : "")] : []));
            box.append(actions);
            return box;
        }), meet];
    }

    function lettersPanel() {
        const select = el("select", "coop-input");
        select.setAttribute("aria-label", "Кому");
        select.append(new Option("Тому, кто мне нравится", ""),
            ...(people || []).map((item) => new Option(item.name, item.name)));
        select.value = person;
        select.addEventListener("change", () => { person = select.value; });

        return [note("Выбери, кому, и жест. Действие появится в поле ввода, его можно дописать."), select,
            ...LETTERS.map(([title, make]) => button(title, () => act(make(who())), "gm-wide"))];
    }

    function diaryPanel() {
        const turns = getChatState().messages.filter((message) => message.role === "assistant").slice(-10).reverse();
        if (!turns.length) return [note("Записей пока нет. Они появятся после первого хода.")];

        return turns.map((message) => {
            const box = el("div", "gm-card");
            box.append(el("small", "", `Ход ${message.turn_number}`),
                named(el("span", "", String(message.content).split(/(?<=[.!?…])\s/).slice(0, 2).join(" "))));
            return box;
        });
    }

    function body() {
        if (section === "people") return peoplePanel();
        if (section === "dates") return placesPanel(ROMANCE.dates);
        if (section === "gifts") {
            return [button("🎁 Вручить подарок", () => act(`Дарю подарок для ${who()}`), "gm-wide"),
                ...placesPanel(ROMANCE.gifts)];
        }
        if (section === "style") {
            return [button("🎒 Мой гардероб и вещи", () => document.getElementById("chat-sheet")?.click(), "gm-wide"),
                button("✨ Нарядиться для встречи", () => act("Тщательно выбираю наряд и привожу себя в порядок перед встречей"), "gm-wide"),
                ...placesPanel(ROMANCE.style)];
        }
        if (section === "letters") return lettersPanel();
        if (section === "places") return placesPanel(setup().places || []);
        if (section === "acts") {
            return (setup().acts || []).map(([title, text]) => button(title, () => act(text), "gm-wide"));
        }
        if (section === "diary") return diaryPanel();
        return cityPanel();
    }

    function renderPanel() {
        parts.panel.hidden = !section;
        parts.root.classList.toggle("has-panel", Boolean(section));
        if (!section) return;

        const [, icon, title] = sections().find(([code]) => code === section) || ["", "📍", "Город"];
        const head = el("div", "gm-row");
        head.append(el("h3", "", `${icon} ${title}`), button("×", () => open(""), "gm-close"));

        // Перерисовка не должна сбивать набор названия и прокрутку.
        const typing = parts.panel.contains(document.activeElement) && document.activeElement.matches("input");
        const scroll = parts.panel.dataset.section === section ? parts.panel.scrollTop : 0;
        parts.panel.dataset.section = section;
        parts.panel.replaceChildren(head, ...spotCard(), ...(waiting ? [note(waiting)] : []), ...body());
        parts.panel.scrollTop = scroll;
        if (typing) parts.panel.querySelector("input")?.focus();
    }

    function renderRail() {
        parts.rail.replaceChildren(...sections().map(([code, icon, title]) => {
            const node = button("", () => {
                if (code === "circle") circle();
                else open(section === code ? "" : code);
            }, `gm-rail-button${code === "city" ? " gm-front" : ""}${code === section ? " is-on" : ""}`);
            node.append(el("span", "gm-icon", icon), el("span", "", title));
            return node;
        }));
    }

    function renderTools(full, toggleFull, close) {
        parts.layers.replaceChildren();
        parts.tools.replaceChildren(
            button("🔍−", () => map.zoomBy(-1)),
            button("🎯 Мой город", () => (town ? show(town, 12) : open("city"))),
            button("🔍+", () => map.zoomBy(1)),
            button(full ? "⤡ Свернуть" : "⤢ Весь экран", toggleFull),
            button("✕", close),
            credit());
    }

    function render() {
        renderRail();
        renderPanel();
        map?.draw();
    }

    // --------------------------------------------------------
    // Подключение к окну карты
    // --------------------------------------------------------

    function mount() {
        if (canvas?.isConnected) return;
        canvas = el("canvas");
        canvas.setAttribute("aria-label", "Карта города");
        parts.stage.replaceChildren(canvas);
        map = createTileMap(canvas, { camera, onTap: tap, overlay });
        new ResizeObserver(() => map.draw()).observe(canvas);
    }

    async function begin(ask) {
        searchedTurn = getChatState().game?.turn_number ?? 0;
        const saved = read(key());
        if (saved) {
            settle(saved, false);
            return;
        }

        const chat = getChatState();
        const texts = [chat.game?.location,
            ...chat.messages.filter((message) => message.role === "user").slice(0, 3).map((message) => message.content),
            chat.game?.title];

        await run("Ищу город из твоей истории…", async (fresh) => {
            const found = await detect(texts);
            if (fresh() && !town && found) settle(found);
        });

        // Город не назван — сразу спрашиваем.
        if (ask && !town && !section) open("city");
    }

    /** Вызывается при каждом обновлении истории; повторные вызовы ничего не сбрасывают. */
    function sync(id, nextGenre) {
        mount();

        if (id !== storyId) {
            storyId = id;
            genre = nextGenre;
            Object.assign(camera, { lon: 45, lat: 55, zoom: 3 });
            token += 1;
            town = null;
            around = [];
            spots = [];
            spot = null;
            person = "";
            people = null;
            peopleTurn = -1;
            options = [];
            query = "";
            waiting = "";
            category = "";
            section = window.matchMedia("(min-width: 1100px)").matches ? "city" : "";
            begin(true);
        } else if (!town && !waiting && searchedTurn !== (getChatState().game?.turn_number ?? 0)) {
            // Город мог прозвучать в новом ходу.
            begin(false);
        } else if ((section === "people" || section === "letters") &&
            peopleTurn !== (getChatState().game?.turn_number ?? 0)) {
            loadPeople();
        }

        render();
    }

    function reset() {
        storyId = null;
        canvas = null;
        token += 1;
        section = "";
        delete parts.panel.dataset.section;
    }

    return { sync, render, renderTools, reset, open, town: () => town };
}
