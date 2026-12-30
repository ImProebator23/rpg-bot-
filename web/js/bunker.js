"use strict";

/**
 * «Бункер»: настольная игра на 4–16 человек — с ботами или с друзьями по сети.
 * Все правила считает сервер; здесь только стол.
 */

import { api } from "./api.js";
import { cover } from "./bunker-art.js";
import { createSound } from "./bunker-sound.js";
import { createVoice } from "./bunker-voice.js";
import { createWorld } from "./bunker-world.js";
import { el } from "./ui.js";

const POLL_MS = 4000;       // запасной опрос, если быстрая связь пропала
const LIVE_MS = 350;        // обмен положениями с друзьями
const SOLO_MS = 700;        // с ботами спешить некуда

let dialog = null;
let title = null;
let board = null;
let talk = null;
let messages = null;
let entry = null;
let game = null;
let catalog = null;
let busy = false;
let timer = null;
let shown = "";
let stage = null;
let hud = null;
let tools = null;
let world = null;          // ходьба по бункеру
let worldKey = "";
let ticket = "";
let map = null;
let liveTimer = null;
let liveFails = 0;
let fetched = 0;
let outbox = [];
let voice = null;
let panel = false;         // открыт ли стол с картами поверх бункера
let chatOpen = false;
let unread = 0;
let heard = 0;
let retro = readStyle();   // пиксельная графика или чёткая

let sound = null;
let noticeBox = null;       // одно сообщение внутри окна игры
let noticeTimer = null;
let menu = null;            // окно поверх мира: "main", "settings", "help", "camera"
let menuBox = null;
let seen = "";              // что показала камера
let ambience = null;
let sensitivity = readNumber("path_bunker_mouse", 1, 0.3, 2.5);

function readNumber(key, fallback, low, high) {
    try {
        const value = Number(localStorage.getItem(key) ?? fallback);
        return value >= low && value <= high ? value : fallback;
    } catch {
        return fallback;
    }
}

function readStyle() {
    try {
        return localStorage.getItem("path_bunker_style") !== "clean";
    } catch {
        return true;
    }
}

function saveStyle() {
    try {
        localStorage.setItem("path_bunker_style", retro ? "retro" : "clean");
    } catch { /* Настройка не сохранится — не страшно. */ }
}

/** Сообщение живёт внутри окна: видно поверх мира и поворачивается вместе с ним. */
function notice(text, type = "info") {
    if (!noticeBox || !text) return;
    noticeBox.textContent = text;
    noticeBox.classList.toggle("is-bad", type === "error");
    noticeBox.setAttribute("role", type === "error" ? "alert" : "status");
    noticeBox.hidden = false;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { noticeBox.hidden = true; }, Math.min(9000, 2500 + text.length * 40));
}

