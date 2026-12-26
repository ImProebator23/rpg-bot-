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
const TREATIES = {
    alliance: "Военный союз",
    nonaggression: "Пакт о ненападении",
    trade: "Торговый договор"
};
const RESOLUTIONS = {
    condemn: "Осуждение",
    sanctions: "Коллективные санкции",
    ceasefire: "Всеобщее перемирие"
};
const RULES = [
    "Каждый игрок ведёт свою сторону. Вводную задаёт история владельца комнаты, набор сторон — её жанр.",
    "Ход: все отдают приказы. Когда готовы все, сервер считает деньги, производство, бои и совет, а ИИ-мастер это описывает. Владелец может рассчитать ход раньше.",
    "Приказы, войска и деньги секретны. Все видят карту, новости, санкции, голосования и публичные заявления.",
    "Доход зависит от экономики и числа земель. Содержание войск стоит денег. Заказ готовится от 1 до 3 ходов.",
    "Наступление: выбери землю и долю сил. Защитнику помогают укрепления и военные союзники, исход решают силы и кубик.",
    "Договоры видят только участники. Нападение на партнёра по союзу или пакту и санкции против партнёра по союзу или торговле — нарушение: авторитет −15, стабильность −5, об этом узнают все.",
    "Честное расторжение договора штрафа не даёт.",
    "Санкции режут доход цели на 15% каждые и чуть бьют по тому, кто их ввёл.",
    "Совет: один проект за раз, итог в конце хода. Шесть нейтральных голосов охотнее идут против стороны с низким авторитетом. В стратегии стран у России, США, Британии, Китая и Франции есть вето.",
    "У каждого жанра свои организации, законы и суд. Организации дают пользу (доход, оборона, разведка, стабильность или авторитет), уровень повышается за деньги. В союзы принимают участники, нападение на соратника бьёт по авторитету (в политике ещё и нападение на члена ООН).",
    "Реформы вводят указом или голосованием. Вотум доверия и свой вопрос меняют стабильность: всё зависит от настроений и кубика.",
    "Выход из организации или конвенции стоит авторитета. Если на тебя напали, можно подать иск в суд.",
    "Разведка: выбери цель. Сервер бросает D20: полный перехват (приказы, войска, деньги), обрывки, ничего или провал агентуры.",
    "Мастер это ИИ. Сервер скрывает чужие приказы, но пересказ своими словами он отследить не может."
];

let dialog = null;
let data = null;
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

function roleName(code) {
    const player = data.players.find((item) => item.country === code);
    return player ? `${player.flag} ${player.name}` : "—";
}

function others() {
    return data.players.filter((player) => !player.you)
        .map((player) => [player.country, `${player.flag} ${player.name}`]);
}

function createForm() {
    const themes = select(data.themes.map((item) => [item.code, item.title]));

    return [
        field("Режим", themes),
        button("Создать партию", () => run(async () => {
            update(await post("/create", { theme: themes.value }));
        }))
    ];
}

function countryForm() {
    const setting = data.setting;
    const roles = select(Object.entries(setting.roles).map(([code, item]) =>
        [code, `${item.flag} ${item.name}`]));
    const name = el("input", "coop-input");
    name.placeholder = "Своё название";
    name.maxLength = 30;

    const info = el("p", "sheet-line");
    const describe = () => {
        const item = setting.roles[roles.value];
        name.hidden = roles.value !== "custom";
        info.textContent = Object.entries(item.offices)
            .map(([key, value]) => `${setting.sections[key]}: ${value}`).join(". ") +
            ". " + Object.entries(item.stats)
                .map(([key, value]) => `${setting.stats[key]} ${value}`).join(", ");
    };
    roles.addEventListener("change", describe);
    if (data.me) roles.value = data.me.country;
    describe();

    return [field(setting.role_word, roles), name, info,
        button(data.me ? "Сменить сторону" : "Занять сторону", () => run(async () => {
            update(await post("/country", { country: roles.value, name: name.value }));
        }))];
}

