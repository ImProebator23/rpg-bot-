"use strict";

/** Экран игры без интернета. */

import { el } from "./ui.js";
import { startPage } from "./page.js";
import { advise, begin, CHOICES, play } from "./offline-engine.js";

const KEY = "path_rpg_v4_offline";
const byId = (id) => document.getElementById(id);

// Мир на случай, если библиотека ещё не сохранена на устройстве.
const FALLBACK = {
    code: "road", title: "Дорога", money: "Монеты",
    places: ["старый тракт", "придорожная таверна", "заброшенная башня", "рыночная площадь"],
    factions: ["местные бароны", "вольные торговцы"],
    allies: ["проводник", "наёмник"]
};

let genres = [FALLBACK];
let state = null;

const genreOf = () => genres.find((item) => item.code === state.genre) || FALLBACK;

function save() {
    try {
        localStorage.setItem(KEY, JSON.stringify(state));
    } catch {
        // Без хранилища игра идёт до закрытия страницы.
    }
}

function load() {
    try {
        const value = JSON.parse(localStorage.getItem(KEY));
        return value && Array.isArray(value.log) ? value : null;
    } catch {
        return null;
    }
}

function render() {
    byId("start").hidden = Boolean(state);
    byId("game").hidden = !state;
    if (!state) return;

    byId("stats").textContent =
        `${state.hero} · ход ${state.turn} · здоровье ${Math.max(0, state.hp)}/10 · ` +
        `${genreOf().money} ${state.gold} · слава ${state.fame} · ` +
        `вещи: ${state.items.join(", ") || "нет"}`;
    byId("story").replaceChildren(...state.log.map((entry) =>
        el("div", `entry${entry.mine ? " is-mine" : ""}`, entry.text)));
    byId("send").disabled = state.hp <= 0;
    byId("story").lastElementChild?.scrollIntoView({ block: "nearest" });
}

function act(action) {
    if (!state || !action.trim()) return;
    play(state, genreOf(), action);
    byId("action").value = "";
    save();
    render();
}

function fillGenres() {
    const word = byId("genre-search").value.trim().toLowerCase();
    const found = genres.filter((item) => item.title.toLowerCase().includes(word));

    byId("genre").replaceChildren(...(found.length ? found : genres).map((item) => {
        const option = el("option", "", item.title);
        option.value = item.code;
        return option;
    }));
}

function showStatus() {
    // В программе для ПК без интернета страница открывается по адресу app:.
    byId("status").textContent = window.location.protocol === "app:"
        ? "Это версия игры без интернета."
        : navigator.onLine === false
            ? "Интернета нет — играем на устройстве."
            : "Интернет есть: вернись в онлайн-игру, чтобы отвечал ИИ.";
}

async function start() {
    startPage();
    showStatus();
    window.addEventListener("online", showStatus);
    window.addEventListener("offline", showStatus);

    try {
        const response = await fetch("./library.json");
        if (response.ok) genres = (await response.json()).genres;
    } catch {
        // Останется запасной мир.
    }

    fillGenres();
    state = load();
    render();

    byId("genre-search").addEventListener("input", fillGenres);
    byId("begin").addEventListener("click", () => {
        const genre = genres.find((item) => item.code === byId("genre").value) || genres[0];
        state = begin(genre, byId("hero").value.trim());
        save();
        render();
    });
    byId("send").addEventListener("click", () => act(byId("action").value));
    byId("action").addEventListener("keydown", (event) => {
        if (event.key === "Enter") act(byId("action").value);
    });
    byId("advice").addEventListener("click", () => {
        state.log.push({ mine: false, text: advise(state, genreOf()) });
        save();
        render();
    });
    byId("restart").addEventListener("click", () => {
        if (!window.confirm("Начать заново? Текущее приключение удалится.")) return;
        state = null;
        try {
            localStorage.removeItem(KEY);
        } catch {
            // Нечего удалять.
        }
        render();
    });
    byId("choices").append(...CHOICES.map((text) => {
        const button = el("button", "", text);
        button.type = "button";
        button.addEventListener("click", () => act(text));
        return button;
    }));
}

start();