function button(text, handler, on = false) {
    const node = el("button", `button button-secondary${on ? " is-on" : ""}`, text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
}

// Имена, карты и чужие сообщения показываются как есть, без добавленной точки.
function named(node) {
    node.dataset.noDot = "";
    return node;
}

const line = (text) => el("p", "sheet-line", text);
const heading = (text) => el("h3", "", text);

function box(className, ...nodes) {
    const node = el("div", className);
    node.append(...nodes.filter(Boolean));
    return node;
}

function select(options, value) {
    const node = el("select", "coop-input");
    node.append(...options.map(([key, text]) => new Option(text, key)));
    node.value = value;
    return node;
}

function labelled(text, field) {
    return box("bunker-field", el("span", "", text), field);
}

// ------------------------------------------------------------
// Связь с сервером
// ------------------------------------------------------------

/** Что изменилось за столом — это должно быть слышно. */
function hear(before, after) {
    if (!before || !after || before.code !== after.code || before.phase === "lobby") {
        if (before?.phase === "lobby" && after && after.phase !== "lobby") sound.play("stage");
        return;
    }

    if (after.phase === "done" && before.phase !== "done") {
        sound.play(after.result.won ? "win" : "lose");
        return;
    }

    const broken = (table) => Object.values(table.world?.systems || {}).filter((item) => !item.state).length;

    if (after.round > before.round) sound.play("stage");
    else if (after.phase !== before.phase && after.phase.endsWith("vote")) sound.play("alert");
    if (broken(after) > broken(before)) sound.play("break");
    if (after.offers?.length > (before.offers?.length || 0)) sound.play("chime");
    if (after.chat.length > before.chat.length && after.chat.at(-1).seat !== after.you) sound.play("message");
}

function take(data) {
    if (data.game?.message) notice(data.game.message, "success");
    // Опоздавший ответ опроса не должен откатывать стол назад.
    if (game && data.game?.code === game.code && data.game.version < game.version) return;
    hear(game, data.game);
    game = data.game;
    catalog = data.catalog;
    render();
}

async function call(work) {
    if (busy) return null;
    busy = true;
    dialog.classList.add("is-busy");

    try {
        const data = await work();
        take(data);
        return data;
    } catch (error) {
        sound.play("error");
        notice(error.message, "error");
        return null;
    } finally {
        busy = false;
        dialog.classList.remove("is-busy");
    }
}

const act = (action, value = null) => call(() => api.post("/api/bunker/act", { action, value }));

async function refresh() {
    if (busy || document.hidden) return;
    fetched = Date.now();

    try {
        const data = await api.get("/api/bunker");
        if (!busy) take(data);
    } catch { /* Связь вернётся — стол обновится на следующем круге. */ }
}

function poll() {
    // Обычно об изменениях сообщает быстрая связь.
    if (dialog?.open && game && game.friends && liveFails > 2) refresh();
}

/** Частый обмен: кто где стоит, голос и номер состояния стола. */
async function live() {
    clearTimeout(liveTimer);
    if (!dialog?.open) return;
    const playing = game && game.phase !== "lobby";

    if (game && !document.hidden && (game.friends || playing)) {
        try {
            if (!ticket) {
                const answer = await api.post("/api/bunker/live/join", {});
                ticket = answer.ticket;
                map = answer.map;
                render();
            }

            const signals = outbox.splice(0);
            const answer = await api.post("/api/bunker/live", {
                ticket, position: world ? world.position() : null, voice: voice.on, signals
            });
            liveFails = 0;
            world?.people(answer.players);
            voice.sync(answer.you, answer.players, answer.signals);
            // Стол изменился: кто-то сходил, проголосовал или что-то починил.
            if ((answer.version > game.version || answer.you !== game.you) && Date.now() - fetched > 1400) {
                await refresh();
            }
        } catch (error) {
            liveFails += 1;
            if (error.status === 404 || error.code === "BAD_TICKET") ticket = "";
        }
    }

    liveTimer = setTimeout(live, liveFails > 2 ? 3000 : game?.friends ? LIVE_MS : SOLO_MS);
}

function toggleVoice() {
    if (voice.on) {
        voice.stop();
        render(true);
        return;
    }

    voice.start().then(() => {
        notice("Микрофон включён. Друзья услышат тебя, когда тоже включат голос.", "success");
        render(true);
    }, (error) => notice(error.message, "error"));
}

// ------------------------------------------------------------
// До партии
// ------------------------------------------------------------

const RULES = [
    "Случилась катастрофа. Мест в бункере вдвое меньше, чем людей.",
    "У каждого шесть карт: профессия, биология, здоровье, хобби, багаж и факт, а ещё одно особое условие.",
    "Десять этапов. В каждом открывается комната бункера и угроза, что-то ломается, затем каждый по очереди открывает одну карту и доказывает свою пользу.",
    "По бункеру можно ходить. Чинить может тот, чья профессия или навык подходит, и нужны запчасти.",
    "Наружу выходят в костюме из шкафа шлюза, когда работают генератор и гермодверь. Там припасы и запчасти.",
    "После обсуждения голосование. Изгнанный открывает все карты, но продолжает спорить и голосовать.",
    "При равенстве голосов кандидаты оправдываются и идёт переголосование, затем жребий.",
    "Персонажи взрослые. С ними можно говорить, дарить еду, быть вместе; живой игрок отвечает на предложение сам.",
    "Если у пары мужчины и женщины будет ребёнок, у бункера есть будущее.",
    "Базовый режим: кто в бункере — победил; от 8 игроков нужна пара, способная продолжить род.",
    "История выживания: в финале бункер встречает угрозу и саму катастрофу — нужны хотя бы пять полезных карт.",
    "В финале группа проиграет, если кончились еда или вода, пал дух или работает меньше пяти систем."
];

function setupScreen() {
    const scenario = select([["", "Случайная катастрофа"],
        ...catalog.scenarios.map((item) => [item.key, item.title])], "");
    const mode = select(catalog.modes.map((item) => [item.key, item.title]), "basic");
    const size = select(Array.from({ length: catalog.max - catalog.min + 1 }, (_, i) =>
        [String(catalog.min + i), String(catalog.min + i)]), "8");
    const look = select(catalog.views.map((item) => [item.key, item.title]), "3d");
    const sex = select([["", "Случайно"], ["m", "Мужчина"], ["f", "Женщина"]], "");
    const hero = el("input", "coop-input");
    hero.placeholder = "Имя из аккаунта";
    hero.maxLength = 20;
    const story = line("Впереди катастрофа. В бункере хватит мест только половине из вас.");
    const picture = box("bunker-hero", cover("nuclear", true), el("strong", "", "БУНКЕР"));
    scenario.addEventListener("change", () => {
        const chosen = catalog.scenarios.find((item) => item.key === scenario.value);
        story.textContent = chosen?.story || "Впереди катастрофа. В бункере хватит мест только половине из вас.";
        picture.firstChild.replaceWith(cover(chosen?.key || "nuclear", true));
    });

    const person = () => ({ sex: sex.value, hero: hero.value.trim() });
    const create = (solo) => call(() => api.post("/api/bunker/create", {
        scenario: scenario.value, mode: mode.value, size: Number(size.value), solo, view: look.value, ...person()
    }));

    const code = el("input", "coop-input");
    code.placeholder = "Код стола";
    code.maxLength = 8;

    const rules = el("details", "bunker-rules");
    rules.append(el("summary", "", "Правила"), ...RULES.map(line));

    return [
        picture, story,
        heading("Новая партия"),
        labelled("Сюжет", scenario),
        labelled("Твой пол", sex),
        labelled("Имя персонажа", hero),
        labelled("Режим", mode),
        labelled("Вид бункера", look),
        labelled("Игроков за столом", size),
        box("front-tabs",
            button("🤖 Играть с ботами", () => create(true)),
            button("👥 Стол для друзей", () => create(false))),
        heading("Присоединиться к друзьям"),
        code,
        button("Войти по коду", () => call(() => api.post("/api/bunker/join",
            { code: code.value.trim().toUpperCase(), ...person() }))),
        rules
    ];
}

function inviteLink() {
    return game.link || `${location.origin}${location.pathname}?bunker=${game.code}`;
}

function lobbyScreen() {
    const nodes = [
        heading("Ждём друзей"),
        line(game.scenario ? game.scenario.title : "Катастрофа будет случайной."),
        line(`Режим: ${game.mode_title}.`),
        line(`Вид: ${catalog.views.find((item) => item.key === game.view).title}.`),
        named(el("p", "bunker-code", game.code)),
        button("Скопировать приглашение", async () => {
            try {
                await navigator.clipboard.writeText(inviteLink());
                notice("Приглашение скопировано.", "success");
            } catch {
                notice(inviteLink(), "success");
            }
        }),
        heading(`За столом: ${game.players.length} из ${game.size}`),
        ...game.players.map((player) => named(line(player.name)))
    ];

    if (game.host) {
        const size = select(Array.from({ length: catalog.max - catalog.min + 1 }, (_, i) =>
            [String(catalog.min + i), String(catalog.min + i)]), String(game.size));
        size.addEventListener("change", () => act("size", Number(size.value)));
        nodes.push(labelled("Мест за столом", size),
            line("Свободные места займут боты."),
            button("▶ Начать игру", () => act("start")));
    } else {
        nodes.push(line("Партию начнёт хозяин стола."));
    }

    return nodes;
}

// ------------------------------------------------------------
// Партия
// ------------------------------------------------------------

const relate = (kind, target) => act("social", { kind, target });

function offers() {
    return game.offers.map((offer) => box("city-place",
        named(el("strong", "", `💌 ${game.players[offer.from].name} ${offer.kind === "couple"
            ? "предлагает быть вместе" : "зовёт провести ночь вместе"}.`)),
        box("front-tabs", button("Согласиться", () => relate("accept", offer.from)),
            button("Отказаться", () => relate("decline", offer.from)))));
}

const sign = (player) => (player.sex === "Женщина" ? "♀" : "♂");

/** Знакомства и пары: все персонажи взрослые, без согласия ничего не происходит. */
function relations() {
    const mate = game.partner;
    const rows = game.players.map((player, i) => [player, i])
        .filter(([player, i]) => i !== game.you && player.out === game.players[game.you].out)
        .map(([player, i]) => {
            const together = mate === i;
            const status = together ? "💞 вы вместе"
                : player.partner !== null ? `в паре: ${game.players[player.partner].name}` : `симпатия ${player.affinity}`;

            return box("bunker-person",
                named(el("strong", "", `${sign(player)} ${player.name}${player.pregnant ? " 🤰" : ""} — ${status}`)),
                box("front-tabs",
                    button("Поговорить", () => relate("talk", i)),
                    button("Подарить еду", () => relate("gift", i)),
                    together ? button("Ночь вместе", () => relate("night", i)) : null,
                    together ? button("Расстаться", () => relate("breakup", i)) : null,
                    !together && mate === null && player.partner === null
                        ? button("Быть вместе", () => relate("couple", i)) : null));
        });
    const node = el("details", "bunker-rules bunker-relations");
    node.append(el("summary", "", "💞 Отношения"), ...rows);

    return node;
}

function actions() {
    const me = game.players[game.you];
    const names = (i) => game.players[i].name;
    const nodes = [...offers()];

    if (game.phase === "reveal") {
        if (game.turn === game.you) {
            nodes.push(heading("Твой ход: открой карту"));
            const first = game.round === 1 && !game.mine.find((card) => card.code === "job").open;
            nodes.push(box("front-tabs", ...game.mine
                .filter((card) => !card.open && (!first || card.code === "job"))
                .map((card) => named(button(`${card.label}: ${card.title}`, () => act("reveal", card.code))))),
            game.friends ? line("Расскажи друзьям, чем ты полезен бункеру.") : null);
        } else {
            nodes.push(named(line(`Ходит ${names(game.turn)}…`)));
        }
    } else if (game.phase === "discuss") {
        nodes.push(heading("Обсуждение"),
            line(game.left ? `Будет изгнано: ${game.left}. Спорьте, потом голосуйте.` : "В этом раунде никого не изгоняют."),
            me.ready ? line("Ты готов. Ждём остальных.")
                : button(game.left ? "🗳 К голосованию" : "⏭ Следующий раунд", () => act("ready")));
    } else if (game.phase === "vote" || game.phase === "revote") {
        nodes.push(heading(game.phase === "vote" ? "Голосование: кого изгнать" : "Переголосование между равными"));
        if (!game.targets.length) {
            nodes.push(line("В этом голосовании ты не участвуешь."));
        } else {
            nodes.push(box("front-tabs", ...game.targets.map((i) =>
                named(button(names(i), () => act("vote", i), game.my_vote === i)))),
            line(game.my_vote === null || game.my_vote === undefined
                ? "Выбери, за кого голосуешь." : "Голос принят. Пока не все проголосовали, его можно изменить."));
        }
    }

    if (game.host && game.phase !== "done") {
        nodes.push(button("⏩ Не ждать молчунов", () => act("force")));
    }

    return nodes;
}

function specialCard() {
    const { special } = game;
    const nodes = [el("strong", "", `✨ ${special.title}`), line(special.text)];

    if (special.used) {
        nodes.push(line("Уже сыграно."));
    } else {
        const target = special.targeted ? select(game.players
            .map((player, i) => [String(i), player.name])
            .filter((_, i) => i !== game.you), String(game.you === 0 ? 1 : 0)) : null;
        if (target) nodes.push(target);
        nodes.push(button("Сыграть", () => act("special", target ? Number(target.value) : null)));
    }

    return box("city-place", ...nodes);
}

function playerCard(player, index) {
    const marks = [player.bot ? "🤖" : "🙂", player.out ? "🚪 изгнан" : "",
        player.immune ? "🛡" : "", game.turn === index ? "⏳" : "",
        player.voted && game.phase.endsWith("vote") ? "✔" : ""].filter(Boolean).join(" ");
    const node = box(`bunker-player${player.out ? " is-out" : ""}${index === game.you ? " is-you" : ""}`,
        named(el("strong", "", `${sign(player)} ${player.name}${index === game.you ? " (ты)" : ""} ${marks}`)),
        player.partner !== null ? named(el("span", "is-open", `💞 ${game.players[player.partner].name}`)) : null,
        player.pregnant ? el("span", "is-open", "🤰 Ждёт ребёнка") : null,
        ...player.cards.map((card) => named(el("span", card.title ? "is-open" : "",
            `${card.label}: ${card.title ?? "закрыто"}`))));
    return node;
}

const ICONS = {
    job: "🧰", bio: "⚥", health: "❤️", hobby: "🎣", bag: "🎒", fact: "📌",
    skill: "🛠", trait: "🎭", phobia: "🕷", secret: "🤫"
};

/** Финал: картина катастрофы, этапы, шансы и карты всех. */
function finale() {
    const { result } = game;
    const person = (i) => {
        const player = game.players[i];

        return box("bunker-survivor",
            named(el("strong", "", `${sign(player)} ${player.name}`)),
            box("bunker-tiles", ...player.cards.map((card) => {
                const tile = box("bunker-tile",
                    el("b", "", card.code === "bio" ? sign(player) : ICONS[card.code]),
                    named(el("small", "", card.title)));
                tile.title = `${card.label}: ${card.title}`;
                return tile;
            })));
    };
    const side = (name, chance, people, good) => box(`bunker-side ${good ? "is-in" : "is-out"}`,
        el("span", "", name), el("strong", "bunker-percent", `${chance}%`),
        el("small", "", "вероятность выживания"), ...people.map(person));
    const all = game.players.map((_, i) => i);

    return [
        box("bunker-hero", cover(game.scenario_key, true), el("strong", "", game.scenario.title)),
        box("city-place",
            el("strong", "", result.won ? "🏆 Бункер выжил." : "💀 Бункер не выжил."),
            ...result.lines.map((text) => named(line(text))),
            game.host ? button("🔁 Сыграть ещё", () => act("again")) : null),
        heading("Бункер: находки и угрозы"),
        box("bunker-rounds", ...result.story.map((item, i) => box("bunker-round",
            el("span", "", `Этап ${i + 1}`), named(el("span", "is-find", item.find)),
            named(el("span", "is-threat", item.threat))))),
        box("bunker-sides",
            side("В бункере", result.chances.in, result.inside, true),
            side("Снаружи", result.chances.out, all.filter((i) => !result.inside.includes(i)), false))
    ];
}

function playScreen() {
    const done = game.phase === "done";
    const nodes = done ? finale() : [
        box("bunker-story",
            el("strong", "", game.scenario.title),
            line(game.scenario.story),
            line(`Выживут ${game.seats} из ${game.players.length}. Сидеть ${game.place.months} мес. Площадь ${game.place.area} м². Режим: ${game.mode_title}.`),
            line(`Пригодится: ${game.scenario.needs.join(", ")}.`),
            line(`🏠 В бункере: ${game.bunker.join("; ")}.`),
            line(`⚠ Угрозы: ${game.threats.join("; ") || "нет"}.`))
    ];

    if (!done) nodes.push(box("bunker-actions", ...actions()), relations());

    nodes.push(
        box("bunker-mine",
            heading("Мои карты"),
            ...game.mine.map((card) => named(line(`${card.open ? "👁" : "🔒"} ${card.label}: ${card.title}`)))),
        specialCard(),
        heading("За столом"),
        box("bunker-players", ...game.players.map(playerCard)));

    const log = el("details", "bunker-rules bunker-log");
    log.append(el("summary", "", "Ход партии"), ...[...game.log].reverse().map((text) => named(line(text))));
    nodes.push(log);

    return nodes;
}

// ------------------------------------------------------------
// Бункер вокруг игрока
// ------------------------------------------------------------

/** Что от игрока ждут прямо сейчас. */
function call2action() {
    if (game.phase === "done") return "🏁 Итоги партии";
    if (game.offers.length) return "💌 Тебе предложение";
    if (game.phase === "reveal" && game.turn === game.you) return "🎴 Твой ход: открой карту";
    if (game.phase === "discuss" && !game.players[game.you].ready) return "🗳 Обсуждение: готов дальше?";
    if (game.targets.length && (game.my_vote === null || game.my_vote === undefined)) return "🗳 Голосуй: кого изгнать";
    return "";
}

function chip(text, warn = false) {
    return named(el("span", warn ? "bunker-chip is-bad" : "bunker-chip", text));
}

function renderHud() {
    const { supplies, systems, morale, bag, zone } = game.world;
    const broken = Object.values(systems).filter((item) => item.state < 100);
    const carried = Object.values(bag).reduce((sum, value) => sum + value, 0);
    const me = game.players[game.you];
    const wanted = call2action();
    const top = box("bunker-chips",
        chip(`Этап ${game.round}/${game.rounds}`), chip(`🥫 ${supplies.food}`, !supplies.food),
        chip(`💧 ${supplies.water}`, !supplies.water), chip(`🔩 ${supplies.parts}`, !supplies.parts),
        chip(`💊 ${supplies.meds}`), chip(`🙂 ${morale}`, morale < 25),
        carried ? chip(`🎒 ${carried}`) : null,
        zone === "out" ? chip(me.out ? "Изгнан: ты снаружи" : "Ты на поверхности", me.out) : null);
    const faults = broken.length
        ? box("bunker-chips", ...broken.map((item) => chip(`⚠ ${item.icon} ${item.title} ${item.state}%`, true)))
        : null;
    const ask = wanted ? button(wanted, () => {
        panel = true;
        render(true);
    }) : null;
    ask?.classList.add("bunker-ask");
    const mouse = window.matchMedia("(pointer: fine)").matches;
    const hint = mouse ? chip(game.view === "3d" ? "Щелчок — обзор мышью. F — стол, Esc — меню."
        : "F — стол, Esc — меню.") : null;
    hud.replaceChildren(...[top, faults, ask, hint].filter(Boolean));
}

function renderTools(playing) {
    const nodes = [];

    if (playing) {
        nodes.push(button(panel ? "🏠 Бункер" : "🎴 Стол", () => {
            panel = !panel;
            chatOpen = false;
            if (panel) world?.release();
            render(true);
        }, panel));
    }

    if (game?.friends) {
        nodes.push(button(unread ? `💬 ${unread}` : "💬 Чат", () => {
            chatOpen = !chatOpen;
            unread = 0;
            render(true);
        }, chatOpen), button(voice.on ? "🎤 Вкл" : "🎤 Голос", toggleVoice, voice.on));
    }

    if (playing) {
        nodes.push(button(retro ? "👾 Пиксели" : "✨ Чётко", () => {
            retro = !retro;
            saveStyle();
            render(true);
        }));
    }

    if (window.matchMedia("(pointer: coarse)").matches) {
        const turn = button("🔄", rotate);
        turn.setAttribute("aria-label", "Повернуть экран");
        nodes.push(turn);
    }

    if (document.fullscreenEnabled) nodes.push(button("⛶", toggleFullscreen));

    if (!playing) nodes.push(button("Закрыть", () => dialog.close()));

    tools.replaceChildren(...nodes, button("☰ Меню", () => (menu ? closeMenu() : openMenu("main"))));
}

function dropWorld() {
    world?.destroy();
    world = null;
    worldKey = "";
}

/** Мир создаётся один раз на партию и дальше только обновляется. */
function syncWorld(playing) {
    if (!playing || !map) {
        dropWorld();
        return;
    }

    const key = `${game.code}:${game.view}`;

    if (key !== worldKey) {
        dropWorld();
        worldKey = key;
        world = createWorld(stage, {
            map, view: game.view, retro: () => retro,
            paused: () => menu !== null || panel,
            rotated: () => dialog.classList.contains("is-rotated"),
            sensitivity: () => sensitivity,
            sound: (name, gain) => sound.play(name, gain),
            onMenu: () => {
                if (dialog.open && !menu && !panel) openMenu("main");
            },
            onUse: use
        });
        if (game.view === "3d" && world.flat !== "3d") {
            notice("Это устройство не поддерживает 3D — показываю вид сверху.", "error");
        }
    }

    world.update(game);
}

// Как звучит каждое действие с предметом.
const USE_SOUNDS = {
    locker: "locker", airlock: "airlock", hatch: "airlock", loot: "loot", garden: "garden", tap: "water",
    medicine: "pills", cook: "cook", eat: "eat", sleep: "sleep", look: "click", play: "chess",
    train: "train", read: "page", camera: "camera", tools: "repair", guard: "click"
};

async function use(id, x, y) {
    const thing = map.things.find((item) => item.id === id);
    const data = await act("use", { id, x, y });
    if (!data?.game) return;

    if (thing.kind === "system") {
        sound.play(data.game.world.systems[id].state >= 100 ? "fixed" : "click");
    } else {
        sound.play(USE_SOUNDS[thing.kind] || "click");
    }

    // Камеры показывают, что творится наверху.
    if (thing.kind === "camera" && data.game.message) {
        seen = data.game.message;
        openMenu("camera");
    }
}

// ------------------------------------------------------------
// Меню игры
// ------------------------------------------------------------

function openMenu(name) {
    menu = name;
    noticeBox.hidden = true;
    world?.release();
    drawMenu();
}

function closeMenu() {
    menu = null;
    drawMenu();
}

function slider(value, low, high, step, onChange) {
    const node = el("input", "bunker-slider");
    Object.assign(node, { type: "range", min: low, max: high, step });
    node.value = value;
    node.addEventListener("input", () => onChange(Number(node.value)));
    return node;
}

function toggleFullscreen() {
    (document.fullscreenElement ? document.exitFullscreen() : dialog.requestFullscreen()).catch(() => {});
}

/** Повернуть игру: вертикально ↔ горизонтально. */
async function rotate() {
    if (dialog.classList.contains("is-rotated")) {
        dialog.classList.remove("is-rotated");
        return;
    }

    try {
        const next = screen.orientation.type.startsWith("portrait") ? "landscape" : "portrait";
        if (!document.fullscreenElement) await dialog.requestFullscreen();
        await screen.orientation.lock(next);
    } catch {
        // iPhone и некоторые приложения не дают повернуть экран — поворачиваем саму игру.
        dialog.classList.add("is-rotated");
    }
}

function menuScreen() {
    const back = button("◀ Назад", () => openMenu("main"));

    if (menu === "camera") {
        return [heading("📺 Камеры наружу"), box("bunker-hero bunker-screen", cover(game.scenario_key, true)),
            named(line(seen)), button("Закрыть камеры", closeMenu)];
    }

    if (menu === "settings") {
        return [
            heading("Настройки"),
            labelled("Громкость звуков", slider(sound.volume, 0, 1, 0.05, (value) => {
                sound.volume = value;
                sound.play("click");
            })),
            labelled("Чувствительность мыши и пальца", slider(sensitivity, 0.3, 2.5, 0.1, (value) => {
                sensitivity = value;
                try {
                    localStorage.setItem("path_bunker_mouse", String(value));
                } catch { /* Настройка не сохранится — не страшно. */ }
            })),
            button(retro ? "Графика: пиксели" : "Графика: чёткая", () => {
                retro = !retro;
                saveStyle();
                drawMenu();
                render(true);
            }),
            document.fullscreenEnabled ? button("Весь экран", toggleFullscreen) : null,
            button("🔄 Повернуть игру", rotate),
            back
        ];
    }

    if (menu === "help") {
        return [
            heading("Управление"),
            line("Компьютер: W, A, S, D — идти, Shift — бежать, пробел — прыжок."),
            line("Щёлкни по миру и поворачивайся простым движением мыши. Левая кнопка или E — действие."),
            line("F — стол с картами, Esc — это меню."),
            line("Телефон: джойстик — идти, 🏃 — бег, ⤒ — прыжок. Осматривайся пальцем по экрану."),
            back
        ];
    }

    const table = game && game.phase !== "lobby";

    return [
        heading("☢ Бункер"),
        button("▶ Продолжить", closeMenu),
        table ? button("🎴 Стол с картами", () => {
            panel = true;
            closeMenu();
            render(true);
        }) : null,
        button("⚙ Настройки", () => openMenu("settings")),
        button("🎮 Управление", () => openMenu("help")),
        button("🚪 Выйти из игры", () => dialog.close()),
        game ? line("Партия сохранится: вернуться можно с главного экрана.") : null
    ];
}

function drawMenu() {
    menuBox.hidden = menu === null;
    if (menu !== null) menuBox.firstChild.replaceChildren(...menuScreen().filter(Boolean));
}

/** Клавиши окна: Esc — меню, F — стол. */
function hotkeys(event) {
    if (!dialog.open) return;
    sound.wake();

    if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        if (event.repeat) return;
        if (menu === null) openMenu("main");
        else if (menu === "settings" || menu === "help") openMenu("main");
        else closeMenu();
        return;
    }

    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName);

    if (event.code === "KeyF" && !typing && !menu && game && game.phase !== "lobby") {
        event.preventDefault();
        panel = !panel;
        chatOpen = false;
        if (panel) world?.release();
        render(true);
    }
}