function ordersForm() {
    const setting = data.setting;
    const mine = setting.roles[data.me.country];
    const saved = data.me.orders;
    const inputs = {};

    const nodes = Object.entries(setting.sections).map(([key, title]) => {
        inputs[key] = area(800, `Приказ: ${mine.offices[key]}`);
        inputs[key].value = saved[key] || "";
        return block(title, key === "army", inputs[key]);
    });

    const counts = {};
    const production = Object.entries(setting.units).map(([code, unit]) => {
        counts[code] = el("input", "coop-input");
        counts[code].type = "number";
        counts[code].min = "0";
        counts[code].max = "10";
        counts[code].value = String(saved.build?.[code] || 0);
        return field(`${unit.name}: цена ${unit.cost}, ходов ${unit.turns}, сила ${unit.power}`,
            counts[code]);
    });

    const region = select([["", "Не наступать"],
        ...Object.entries(setting.regions)
            .filter(([code]) => data.world.regions[code] !== data.me.country)
            .map(([code, title]) => {
                const owner = data.world.regions[code];
                return [code, `${title} (${owner ? roleName(owner) : "ничья"})`];
            })]);
    region.value = saved.attack?.region || "";

    const force = select([["1", "Четверть сил"], ["2", "Половина сил"], ["3", "Все силы"]]);
    force.value = String(saved.attack?.force || 2);

    const statement = area(500, "Увидят все игроки после расчёта хода");
    statement.value = saved.statement || "";

    const target = select([["", "Не вести разведку"], ...others()]);
    target.value = saved.target || "";

    return [
        el("h3", "", `Приказы на ход ${data.turn}`),
        ...nodes,
        block("🏭 Производство", false, ...production),
        field(`⚔️ ${setting.attack}`, region),
        field("Какими силами", force),
        field("🕵️ Цель разведки", target),
        field("📢 Публичное заявление", statement),
        button("Отдать приказы", () => run(async () => {
            const orders = {};
            for (const [key, input] of Object.entries(inputs)) orders[key] = input.value;

            const build = {};
            for (const [code, input] of Object.entries(counts)) {
                build[code] = Math.max(0, Math.min(10, Math.trunc(Number(input.value) || 0)));
            }

            update(await post("/orders", {
                turn: data.turn, orders, build,
                statement: statement.value, target: target.value,
                attack: region.value, force: Number(force.value)
            }));
            showToast("Приказы приняты. Их видишь только ты.", "success");
        }))
    ];
}

function diplomacy(action, country = "", kind = "") {
    return run(async () => {
        update(await post("/diplomacy", { action, country, kind }));
        showToast("Принято", "success");
    });
}

function diplomacyForm() {
    const side = select(others());
    const treaty = select(Object.entries(TREATIES));
    const project = select(Object.entries(RESOLUTIONS));

    return block("🤝 Договоры, санкции, совет", false,
        field("Сторона", side),
        field("Договор", treaty),
        button("Предложить договор", () => diplomacy("propose", side.value, treaty.value)),
        button("Ввести санкции", () => diplomacy("sanction", side.value)),
        button("Снять санкции", () => diplomacy("unsanction", side.value)),
        field(`Проект: ${data.setting.council}`, project),
        button("Вынести на голосование", () => diplomacy("resolution", side.value, project.value)));
}

