"use strict";

/**
 * Конструктор: свои конституции и международные организации.
 * Всё хранится на устройстве и работает без интернета.
 */

import { el } from "./ui.js";
import { startPage } from "./page.js";

const KEY = "path_rpg_v4_studio";
const view = document.getElementById("view");
let library = { countries: [], orgs: [] };
let docs = [];
let draft = { constitution: null, organization: null };
let tab = "constitution";

// ------------------------------------------------------------
// Хранилище
// ------------------------------------------------------------

function loadDocs() {
    try {
        const value = JSON.parse(localStorage.getItem(KEY));
        return Array.isArray(value) ? value.filter(valid) : [];
    } catch {
        return [];
    }
}

function valid(doc) {
    return Boolean(doc && typeof doc.id === "string" && typeof doc.title === "string" &&
        ["constitution", "organization"].includes(doc.kind) && Array.isArray(doc.chapters) &&
        doc.chapters.every((part) => part && typeof part.title === "string" &&
            Array.isArray(part.articles) && part.articles.every((text) => typeof text === "string")));
}

function keep() {
    try {
        localStorage.setItem(KEY, JSON.stringify(docs));
        return true;
    } catch {
        return false;
    }
}

const newId = () => `d${Date.now().toString(36)}${Math.floor(Math.random() * 1e6).toString(36)}`;

// ------------------------------------------------------------
// Элементы
// ------------------------------------------------------------