// ------------------------------------------------------------
// Окно
// ------------------------------------------------------------

function render(force = false) {
    if (!dialog) return;
    const key = JSON.stringify(game ? [game.code, game.version, Boolean(map)] : ["setup"]);
    const playing = Boolean(game) && game.phase !== "lobby";
    title.textContent = game?.round ? `☢ Бункер · этап ${game.round} из ${game.rounds}` : "☢ Бункер";

    // Не перерисовываем без изменений, чтобы не сбивать выбранное в списках.
    if (key === shown && game && !force) return;
    shown = key;

    if (game?.phase === "done" && !force) panel = true;
    const messageCount = game?.chat.length || 0;
    if (!chatOpen && messageCount > heard) unread += messageCount - heard;
    heard = messageCount;

    syncWorld(playing);
    dialog.classList.toggle("is-playing", playing);
    stage.hidden = !playing;
    hud.hidden = !playing || panel;
    board.hidden = playing && !panel;
    talk.hidden = !game?.friends || !chatOpen;
    dialog.classList.toggle("has-chat", !talk.hidden);
    renderTools(playing);
    if (playing) renderHud();

    const open = [...board.querySelectorAll("details")].map((node) => node.open);
    const scroll = board.scrollTop;
    const nodes = !game ? setupScreen() : playing ? playScreen() : lobbyScreen();

    if (game) {
        nodes.push(button("Выйти из-за стола", () => {
            if (confirm("Выйти из партии? Твоё место займёт бот.")) {
                call(async () => {
                    const answer = await api.post("/api/bunker/leave", {});
                    voice.stop();
                    ticket = "";
                    panel = false;
                    chatOpen = false;
                    return answer;
                });
            }
        }));
    }

    board.replaceChildren(...nodes);
    board.querySelectorAll("details").forEach((node, i) => {
        node.open = Boolean(open[i]);
    });
    board.scrollTop = scroll;

    const stick = messages.scrollHeight - messages.scrollTop - messages.clientHeight < 40;
    messages.replaceChildren(...(game?.chat || []).map((message) =>
        named(el("p", "coop-message", `${message.name}: ${message.text}`))));
    if (stick) messages.scrollTop = messages.scrollHeight;
}