// Карта, договоры и голосование обновляются при каждом опросе.
function worldBlocks() {
    const { setting, world, me } = data;
    if (!world) return [];

    const map = el("div", "war-map");

    for (const [code, title] of Object.entries(setting.regions)) {
        const owner = world.regions[code];
        const cell = el("div", `war-region${owner && owner === me?.country ? " is-mine" : ""}` +
            (owner ? " is-taken" : ""));
        cell.append(el("strong", "", title), el("span", "", owner ? roleName(owner) : "ничья земля"));
        map.append(cell);
    }

    const nodes = [block("🗺 Карта фронта", true, map)];
    if (!me) return nodes;
    if (world.orgs) nodes.push(...lawBlocks());

    const lines = [];
    const partner = (pair) => pair.sides.find((code) => code !== me.country);

    for (const item of world.treaties) {
        const row = el("div", "sheet-row");
        row.append(el("span", "", `✅ ${TREATIES[item.kind]}: ${roleName(partner(item))}`),
            button("Расторгнуть", () => diplomacy("cancel", partner(item), item.kind)));
        lines.push(row);
    }

    for (const item of world.offers) {
        const [from, to] = item.sides;

        if (to === me.country) {
            const row = el("div", "sheet-actions");
            row.append(el("span", "", `📨 ${roleName(from)} предлагает: ${TREATIES[item.kind]}`),
                button("Принять", () => diplomacy("accept", from, item.kind)),
                button("Отклонить", () => diplomacy("reject", from, item.kind)));
            lines.push(row);
        } else {
            lines.push(el("p", "sheet-line", `⏳ Ждём ответа: ${roleName(to)}, ${TREATIES[item.kind]}`));
        }
    }

    for (const [from, to] of world.sanctions) {
        lines.push(el("p", "sheet-line", `🚫 ${roleName(from)} ввели санкции против ${roleName(to)}`));
    }

    if (world.ceasefire_until >= data.turn) {
        lines.push(el("p", "sheet-line", `🕊 Перемирие до хода ${world.ceasefire_until} включительно`));
    }

    if (world.resolution) {
        const { kind, target, author, votes } = world.resolution;
        const mine = votes[me.country];
        const actions = el("div", "sheet-actions");
        actions.append(el("strong", "",
            `🏛 ${setting.council}: ${RESOLUTIONS[kind]} — ${roleName(target)} (внёс ${roleName(author)})`),
        el("span", "", mine ? `Твой голос: ${{ yes: "за", no: "против", abstain: "воздержался" }[mine]}`
            : "Ты ещё не голосовал"),
        button("За", () => diplomacy("vote", "", "yes")),
        button("Против", () => diplomacy("vote", "", "no")),
        button("Воздержаться", () => diplomacy("vote", "", "abstain")));
        lines.push(actions);
    }

    if (lines.length) nodes.push(block("📋 Действующее", true, ...lines));

    const units = Object.entries(me.state.units || {})
        .map(([code, count]) => `${setting.units[code]?.name || code} ×${count}`);
    const queue = (me.state.queue || [])
        .map((item) => `${setting.units[item.unit]?.name} ×${item.count} к ходу ${item.ready}`);

    nodes.unshift(el("p", "war-stats",
        `${setting.money}: ${me.state.funds} (доход ${me.income >= 0 ? "+" : ""}${me.income}) · ` +
        `Силы: ${units.join(", ") || "нет"}` +
        (queue.length ? ` · Готовится: ${queue.join(", ")}` : "")));

    return nodes;
}

