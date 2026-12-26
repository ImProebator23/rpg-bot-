"use strict";

/** Страница «Мир на карте»: выбор страны и сведения о ней. */

import { el } from "./ui.js";
import { createGlobe, loadWorld } from "./globe.js";
import { depthOn, toggleDepth } from "./depth.js";
import { startPage } from "./page.js";

const byId = (id) => document.getElementById(id);

// Страны, для которых в игре есть конституции по эпохам.
const KNOWN = {
    RUS: "ru", USA: "us", GBR: "uk", DEU: "de", FRA: "fr", CHN: "cn", JPN: "jp",
    TUR: "tr", ITA: "it", UKR: "ua", POL: "pl", ESP: "es", IND: "in"
};
const number = new Intl.NumberFormat("ru-RU");

function link(href, text) {
    const node = el("a", "button-link", text);
    node.href = href;
    return node;
}

function show(world, country) {
    const panel = byId("panel");
    panel.hidden = !country;
    if (!country) return;

    const capital = world.cities.find((city) => city[3] && city[4] === country.id);
    const close = el("button", "", "Закрыть");
    close.type = "button";
    close.addEventListener("click", () => {
        panel.hidden = true;
    });
    const code = KNOWN[country.id];

    panel.replaceChildren(
        el("h2", "", country.name),
        el("p", "", `Столица: ${capital ? capital[0] : "нет данных"}.`),
        el("p", "", `Население: ${number.format(country.people)} человек.`),
        el("p", "", `ВВП: ${number.format(Math.round(country.gdp / 1000))} млрд долларов.`),
        ...(code
            ? [link(`./library?country=${code}`, "📖 Конституции этой страны"),
                link(`./studio?country=${code}`, "✍️ Написать свою на её основе")]
            : [link("./studio", "✍️ Написать конституцию")]),
        close
    );
}

async function start() {
    startPage();

    const depth = byId("depth");
    const label = () => {
        depth.textContent = depthOn() ? "3D: включено" : "3D: выключено";
    };
    label();

    let world;

    try {
        world = await loadWorld();
    } catch {
        byId("panel").hidden = false;
        byId("panel").replaceChildren(el("p", "", "Карта не загрузилась. Проверь интернет и обнови страницу."));
        return;
    }

    const globe = createGlobe(byId("globe"), world, { onPick: (country) => show(world, country) });

    byId("names").append(...world.countries.map((country) => {
        const option = el("option");
        option.value = country.name;
        return option;
    }));
    byId("search").addEventListener("input", () => {
        const word = byId("search").value.trim().toLowerCase();
        const found = word.length > 1 && (world.countries.find((c) => c.name.toLowerCase() === word) ||
            world.countries.find((c) => c.name.toLowerCase().startsWith(word)));
        if (!found) return;
        globe.focus(found);
        show(world, found);
    });

    for (const button of document.querySelectorAll("[data-layer]")) {
        button.addEventListener("click", () => {
            globe.setLayer(button.dataset.layer);
            document.querySelectorAll("[data-layer]").forEach((other) =>
                other.classList.toggle("is-on", other === button));
        });
    }

    depth.addEventListener("click", () => {
        toggleDepth();
        label();
    });
    byId("less").addEventListener("click", () => globe.zoom(1 / 1.3));
    byId("more").addEventListener("click", () => globe.zoom(1.3));
}

start();