async function say() {
    const text = entry.value.trim();
    if (!text || busy) return;
    await act("say", text);
    if (game?.chat.some((message) => message.text === text.replace(/\s+/g, " "))) entry.value = "";
    messages.scrollTop = messages.scrollHeight;
}

function build() {
    dialog = el("dialog", "front-dialog bunker-dialog");
    dialog.setAttribute("aria-label", "Игра Бункер");
    title = el("strong", "", "☢ Бункер");
    tools = el("div", "bunker-tools");
    board = el("div", "bunker-board");
    stage = el("div", "bunker-stage");
    hud = el("div", "bunker-hud");
    messages = el("div", "bunker-messages");
    sound = createSound();
    menuBox = box("bunker-menu", el("div", "bunker-menu-card"));
    menuBox.hidden = true;
    noticeBox = el("button", "bunker-notice");
    noticeBox.type = "button";
    noticeBox.hidden = true;
    noticeBox.addEventListener("click", () => { noticeBox.hidden = true; });
    entry = el("input", "coop-input");
    entry.placeholder = "Сообщение друзьям";
    entry.maxLength = 300;
    entry.addEventListener("keydown", (event) => {
        if (event.key === "Enter") say();
    });
    talk = box("bunker-talk", messages, box("bunker-say", entry, button("Сказать", say)));
    voice = createVoice({ send: (to, data) => outbox.push({ to, data }) });
    dialog.append(box("front-head", title, tools), box("bunker-body", stage, hud, board, talk, menuBox, noticeBox));
    window.addEventListener("keydown", hotkeys, true);
    // Звук разрешается только после нажатия.
    dialog.addEventListener("pointerdown", (event) => {
        sound.wake();
        if (event.target.closest("button")) sound.play("click");
    }, true);
    // Окно игры не закрывается по Esc: вместо этого открывается меню.
    dialog.addEventListener("cancel", (event) => {
        event.preventDefault();
        if (menu === null) openMenu("main");
    });
    document.addEventListener("fullscreenchange", () => {
        if (!document.fullscreenElement) dialog.classList.remove("is-rotated");
    });
    document.body.append(dialog);
    dialog.addEventListener("close", () => {
        clearInterval(timer);
        clearTimeout(liveTimer);
        timer = null;
        voice.stop();
        dropWorld();
        sound.stop();
        clearInterval(ambience);
        menu = null;
        menuBox.hidden = true;
        dialog.classList.remove("is-rotated");
        screen.orientation?.unlock?.();
        ticket = "";
        outbox = [];
        if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    });
}