// Организации, договоры и суд (только политика и история).
function lawBlocks() {
    const { world, me, setting } = data;
    const mine = me.country;
    const groups = new Map();

    for (const org of world.orgs) {
        if (!groups.has(org.group)) groups.set(org.group, []);
        groups.get(org.group).push(org);
    }

    const card = (org) => {
        const joined = org.members.includes(mine);
        const inPlay = org.members.map(roleName).join(", ");
        const nodes = [
            el("p", "sheet-line", org.about),
            el("p", "sheet-line", `Уровень ${org.level}. Польза: ${org.bonus}.` +
                (org.pact ? " Оборонный союз." : "")),
            el("p", "sheet-line", `Из сторон партии: ${inPlay || "никого"}`)
        ];
        const actions = el("div", "sheet-actions");
        const act = (action, country = "") => diplomacy(action, country, org.code);

        if (joined) {
            if (org.cost) actions.append(button(`📈 Усилить (${org.cost})`, () => act("org_upgrade")));
            actions.append(button("Выйти", () => {
                if (window.confirm(`Выйти: ${org.name}? Авторитет −${org.leave}.`)) act("org_leave");
            }));
            if (org.head === mine) actions.append(button("Распустить", () => {
                if (window.confirm(`Распустить ${org.name}?`)) act("org_dissolve");
            }));
        } else if (org.applicants.includes(mine)) {
            actions.append(el("span", "", "⏳ Заявка на рассмотрении"));
        } else if (org.allowed) {
            actions.append(button("Вступить", () => act("org_join")));
        } else {
            actions.append(el("span", "", "Недоступно по географии"));
        }

        const decides = org.head ? org.head === mine : joined;

        for (const code of org.applicants) {
            if (code === mine || !decides) continue;
            actions.append(el("span", "", `📨 Заявка: ${roleName(code)}`));
            if (org.approved.includes(code)) {
                actions.append(el("span", "", "ты за, ждём остальных"));
            } else {
                actions.append(button("Принять", () => act("org_accept", code)),
                    button("Отклонить", () => act("org_reject", code)));
            }
        }

        const node = block(`${joined ? "✅ " : ""}${org.name}`, false, ...nodes, actions);
        node.classList.add("war-org");
        return node;
    };

    const sections = [...groups].map(([title, orgs]) => {
        const node = block(title, false, ...orgs.map(card));
        node.classList.add("war-group");
        return node;
    });

    const laws = world.laws.map((law) => {
        const signed = law.parties.includes(mine);
        const row = el("div", "sheet-row");
        row.append(el("span", "", `${signed ? "✅ " : ""}${law.name}. ${law.about}`),
            button(signed ? "Выйти" : "Присоединиться", () => {
                if (signed && !window.confirm(`Выйти: ${law.name}? Авторитет −8.`)) return;
                diplomacy(signed ? "law_leave" : "law_join", "", law.code);
            }));
        return row;
    });

    const court = [];

    for (const code of world.grounds) {
        const open = world.cases.some((item) => item.by === mine && item.against === code);
        court.push(open ? el("p", "sheet-line", `⏳ Иск подан: ${roleName(code)}`)
            : button(`Подать иск: ${roleName(code)}`, () => diplomacy("sue", code)));
    }

    for (const item of world.cases) {
        if (item.against !== mine) continue;
        const actions = el("div", "sheet-actions");
        actions.append(el("strong", "", `⚖️ Иск от: ${roleName(item.by)}`),
            button("Признать суд (штраф до 50, авторитет −3)", () => diplomacy("court_accept", item.by)),
            button("Отвергнуть (авторитет −15)", () => diplomacy("court_reject", item.by)));
        court.push(actions);
    }

    if (!court.length) {
        court.push(el("p", "sheet-line",
            "Иск можно подать, если на тебя напали или нарушили договор с тобой."));
    }

    const nodes = [
        ...reformBlocks(),
        block(`🏛 ${setting.labels.orgs}`, false, ...sections),
        block(`📜 ${setting.labels.laws}`, false, ...laws),
        block(`⚖️ ${setting.labels.court}${world.cases.some((item) => item.against === mine) ? " — на тебя подан иск" : ""}`,
            world.cases.some((item) => item.against === mine), ...court),
        block("📚 Словарь законов", false, ...world.glossary.map(([term, text]) =>
            el("p", "sheet-line", `${term} — ${text}`)))
    ];

    if (world.bulletin.length) {
        nodes.unshift(block(`🌐 ${setting.labels.news}`, true,
            ...world.bulletin.map((text) => el("p", "sheet-line", text))));
    }

    return nodes;
}

function reformBlocks() {
    const { world, setting } = data;
    const running = world.reform;
    const ballot = world.referendum;

    const rows = world.reforms.map((item) => {
        const row = el("div", "sheet-actions");
        row.append(el("span", "", `${item.name}: уровень ${item.level} из 3` +
            (running?.area === item.code ? `, идёт до хода ${running.ready}` : "")));

        if (item.level < 3 && !running) {
            row.append(button(`Указом (${item.cost}, стабильность −5)`,
                () => diplomacy("reform_decree", "", item.code)));
            if (!ballot) {
                row.append(button(`Через ${setting.labels.referendum.toLowerCase()} (${item.cost})`,
                    () => diplomacy("reform_vote", "", item.code)));
            }
        }

        return row;
    });

    const vote = ballot
        ? [el("p", "sheet-line", "🗳 Голосование назначено, итог в конце хода.")]
        : [button("Вотум доверия власти", () => diplomacy("ref_confidence"))];

    return [
        block("🏗 Реформы", false,
            el("p", "sheet-line", "Реформа занимает 2 хода: +6 к показателю. Одобренная народом укрепляет стабильность."),
            ...rows),
        block(`🗳 ${setting.labels.referendum}`, Boolean(ballot), ...vote)
    ];
}

