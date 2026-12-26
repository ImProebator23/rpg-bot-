"use strict";

/** Библиотека: конституции по эпохам, уставы организаций и миры игры. */

import { el } from "./ui.js";
import { startPage } from "./page.js";

const byId = (id) => document.getElementById(id);
let data = null;

function text(tag, value, className = "") {
    return el(tag, className, value);
}

function folder(title, fill) {
    const node = el("details");
    node.append(text("summary", title));
    // Содержимое строится только при открытии: библиотека большая.
    node.addEventListener("toggle", () => {
        if (node.open && node.childElementCount === 1) node.append(...fill());
    });
    return node;
}

function chapters(list) {
    return list.map(([title, articles]) => folder(title,
        () => articles.map((article, index) => text("p", `${index + 1}. ${article}`))));
}

function numbered(list) {
    return list.map((article, index) => text("p", `${index + 1}. ${article}`));
}

function officialLink(url) {
    const link = el("a", "", "Перейти к настоящей конституции и законам");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.addEventListener("click", (event) => {
        if (!window.confirm(`Открыть официальный сайт?\n${url}`)) event.preventDefault();
    });
    return link;
}

function period(item) {
    return item.to >= 9999 ? `с ${item.from}` : `${item.from}–${item.to}`;
}

const inYear = (item, year) => !year || (item.from <= year && year <= item.to);

const SECTIONS = {
    countries: (word, year) => data.countries.flatMap((country) => {
        const periods = country.periods.filter((item) => inYear(item, year) &&
            `${country.name} ${item.title}`.toLowerCase().includes(word));
        if (!periods.length) return [];

        return [folder(`${country.flag} ${country.name}`, () => [
            officialLink(country.url),
            ...periods.map((item) => folder(`${item.title} (${period(item)})`,
                () => chapters(item.constitution)))
        ])];
    }),

    orgs: (word, year) => data.orgs
        .filter((org) => inYear(org, year) &&
            `${org.name} ${org.charter[0]}`.toLowerCase().includes(word))
        .map((org) => folder(`${org.name} (${period(org)})`, () => numbered(org.charter))),

    laws: (word, year) => data.laws
        .filter((law) => inYear(law, year) && `${law.name} ${law.about}`.toLowerCase().includes(word))
        .map((law) => folder(`${law.name} (${period(law)})`, () => [text("p", law.about)])),

    genres: (word) => data.genres
        .filter((genre) => genre.title.toLowerCase().includes(word))
        .map((genre) => folder(genre.title, () => [
            ...genre.eras.map((era) => folder(`Кодекс: ${era.name}`, () => chapters(era.constitution))),
            folder("Организации", () => genre.orgs.map((org) => folder(org.name, () => numbered(org.charter)))),
            folder("Законы", () => genre.laws.map((law) => text("p", `${law.name}. ${law.about}`)))
        ]))
};

function render() {
    const word = byId("search").value.trim().toLowerCase();
    const year = Math.trunc(Number(byId("year").value)) || 0;
    const found = SECTIONS[byId("section").value](word, year);

    byId("list").replaceChildren(...(found.length ? found : [text("p", "Ничего не найдено.")]));
}

async function start() {
    startPage();

    try {
        const response = await fetch("./library.json");
        if (!response.ok) throw new Error(String(response.status));
        data = await response.json();
    } catch {
        byId("list").replaceChildren(text("p", "Библиотека не загрузилась. Проверь интернет и обнови страницу."));
        return;
    }

    const code = new URLSearchParams(window.location.search).get("country");
    const country = data.countries.find((item) => item.code === code);
    if (country) byId("search").value = country.name;

    for (const id of ["section", "year", "search"]) byId(id).addEventListener("input", render);
    render();
}

start();