export async function openBunker(code = "") {
    if (!dialog) build();
    if (!dialog.open) dialog.showModal();
    shown = "";
    game = null;
    panel = false;
    chatOpen = false;
    unread = 0;
    heard = 0;
    closeMenu();
    noticeBox.hidden = true;
    sound.wake();
    sound.start();
    clearInterval(ambience);
    ambience = setInterval(() => sound.ambient(game && game.phase !== "lobby" ? world?.ambience() : null), 400);
    board.hidden = false;
    stage.hidden = true;
    hud.hidden = true;
    talk.hidden = true;
    board.replaceChildren(line("Накрываю стол…"));
    renderTools(false);
    clearInterval(timer);
    timer = setInterval(poll, POLL_MS);

    await call(() => (code ? api.post("/api/bunker/join", { code }) : api.get("/api/bunker")));

    // Приглашение не подошло — покажем свой стол или создание нового.
    if (code && !game) await call(() => api.get("/api/bunker"));
    if (!catalog) board.replaceChildren(line("Бункер сейчас недоступен. Закрой окно и открой снова."));
    live();
}

export function initializeBunker() {
    for (const node of document.querySelectorAll("[data-bunker]")) {
        node.addEventListener("click", () => openBunker());
    }

    const invite = new URLSearchParams(location.search).get("bunker");
    if (invite && /^[A-Za-z0-9]{8}$/.test(invite)) openBunker(invite.toUpperCase());
}