function questionForm() {
    const question = area(150, "Вопрос на голосование, например: открыть ли границы?");

    return block("❓ Свой вопрос на голосование", false, question,
        button(`Назначить (${data.world.question_cost})`, () => run(async () => {
            update(await post("/diplomacy", {
                action: "ref_custom", country: "", kind: question.value
            }));
            question.value = "";
            showToast("Голосование назначено", "success");
        })));
}

function orgForm() {
    const name = el("input", "coop-input");
    name.placeholder = "Название организации";
    name.maxLength = 40;

    const bonus = select(Object.entries(data.world.bonuses));
    const about = area(200, "Цель и устав в двух фразах");
    const pact = el("input");
    pact.type = "checkbox";
    const check = el("label", "war-check");
    check.append(pact, el("span", "", "Оборонный союз: участники помогают при нападении"));

    return block("➕ Основать свою организацию", false,
        field("Название", name), field("Направление", bonus), field("Устав", about), check,
        button(`Основать (${data.world.create_cost})`, () => run(async () => {
            update(await post("/org", {
                name: name.value, bonus: bonus.value, about: about.value, pact: pact.checked
            }));
            name.value = "";
            about.value = "";
            showToast("Организация основана", "success");
        })));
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
    const key = [data.status, data.turn, data.me?.country, JSON.stringify(data.world?.regions),
        data.players.map((player) => player.country).join()].join("|");
    if (key === formKey) return;
    formKey = key;

    const forms = dialog.querySelector(".war-forms");
    const nodes = [];

    if (data.status === "none") {
        nodes.push(...(data.is_owner ? createForm()
            : [el("p", "sheet-line", "Жди: владелец комнаты создаёт партию.")]));
    } else if (data.status !== "active" || !data.me) {
        nodes.push(...countryForm());

        if (data.is_owner && data.status === "lobby") {
            nodes.push(button("Начать партию", () => run(async () => {
                update(await post("/start", {}));
            })));
        }
    } else {
        nodes.push(...ordersForm(), diplomacyForm(), dispatchForm());
        if (data.world.orgs) nodes.push(orgForm(), questionForm());

        if (data.is_owner) {
            nodes.push(button("Рассчитать ход сейчас", () => run(async () => {
                update(await post("/resolve", { turn: data.turn }));
            })));
        }
    }

    forms.replaceChildren(...nodes, roomControls());
}

// Точку в конце заголовка могли дописать уже после отрисовки.
const titleKey = (node) => node.firstChild.textContent.replace(/\.$/, "");

function renderState() {
    const state = dialog.querySelector(".war-state");
    const nodes = [
        el("h2", "", data.title),
        el("p", "sheet-line", data.setting?.title || ""),
        el("p", "sheet-line", data.status === "active"
            ? `Ход ${data.turn}${data.game_date ? ` · ${data.game_date}` : ""}${data.resolving ? " · мастер считает…" : ""}`
            : "Подготовка партии"),
        ...data.players.map((player) => el("p", "sheet-line",
            `${data.status === "active" ? (player.ready ? "✅" : "⏳") : "•"} ` +
            `${player.flag} ${player.name}${player.you ? " (ты)" : ""}`))
    ];

    if (data.me) {
        nodes.push(el("p", "war-stats", Object.entries(data.setting.stats)
            .map(([key, title]) => `${title} ${data.me.state[key]}`).join(" · ")));
    }

    nodes.push(...worldBlocks());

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
        .map((node) => [titleKey(node), node.open]));

    const all = nodes.flatMap((node) => [node, ...node.querySelectorAll("details")]);

    for (const node of all) {
        if (node.tagName === "DETAILS" && opened.has(titleKey(node))) {
            node.open = opened.get(titleKey(node));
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
