"use strict";

/**
 * Государство или фракция в обычной игре. Работает само по себе:
 * не зависит от ответов ИИ, вариантов действий и других игроков.
 */

import { api } from "./api.js";
import { CONFIG } from "./config.js";
import { getChatState } from "./chat.js";
import { showToast } from "./app.js";
import { byId, el } from "./ui.js";
import { openFront } from "./front.js";
import { CITY_GENRES, openCity } from "./citymap.js";

const RESOLUTIONS = {
    condemn: "Осуждение",
    sanctions: "Коллективные санкции",
    ceasefire: "Всеобщее перемирие"
};
const TREATIES = {
    alliance: "Военный союз",
    nonaggression: "Пакт о ненападении",
    trade: "Торговый договор"
};

let dialog = null;
let storyId = null;
let data = null;
let query = "";
let choosing = false;
let busy = false;
const opened = new Map();

function button(text, handler) {
    const node = el("button", "button button-secondary", text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
}

function line(text) {
    return el("p", "sheet-line", text);
}

function row(...nodes) {
    const node = el("div", "sheet-actions");
    node.append(...nodes);
    return node;
}

function input(placeholder, limit, type = "text") {
    const node = el("input", "coop-input");
    node.type = type;
    node.placeholder = placeholder;
    if (limit) node.maxLength = limit;
    return node;
}

function area(placeholder, limit) {
    const node = el("textarea", "coop-input");
    node.rows = 2;
    node.placeholder = placeholder;
    node.maxLength = limit;
    return node;
}

function select(options, value) {
    const node = el("select", "coop-input");

    for (const [key, text] of options) {
        const option = el("option", "", text);
        option.value = key;
        node.append(option);
    }

    if (value !== undefined && options.some(([key]) => String(key) === String(value))) {
        node.value = value;
    }

    return node;
}

// Выбор задаётся явно: при переносе <option> браузер его сбивает.
function refill(node, options, value) {
    node.replaceChildren(...[...select(options).options]);
    const keep = options.some(([key]) => String(key) === String(value));
    node.value = keep ? value : options[0]?.[0] ?? "";
}

function field(label, node) {
    const wrap = el("label", "war-field");
    wrap.append(el("span", "", label), node);
    return wrap;
}

function block(key, title, ...nodes) {
    const node = el("details", "war-block");
    node.dataset.key = key;
    node.open = opened.get(key) || false;
    node.addEventListener("toggle", () => opened.set(key, node.open));
    const guide = data.guide?.[key] || [];
    node.append(el("summary", "", title));
    const real = data.reality?.[key] || [];

    // Сначала — что здесь можно сделать, что это даёт и сколько стоит.
    if (guide.length) {
        const hint = el("div", "war-guide");
        hint.append(...guide.map(line));
        node.append(hint);
    }

    if (real.length) {
        const history = el("div", "war-guide war-reality");
        history.append(el("strong", "", "📜 Как было на самом деле."), ...real.map(line));
        node.append(history);
    }

    node.append(...nodes);
    return node;
}

function path(tail = "") {
    return `/api/realm/${encodeURIComponent(storyId)}${tail}`;
}

async function send(tail, body, done) {
    if (busy) return;
    busy = true;
    dialog.classList.add("is-busy");

    try {
        data = await api.post(path(tail), body, { timeout: CONFIG.network.generationTimeout });
        choosing = false;
        render();
        if (done) showToast(done, "success");
    } catch (error) {
        showToast(error.message, "error");
    } finally {
        busy = false;
        dialog.classList.remove("is-busy");
    }
}

function act(action, target = "", kind = "") {
    return send("/act", { action, target, kind }, "Принято");
}

// ------------------------------------------------------------
// Выбор эпохи и стороны
// ------------------------------------------------------------

function setupForm() {
    const { options } = data;
    const titles = options.settings.map((item) => [item.code, item.title]);
    const settingSearch = input("🔎 Поиск набора: пираты, космос, история…", 30);
    const setting = select(titles, data.configured ? data.setting : options.setting);
    // Пока держава не выбрана, подсказываем страну по герою истории.
    const hero = options.hero || "";
    const year = input("Год, например 1941", 4, "number");
    year.min = "1";
    year.max = "2100";
    year.value = String(data.configured && data.year ? data.year : options.year);

    const quick = row(...[1812, 1914, 1941, 1962, 1991, options.year, 2026]
        .filter((value, index, list) => list.indexOf(value) === index)
        .map((value) => button(String(value), () => {
            year.value = String(value);
            refresh();
        })));

    const countrySearch = input("🔎 Поиск страны или стороны", 30);
    const country = select([]);
    const era = select([]);
    const name = input("Название своей страны или фракции", 40);
    const info = line("");

    const yearField = field("Год (любой: от древности до 2100)", year);
    const eraField = field("Эпоха и порядок власти", era);
    let lastSetting = null;

    const countries = () => {
        if (setting.value !== "world") {
            return options.settings.find((item) => item.code === setting.value).sides;
        }

        const value = Number(year.value);
        const list = [];

        for (const item of options.countries) {
            const period = item.periods.find(([from, to]) => from <= value && value <= to);
            if (period) list.push([item.code, `${item.flag} ${period[2]}`]);
        }

        list.push(["custom", "🏳️ Своя страна"]);
        return list;
    };

    function refresh() {
        const chosen = options.settings.find((item) => item.code === setting.value);
        const world = setting.value === "world";
        yearField.hidden = !world;
        quick.hidden = !world;
        eraField.hidden = world;

        if (!world && lastSetting !== setting.value) {
            refill(era, chosen.eras.map((text, index) => [index, text]),
                data.configured && data.setting === setting.value ? data.era : 0);
        }

        lastSetting = setting.value;

        const word = countrySearch.value.trim().toLowerCase();
        const before = country.value || (data.configured ? data.country : hero);
        const found = countries().filter(([, text]) => text.toLowerCase().includes(word));
        refill(country, found, before);
        name.hidden = country.value !== "custom";
        info.textContent = found.length ? "" : "Ничего не найдено — измени поиск.";
    }

    settingSearch.addEventListener("input", () => {
        const word = settingSearch.value.trim().toLowerCase();
        const found = titles.filter(([, text]) => text.toLowerCase().includes(word));
        if (!found.length) return;
        const before = setting.value;
        refill(setting, found, before);
        refresh();
    });

    for (const node of [setting, year, country]) node.addEventListener("change", refresh);
    year.addEventListener("input", refresh);
    countrySearch.addEventListener("input", refresh);
    refresh();

    const nodes = [
        el("h3", "", "Выбери эпоху и сторону"),
        line("Здесь ты управляешь государством или фракцией. Всё работает независимо от ответов ИИ, а ИИ учитывает это в сюжете."),
        settingSearch, field("Набор", setting), yearField, quick, eraField,
        countrySearch, field("Страна или сторона", country), name, info,
        button(data.configured ? "Начать заново с этими настройками" : "Принять власть", () => {
            if (!country.value) return;
            if (data.configured && !window.confirm("Текущие законы, членство и деньги сбросятся. Продолжить?")) return;
            opened.clear();
            send("/setup", {
                setting: setting.value,
                year: Math.trunc(Number(year.value)) || 0,
                era: Number(era.value) || 0,
                country: country.value,
                name: name.value
            }, "Власть принята");
        })
    ];

    if (data.configured) {
        nodes.push(button("Назад", () => {
            choosing = false;
            render();
        }));
    }

    return nodes;
}

// ------------------------------------------------------------
// Разделы
// ------------------------------------------------------------

function sideName(code) {
    return data.sides.find(([key]) => key === code)?.[1] || code;
}

function powerBlock() {
    const power = data.government;
    const nodes = [line(`Эпоха: ${power.era}`), line(`Порядок власти: ${power.form}`)];

    if (power.parliament) {
        nodes.push(line(`Глава: ${power.head}`), line(`Законодатель: ${power.parliament}`),
            line(`Основной закон: ${power.law}`),
            line(`Органы: ${power.organs.join(", ")}`));
    }

    if (power.chapters) {
        nodes.push(block("chapters", "Главы Конституции РФ",
            ...power.chapters.map((text, index) => line(`${index + 1}. ${text}`))));
    }

    if (power.source && /^https?:\/\//.test(power.source)) {
        const link = el("a", "sheet-line", "Официальный сайт с законами");
        link.href = power.source;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        nodes.push(link);
    }

    return block("power", "🏛 Власть и основной закон", ...nodes);
}

// Статья документа: прочитать и предложить свою редакцию.
function article(ref, item, number, votes) {
    const node = el("div", "sheet-item");
    node.append(line(`${number ? `${number} ` : ""}${item.text}${item.changed ? " (изменено)" : ""}`));

    if (!votes.length) return node;

    const text = area("Новая редакция статьи", 800);
    text.value = item.text;
    const send_ = (value, via) => send("/amend", { ref, text: value, via }, "Итог голосования — в журнале");
    node.append(block(`edit:${ref}`, "✏️ Переписать", text,
        row(...votes.map(([title, via]) => button(title, () => send_(text.value, via)))),
        ...(item.changed
            ? [row(...votes.map(([title, via]) => button(`Вернуть прежнюю: ${title}`, () => send_("", via))))]
            : [])));

    return node;
}

function constitutionBlock() {
    const votes = [
        [`Парламент (${data.vote_costs.parliament})`, "parliament"],
        [`Народ (${data.vote_costs.people})`, "people"]
    ];
    const nodes = [line("Игровой текст по духу эпохи, а не копия настоящего закона. " +
        "Парламенту нужно больше 60% голосов, народу — больше 50%.")];

    if (/^https?:\/\//.test(data.official_url)) {
        const link = el("a", "sheet-line", "Перейти к настоящей конституции страны");
        link.href = data.official_url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.addEventListener("click", (event) => {
            if (!window.confirm(`Открыть официальный сайт?\n${data.official_url}`)) event.preventDefault();
        });
        nodes.push(link);
    }

    for (const part of data.constitution) {
        nodes.push(block(`part:${part.title}`, part.title,
            ...part.articles.map((item) => article(`c:${item.id}`, item, item.id, votes))));
    }

    const added = area("Текст новой статьи", 800);
    nodes.push(block("article:new", "➕ Добавить статью", added,
        row(...votes.map(([title, via]) =>
            button(title, () => send("/amend", { ref: "c:new", text: added.value, via },
                "Итог голосования — в журнале"))))));

    const reader = el("a", "sheet-line", "📖 Библиотека: конституции всех стран и эпох");
    reader.href = "./library";
    nodes.push(reader);

    return block("constitution", "📖 Конституция и поправки", ...nodes);
}

function advisorCard(item) {
    const team = data.advisors;
    const node = el("div", `sheet-item war-advisor${item.level ? " is-hired" : ""}`);
    const title = `${item.level ? "✅ " : ""}${item.role}${item.office ? ` (${item.office})` : ""}`;
    node.append(el("strong", "", title),
        line(item.level ? `Уровень ${item.level} из ${item.max}. Даёт: ${item.now}.` : "Не нанят."));

    if (item.next) {
        node.append(line(`${item.level ? "На следующем уровне" : "Будет давать"}: ${item.next}.`));
    }

    node.append(line(`Совет: ${item.text}`));
    const actions = row();

    if (item.cost) {
        const hire = button(`${item.level ? "Повысить" : "Нанять"} (${item.cost})`,
            () => act(item.level ? "advisor_upgrade" : "advisor_hire", "", item.code));
        const reason = !item.level && !team.free ? "Нет свободных мест."
            : data.funds < item.cost ? `Не хватает ${item.cost - data.funds}.` : "";
        hire.disabled = Boolean(reason);
        actions.append(hire);
        if (reason) actions.append(el("span", "war-reason", reason));
    }

    if (item.level) {
        actions.append(button("Уволить", () => {
            if (window.confirm(`Уволить: ${item.role}? Деньги не вернутся.`)) {
                act("advisor_fire", "", item.code);
            }
        }));
    }

    node.append(actions);
    return node;
}

function advisorsBlock() {
    const team = data.advisors;
    return block("advisors", `🧭 Советники (${team.used} из ${team.slots})`,
        ...team.items.map(advisorCard));
}

function orgCard(org) {
    const nodes = [
        line(org.about),
        line(`${org.group}. Уровень ${org.level}. Польза: ${org.bonus}.` +
            (org.pact ? " Оборонный союз." : "")),
        line(`Участники из этой игры: ${org.members.join(", ") || "никого"}`)
    ];
    const actions = row();

    if (org.joined) {
        if (org.cost) actions.append(button(`📈 Усилить (${org.cost})`, () => act("org_upgrade", "", org.code)));
        actions.append(button("Выйти", () => {
            if (window.confirm(`Выйти: ${org.name}? Авторитет −${org.leave}.`)) act("org_leave", "", org.code);
        }));
        if (org.own) actions.append(button("Распустить", () => {
            if (window.confirm(`Распустить ${org.name}?`)) act("org_dissolve", "", org.code);
        }));
    } else {
        actions.append(button("Вступить", () => act("org_join", "", org.code)));
    }

    const votes = org.joined ? [[`Голосовать (${data.charter_cost})`, "members"]] : [];
    const charter = block(`charter:${org.code}`, "📄 Устав",
        ...org.charter.map((item) => article(`o:${org.code}:${item.id}`, item, `${item.id}.`, votes)));

    return block(`org:${org.code}`, `${org.joined ? "✅ " : ""}${org.name}`, ...nodes, charter, actions);
}

function searchList(key, placeholder, items, text, render) {
    const search = input(placeholder, 40);
    const list = el("div", "war-state");
    search.value = key === "orgs" ? query : "";

    const fill = () => {
        const word = search.value.trim().toLowerCase();
        const found = items.filter((item) => text(item).toLowerCase().includes(word));
        list.replaceChildren(...(found.length ? found.map(render) : [line("Ничего не найдено.")]));
    };

    search.addEventListener("input", () => {
        if (key === "orgs") query = search.value;
        fill();
    });
    fill();

    return [search, list];
}

function orgsBlock() {
    const name = input("Название организации", 40);
    const bonus = select(Object.entries(data.bonuses));
    const about = area("Цель и устав в двух фразах", 200);
    const pact = input("", 0, "checkbox");
    pact.className = "";
    const check = el("label", "war-check");
    check.append(pact, el("span", "", "Оборонный союз"));
    const items = [...data.orgs].sort((a, b) => Number(b.joined) - Number(a.joined));

    return block("orgs", `🌐 ${data.labels.orgs} (${data.orgs.length})`,
        ...searchList("orgs", "🔎 Поиск организации", items,
            (org) => `${org.name} ${org.group} ${org.about}`, orgCard),
        block("found", "➕ Основать свою", field("Название", name), field("Направление", bonus),
            field("Устав", about), check,
            button(`Основать (${data.create_cost})`, () => send("/org", {
                name: name.value, bonus: bonus.value, about: about.value, pact: pact.checked
            }, "Организация основана"))));
}

function lawsBlock() {
    const card = (law) => {
        const node = el("div", "sheet-item");
        node.append(line(`${law.signed ? "✅ " : ""}${law.name}`),
            button(law.signed ? "Выйти" : "Присоединиться", () => {
                if (law.signed && !window.confirm(`Выйти: ${law.name}? Авторитет −8.`)) return;
                act(law.signed ? "law_leave" : "law_join", "", law.code);
            }));
        node.append(article(`l:${law.code}`, { text: law.text, changed: law.changed }, "",
            law.signed ? [[`Голосовать (${data.charter_cost})`, "members"]] : []));
        return node;
    };

    return block("laws", `📜 ${data.labels.laws} (${data.laws.length})`,
        ...searchList("laws", "🔎 Поиск закона", data.laws,
            (law) => `${law.name} ${law.about}`, card));
}

function billsBlock() {
    const type = select(Object.entries(data.bill_types));
    const title = input("Название, например: О всеобщем образовании", 80);
    const text = area("Что меняет этот акт", 600);
    const list = data.bills.map((bill) => {
        const node = el("div", "sheet-item");
        node.append(line(`${data.bill_types[bill.type]} «${bill.title}» (ход ${bill.period}). ${bill.text}`),
            button("Отменить", () => {
                if (window.confirm(`Отменить «${bill.title}»?`)) {
                    send("/repeal", { title: bill.title }, "Отменено");
                }
            }));
        return node;
    });

    return block("bills", `✍️ Свои законы и указы (${data.bills.length})`,
        line("Закону нужно больше 50% голосов, поправке — больше 60% и 25 из казны. Указ действует сразу, но стабильность −3."),
        field("Вид", type), field("Название", title), field("Содержание", text),
        button("Внести", () => send("/bill", {
            type: type.value, title: title.value, text: text.value
        }, "Смотри итог в журнале")),
        ...list);
}

function reformsBlock() {
    const rows = data.reforms.map((item) => {
        const running = data.reform?.area === item.code;
        const actions = row(el("span", "", `${item.name}: уровень ${item.level} из 3` +
            (running ? ", идёт" : "")));

        if (item.level < 3 && !data.reform) {
            actions.append(button(`Указом (${item.cost})`, () => act("reform_decree", "", item.code)));
            if (!data.referendum) {
                actions.append(button(`Голосованием (${item.cost})`, () => act("reform_vote", "", item.code)));
            }
        }

        return actions;
    });
    const question = area("Свой вопрос на голосование", 150);
    const vote = data.referendum
        ? [line("🗳 Голосование назначено, итог на следующем ходу.")]
        : [button("Вотум доверия власти", () => act("ref_confidence")),
            question,
            button(`Назначить свой вопрос (${data.question_cost})`,
                () => act("ref_custom", "", question.value))];

    return [
        block("reforms", "🏗 Реформы", ...rows),
        block("referendum", `🗳 ${data.labels.referendum}`, ...vote)
    ];
}

function diplomacyBlock() {
    const side = select(data.sides);
    const treaty = select(Object.entries(TREATIES));
    const project = select(Object.entries(RESOLUTIONS));
    const nodes = data.treaties.map(([kind, title, partner]) => row(
        el("span", "", `✅ ${title}: ${sideName(partner)}`),
        button("Расторгнуть", () => act("cancel", partner, kind))));

    for (const enemy of data.wars || []) {
        nodes.push(row(el("span", "", `⚔️ Война: ${enemy.name}`),
            button("Предложить мир", () => act("peace", enemy.code))));
    }

    for (const code of data.sanctions) {
        nodes.push(row(el("span", "", `🚫 Санкции: ${sideName(code)}`),
            button("Снять", () => act("unsanction", code))));
    }

    if (data.resolution) {
        nodes.push(line(`🏛 ${data.council}: ${RESOLUTIONS[data.resolution.kind]} — ` +
            `${data.resolution.target === data.country ? "против тебя" : sideName(data.resolution.target)}`),
        row(button("За", () => act("vote", "", "yes")),
            button("Против", () => act("vote", "", "no")),
            button("Воздержаться", () => act("vote", "", "abstain"))));
    }

    for (const code of data.grounds) {
        nodes.push(button(`⚖️ Подать иск: ${sideName(code)}`, () => act("sue", code)));
    }

    return block("diplomacy", "🤝 Дипломатия и суд", field("Сторона", side), field("Договор", treaty),
        button("Предложить договор", () => act("propose", side.value, treaty.value)),
        button("Ввести санкции", () => act("sanction", side.value)),
        field(`Проект: ${data.council}`, project),
        button("Вынести на голосование", () => act("resolution", side.value, project.value)),
        ...nodes);
}

function armyBlock() {
    const counts = {};
    const units = Object.entries(data.units).map(([code, unit]) => {
        counts[code] = input("0", 2, "number");
        counts[code].min = "0";
        counts[code].max = "10";
        counts[code].value = String(data.orders.build?.[code] || 0);
        return field(`${unit.name}: есть ${unit.have}; цена ${unit.cost}, ходов ${unit.turns}, сила ${unit.power}`,
            counts[code]);
    });
    const region = select([["", "Не наступать"], ...data.regions.filter((item) => !item.mine)
        .map((item) => [item.code, `${item.name} (${item.owner || "ничья"})`])],
    data.orders.attack?.region || "");
    const force = select([["1", "Четверть сил"], ["2", "Половина сил"], ["3", "Все силы"]],
        data.orders.attack?.force || 2);
    const map = el("div", "war-map");

    for (const item of data.regions) {
        const cell = el("div", `war-region${item.mine ? " is-mine" : ""}${item.owner ? " is-taken" : ""}`);
        cell.append(el("strong", "", item.name), el("span", "", item.owner || "ничья"));
        map.append(cell);
    }

    return block("army", "⚔️ Силы, производство и карта", map, ...units,
        field(data.attack, region), field("Какими силами", force),
        ...data.queue.map(([name, count, ready]) => line(`🏭 ${name} ×${count} — к ходу ${ready}`)),
        button("Сохранить приказы", () => {
            const build = {};

            for (const [code, node] of Object.entries(counts)) {
                const value = Math.max(0, Math.min(10, Math.trunc(Number(node.value) || 0)));
                if (value) build[code] = value;
            }

            send("/orders", { build, attack: region.value, force: Number(force.value) },
                "Приказы исполнятся на следующем ходу");
        }));
}

function card(title, lines, actionNode, state = "") {
    const node = el("div", `sheet-item war-card${state ? ` is-${state}` : ""}`);
    node.append(el("strong", "", title), ...lines.map(line));

    if (actionNode) node.append(actionNode);

    return node;
}

// Кнопка с причиной, если нажать пока нельзя.
function choice(text, handler, reason = "") {
    const node = button(text, handler);
    node.disabled = Boolean(reason);
    return reason ? row(node, el("span", "war-reason", reason)) : row(node);
}

function resources() {
    const g = data.grand;
    const node = el("div", "war-resources");
    node.append(...[
        ["⚜️", g.pp, "Политическая власть"], ["❤️", `${g.support}%`, "Поддержка"],
        ["👥", `${g.manpower}т`, g.words.manpower], ["🔫", g.equipment, g.words.equipment],
        ["🏭", g.civ, g.words.build.civ], ["⚙️", g.mil, g.words.build.mil]
    ].map(([icon, value, title]) => {
        const item = el("span", "", `${icon} ${value}`);
        item.title = title;
        return item;
    }));
    return node;
}

function focusBlock() {
    const g = data.grand;
    const tree = el("div", "war-tree");
    tree.append(...Object.entries({ ...g.words.branches, nation: g.nation }).map(([branch, title]) => {
        const column = el("div", "war-branch");
        column.append(el("h4", "", title), ...g.focuses
            .filter((item) => item.branch === branch)
            .map((item) => {
                const state = item.done ? "done" : item.active ? "active" : item.reason ? "locked" : "";
                const action = item.done || item.active ? null :
                    choice(`Начать (ходов: ${item.turns})`,
                        () => act("grand_focus", "", item.code), item.reason);
                return card(`${item.done ? "✅ " : item.active ? "⏳ " : ""}${item.title}`,
                    [item.effect, ...(item.active ? [`Осталось ходов: ${item.left}.`] : [])],
                    action, state);
            }));
        return column;
    }));
    return block("focus", "🎯 Фокусы", tree);
}

function industryBlock() {
    const g = data.grand;
    const work = g.construction;
    return block("industry", "🏭 Заводы и производство",
        line(`${g.words.build.civ}: ${g.civ}. ${g.words.build.mil}: ${g.mil}. ${g.words.build.fort}: ${g.forts}.`),
        line(`${g.words.equipment}: ${g.equipment}, выпуск +${g.output} за ход.`),
        line(work ? `Строится: ${work.title} (${work.progress} из ${work.need}, +${g.points} за ход).`
            : `Стройка свободна, мощность ${g.points} за ход.`),
        row(...g.buildings.map((item) => {
            const node = button(`${item.title} (${item.cost})`, () => act("grand_build", "", item.code));
            node.disabled = Boolean(work);
            return node;
        })),
        line("Что нужно на одну боевую единицу:"),
        ...g.needs.map((item) => line(`${item.title}: ${g.words.equipment.toLowerCase()} ${item.equipment}, людей ${item.manpower} тыс.`)));
}

function researchBlock() {
    const g = data.grand;
    return block("research", `🔬 Исследования (${g.busy} из ${g.slots})`, ...g.techs.map((item) => {
        const reason = item.level >= item.max ? "Изучено полностью." : item.left ? `Осталось ходов: ${item.left}.`
            : g.busy >= g.slots ? "Все слоты заняты." : "";
        return card(`${item.title}: уровень ${item.level} из ${item.max}`,
            [`За уровень: ${item.effect}.`],
            choice(`Изучать (ходов: ${item.turns})`, () => act("grand_research", "", item.code), reason),
            item.left ? "active" : item.level >= item.max ? "done" : "");
    }));
}

function mobilizationBlock() {
    const g = data.grand;
    const laws = (key, action, title) => [el("h4", "", title), ...g.laws[key].map((law) => {
        const current = g.laws[key].find((item) => item.active).level;
        const reason = law.level > current && g.support < law.support ? `Нужна поддержка ${law.support}%.`
            : g.pp < g.law_cost ? `Нужно власти: ${g.law_cost}.` : "";
        return card(`${law.active ? "✅ " : ""}${law.title}`, [`${law.text}.`],
            law.active ? null : choice(`Ввести (${g.law_cost})`,
                () => act(action, "", String(law.level)), reason),
            law.active ? "done" : "");
    })];
    return block("mobil", "🪖 Люди, законы и командующий",
        ...laws("draft", "grand_draft", "Призыв"),
        ...laws("economy", "grand_economy", "Экономика"),
        el("h4", "", "Командующий"),
        ...g.generals.map((item) => card(`${item.active ? "✅ " : ""}${item.title}`, [`Даёт: ${item.effect}.`],
            item.active ? null : choice(`Назначить (${g.general_cost})`,
                () => act("grand_general", "", item.code),
                g.pp < g.general_cost ? `Нужно власти: ${g.general_cost}.` : ""),
            item.active ? "done" : "")));
}

// Особое дело жанра: свой отряд и своё хозяйство.
function questBlocks() {
    if (!data.quests) return [];

    const { base, team: q } = data.quests;
    const buildings = block("quests-base", base.title, ...base.items.map((item) => card(
        `${item.title}: уровень ${item.level} из ${base.max}`, [`Даёт: ${item.gives}.`],
        item.level >= base.max ? null : choice(`${item.level ? "Расширить" : "Основать"} (${item.cost})`,
            () => act("quest_build", "", item.code), data.funds < item.cost ? "Не хватает средств." : ""),
        item.level ? "done" : "")));

    const people = q.people.map((person) => {
        const actions = el("div", "war-jobs");

        if (!person.job) {
            actions.append(...person.jobs.map((job, index) => button(
                `${job.title}: шанс ${job.chance}%, добыча ${job.pay}`,
                () => act("quest_go", "", `${person.id}:${index}`))));
            if (person.hurt) {
                actions.append(button(`Восстановить силы (${q.heal})`, () => act("quest_heal", "", `${person.id}`)));
            }
        }

        return card(`${person.role}, уровень ${person.level}${person.hurt ? " (нужен отдых)" : ""}`,
            [`Опыт: ${person.xp} из ${person.need}.`,
                ...(person.job ? [`На задании: ${person.job}. Вернётся на следующем ходу.`] : [])],
            actions, person.job ? "active" : "");
    });
    const full = q.people.length >= q.max;
    return [block("quests", `${q.title} (${q.people.length} из ${q.max})`, ...people,
        line(full ? "Мест нет." : `Позвать в команду (${q.hire}):`),
        ...(full ? [] : [row(...q.roles.map((role, index) => {
            const node = button(role, () => act("quest_hire", "", String(index)));
            node.disabled = data.funds < q.hire;
            return node;
        }))])), buildings];
}

// В жанрах обычной жизни нет государства: только своя команда и своё дело.
function circlePanel() {
    const marks = /^(🤝|🧭|🏆|🩸|🕯|❤️|🏗|🔥)/u;
    const news = data.log.filter((text) => marks.test(text)).reverse().slice(0, 8);
    const { team, base } = data.quests;

    return [
        el("h3", "", `${team.title} и ${base.title}`),
        line(`${data.money}: ${data.funds}`),
        button("⏭ Прошло время: получить итоги", () => send("/next", {}, "Время прошло")),
        ...questBlocks(),
        block("log", "📰 Что было", ...(news.length ? news.map(line) : [line("Пока событий нет.")]))
    ];
}

const cityStory = () => CITY_GENRES.has(getChatState().game?.genre);

// Круг героя заводится сам: выбирать эпоху и сторону тут незачем.
async function startCircle() {
    const { options } = data;
    const setting = options.settings.find((item) => item.code === options.setting);
    if (!cityStory() || data.configured || !setting?.sides) return;

    data = await api.post(path("/setup"), {
        setting: setting.code, year: Number(options.year), era: 0, country: setting.sides[0][0], name: ""
    });
}

function panel() {
    if (cityStory() && data.quests) {
        for (const key of ["quests", "quests-base"]) {
            if (!opened.has(key)) opened.set(key, true);
        }
        return circlePanel();
    }

    const income = `${data.income >= 0 ? "+" : ""}${data.income}`;

    return [
        el("h3", "", data.name),
        line(data.date ? `📅 ${data.date}` : data.government.era),
        resources(),
        el("p", "war-stats", data.stats.map(([title, value]) => `${title} ${value}`).join(" · ")),
        el("p", "war-stats", `${data.money}: ${data.funds} (доход ${income})`),
        button("⏭ Следующий ход державы", () => send("/next", {}, "Ход державы сделан")),
        cityStory()
            ? button("🏙 Города и улицы", () => {
                dialog.close();
                openCity();
            })
            : button("🗺 Открыть фронт", () => {
                dialog.close();
                openFront();
            }),
        ...questBlocks(),
        block("log", "📰 Журнал событий",
            ...(data.log.length ? [...data.log].reverse().map(line) : [line("Пока событий нет.")])),
        focusBlock(),
        industryBlock(),
        researchBlock(),
        mobilizationBlock(),
        advisorsBlock(),
        powerBlock(),
        constitutionBlock(),
        orgsBlock(),
        lawsBlock(),
        billsBlock(),
        ...reformsBlock(),
        diplomacyBlock(),
        armyBlock(),
        block("glossary", "📚 Словарь", ...data.glossary.map(([term, text]) => line(`${term} — ${text}`))),
        button("🕰 Другая эпоха или сторона", () => {
            choosing = true;
            render();
        })
    ];
}

function render() {
    const body = dialog.querySelector(".sheet-body");
    const scroll = dialog.scrollTop;
    body.replaceChildren(...(!data.configured || choosing ? setupForm() : panel()));
    dialog.querySelector("h2").textContent = cityStory() ? "🤝 Мой круг" : "🏛 Государство";
    dialog.scrollTop = scroll;
}

function ensureDialog() {
    if (dialog) return;

    dialog = el("dialog", "sheet-dialog war-dialog panel");
    dialog.setAttribute("aria-label", "Государство");
    const title = el("h2", "", "🏛 Государство");
    // Фокус на заголовке, чтобы на телефоне не выскакивала клавиатура.
    title.tabIndex = -1;
    title.autofocus = true;
    dialog.append(title, el("div", "sheet-body"),
        button("Закрыть", () => dialog.close()));
    document.body.append(dialog);
}

// Вызывается и с карты: тогда сразу раскрывается нужный раздел.
export async function openRealm(section = "") {
    const current = getChatState().storyId;
    if (!current || busy) return;

    ensureDialog();

    if (current !== storyId) {
        opened.clear();
        query = "";
    }

    if (section) opened.set(section, true);

    storyId = current;
    choosing = false;
    busy = true;

    try {
        data = await api.get(path());
        await startCircle();
        render();
        dialog.showModal();
        dialog.querySelector(`[data-key="${CSS.escape(section)}"]`)?.scrollIntoView({ block: "start" });
    } catch (error) {
        showToast(error.message, "error");
    } finally {
        busy = false;
    }
}

export function initializeRealm() {
    byId("chat-realm")?.addEventListener("click", () => openRealm());

    document.addEventListener("rpg:chat-state", () => {
        const control = byId("chat-realm");
        if (!control) return;
        const { game } = getChatState();
        control.disabled = !game;

        // В повседневных жанрах кнопка открывает круг героя, а не государство.
        const circle = cityStory();
        const name = circle ? "Мой круг" : "Государство";
        control.hidden = game?.genre === "real_life";
        control.title = name;
        control.setAttribute("aria-label", name);
        control.firstElementChild.textContent = circle ? (game.genre === "romance" ? "💞" : "🤝") : "🏛";
    });
}