function button(text, handler) {
    const node = el("button", "", text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
}

function row(...nodes) {
    const node = el("div", "row");
    node.append(...nodes);
    return node;
}

function field(title, control) {
    const node = el("label");
    node.append(el("span", "", title), control);
    return node;
}

function input(value, placeholder, limit, onInput) {
    const node = el("input");
    node.value = value;
    node.placeholder = placeholder;
    node.maxLength = limit;
    node.addEventListener("input", () => onInput(node.value));
    return node;
}

function select(options, onChange) {
    const node = el("select");

    for (const [value, text] of options) {
        const option = el("option", "", text);
        option.value = value;
        node.append(option);
    }

    node.addEventListener("change", () => onChange(node.value));
    return node;
}

// ------------------------------------------------------------
// Шаблоны
// ------------------------------------------------------------

function blank(kind) {
    return {
        id: newId(), kind, title: "", status: "", members: [],
        chapters: kind === "constitution"
            ? [{ title: "Основы строя", articles: ["Источник власти — народ."] }]
            : [{
                title: "Устав",
                articles: [
                    "Цель организации: мир и сотрудничество.",
                    "Вступить может любая страна, принявшая устав.",
                    "Решения принимаются большинством голосов.",
                    "Участник может выйти, предупредив остальных."
                ]
            }]
    };
}

function fromCountry(country, period) {
    return {
        ...blank("constitution"),
        title: `${period.title}: новая редакция`,
        chapters: period.constitution.map(([title, articles]) => ({ title, articles: [...articles] }))
    };
}

function fromOrg(org) {
    return {
        ...blank("organization"),
        title: `${org.name}: новая редакция`,
        chapters: [{ title: "Устав", articles: [...org.charter] }]
    };
}

// ------------------------------------------------------------
// Текст, голосование, сохранение
// ------------------------------------------------------------

function asText(doc) {
    const lines = [doc.title || "Без названия", doc.status || "Проект.", ""];

    if (doc.members.length) lines.push(`Участники: ${doc.members.join(", ")}.`, "");

    for (const part of doc.chapters) {
        lines.push(part.title);
        part.articles.forEach((text, index) => lines.push(`${index + 1}. ${text}`));
        lines.push("");
    }

    return lines.join("\n");
}

function vote(doc, people) {
    if (!doc.title.trim()) {
        window.alert("Сначала напиши название.");
        return;
    }

    const yes = 30 + Math.floor(Math.random() * 61);
    const passed = yes > (people ? 50 : 60);
    const who = people ? "народом" : "парламентом";
    doc.status = passed
        ? `Принято ${who}: за ${yes}%.`
        : `Отклонено ${who}: за ${yes}%. Измени текст и попробуй снова.`;
    doc.votedText = JSON.stringify([doc.title, doc.chapters]);
    save(doc);
}

function save(doc) {
    const copy = structuredClone(doc);
    const index = docs.findIndex((item) => item.id === doc.id);

    if (index >= 0) docs[index] = copy;
    else docs.unshift(copy);

    if (!keep()) window.alert("Не удалось сохранить на устройстве. Скачай копию.");
    render();
}

// Правка после голосования возвращает документ в проект.
function changed(doc) {
    if (doc.status && doc.votedText !== JSON.stringify([doc.title, doc.chapters])) {
        doc.status = "";
        const node = document.getElementById("status");
        if (node) node.textContent = "Проект: текст изменён, нужно новое голосование.";
    }
}

function download(name, content, type) {
    const url = URL.createObjectURL(new Blob([content], { type }));
    const link = el("a");
    link.href = url;
    link.download = name;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function copyText(doc) {
    try {
        await navigator.clipboard.writeText(asText(doc));
        window.alert("Текст скопирован.");
    } catch {
        window.alert("Не получилось скопировать. Скачай файл.");
    }
}

// ------------------------------------------------------------
// Экраны
// ------------------------------------------------------------

function editor(doc) {
    const nodes = [field("Название", input(doc.title, "Название документа", 120, (value) => {
        doc.title = value;
        changed(doc);
    }))];

    if (doc.kind === "organization") {
        const checks = el("div", "checks");

        for (const country of library.countries) {
            const box = el("input");
            box.type = "checkbox";
            box.checked = doc.members.includes(country.name);
            box.addEventListener("change", () => {
                doc.members = box.checked
                    ? [...doc.members, country.name]
                    : doc.members.filter((name) => name !== country.name);
            });
            const label = el("label", "check");
            label.append(box, el("span", "", `${country.flag} ${country.name}`));
            checks.append(label);
        }

        nodes.push(el("p", "", "Участники:"), checks,
            field("Своя страна или союзник", input("", "Название и клавиша Enter", 60, () => {})));
        const own = nodes.at(-1).querySelector("input");
        own.addEventListener("keydown", (event) => {
            const name = own.value.trim();
            if (event.key !== "Enter" || !name || doc.members.includes(name)) return;
            doc.members.push(name);
            render();
        });
        nodes.push(el("p", "note", `Сейчас: ${doc.members.join(", ") || "никого"}.`));
    }

    doc.chapters.forEach((part, at) => {
        const box = el("div", "entry");
        box.append(field("Раздел", input(part.title, "Название раздела", 120, (value) => {
            part.title = value;
            changed(doc);
        })));
        part.articles.forEach((text, index) => {
            const area = el("textarea");
            area.rows = 3;
            area.maxLength = 2000;
            area.value = text;
            area.addEventListener("input", () => {
                part.articles[index] = area.value;
                changed(doc);
            });
            box.append(field(`Статья ${index + 1}`, area), row(button("Удалить статью", () => {
                part.articles.splice(index, 1);
                changed(doc);
                render();
            })));
        });
        box.append(row(button("➕ Статья", () => {
            part.articles.push("");
            render();
        }), button("Удалить раздел", () => {
            if (!window.confirm("Удалить раздел вместе со статьями?")) return;
            doc.chapters.splice(at, 1);
            changed(doc);
            render();
        })));
        nodes.push(box);
    });

    const status = el("p", "", doc.status || "Проект, голосования ещё не было.");
    status.id = "status";

    nodes.push(
        row(button("➕ Новый раздел", () => {
            doc.chapters.push({ title: "Новый раздел", articles: [""] });
            render();
        })),
        status,
        row(button("🏛 Голосует парламент", () => vote(doc, false)),
            button("🗳 Голосует народ", () => vote(doc, true))),
        row(button("💾 Сохранить", () => save(doc)),
            button("⬇️ Скачать текст", () => download("document.txt", asText(doc), "text/plain;charset=utf-8")),
            button("📋 Скопировать", () => copyText(doc)))
    );

    return nodes;
}

function start(kind) {
    const options = [["", kind === "constitution" ? "Чистый лист" : "Новая организация"]];
    const sources = [null];

    if (kind === "constitution") {
        for (const country of library.countries) {
            for (const period of country.periods) {
                options.push([String(sources.length), `${country.flag} ${period.title} (с ${period.from})`]);
                sources.push({ country, period });
            }
        }
    } else {
        for (const org of library.orgs) {
            options.push([String(sources.length), org.name]);
            sources.push(org);
        }
    }

    const picker = select(options, () => {});

    return [
        field("Взять за основу", picker),
        row(button("Открыть новый документ", () => {
            const source = sources[Number(picker.value) || 0];
            draft[kind] = !source ? blank(kind)
                : kind === "constitution" ? fromCountry(source.country, source.period) : fromOrg(source);
            render();
        }))
    ];
}

function saved() {
    const file = el("input");
    file.type = "file";
    file.accept = "application/json,.json";
    file.addEventListener("change", async () => {
        try {
            const list = JSON.parse(await file.files[0].text());
            const good = list.filter(valid).map((doc) => ({
                ...doc, id: newId(), members: Array.isArray(doc.members) ? doc.members.map(String) : []
            }));
            docs = [...good, ...docs];
            keep();
            render();
        } catch {
            window.alert("Это не копия документов игры.");
        }
    });

    const list = docs.map((doc) => {
        const box = el("div", "entry");
        box.append(el("strong", "", doc.title || "Без названия"),
            el("p", "note", `${doc.kind === "constitution" ? "Конституция" : "Организация"}. ${doc.status || "Проект."}`),
            row(button("Открыть", () => {
                draft[doc.kind] = structuredClone(doc);
                tab = doc.kind;
                render();
            }), button("Удалить", () => {
                if (!window.confirm("Удалить документ?")) return;
                docs = docs.filter((item) => item.id !== doc.id);
                keep();
                render();
            })));
        return box;
    });

    return [
        ...(list.length ? list : [el("p", "", "Пока ничего не сохранено.")]),
        row(button("⬇️ Скачать копию всех документов",
            () => download("documents.json", JSON.stringify(docs), "application/json"))),
        field("Загрузить копию", file)
    ];
}

function render() {
    for (const node of document.querySelectorAll("[data-tab]")) {
        node.classList.toggle("is-on", node.dataset.tab === tab);
    }

    const scroll = window.scrollY;

    view.replaceChildren(...(tab === "saved" ? saved() : [
        ...start(tab),
        ...(draft[tab] ? editor(draft[tab]) : [])
    ]));
    window.scrollTo(0, scroll);
}

async function init() {
    startPage();

    try {
        const response = await fetch("./library.json");
        if (response.ok) library = await response.json();
    } catch {
        // Без шаблонов остаётся чистый лист.
    }

    docs = loadDocs();

    const code = new URLSearchParams(window.location.search).get("country");
    const country = library.countries.find((item) => item.code === code);
    if (country) draft.constitution = fromCountry(country, country.periods.at(-1));

    for (const node of document.querySelectorAll("[data-tab]")) {
        node.addEventListener("click", () => {
            tab = node.dataset.tab;
            render();
        });
    }

    render();
}

init();
