"use strict";

/**
 * Выдуманный мир для жанров, где Земля не подходит. Из одного и того же
 * номера истории всегда получается одна и та же карта.
 */

const STEP = 4;
const COLS = 360 / STEP;
const ROWS = 34;
const TOP = 68;
const RAD = Math.PI / 180;
const NAMES = ["Север", "Заречье", "Пустоши", "Вольный берег", "Старый предел", "Туманный край",
    "Дальняя марка", "Солёные острова", "Красные холмы", "Тихая гавань", "Каменный пояс",
    "Нижние земли", "Зелёный дол", "Железный кряж"];

function random(seed) {
    let state = 2166136261;
    for (const letter of String(seed)) state = Math.imul(state ^ letter.charCodeAt(0), 16777619);

    return () => {
        state = (state + 0x6d2b79f5) | 0;
        let value = Math.imul(state ^ (state >>> 15), 1 | state);
        value ^= value + Math.imul(value ^ (value >>> 7), 61 | value);
        return ((value ^ (value >>> 14)) >>> 0) / 4294967296;
    };
}

function distance(a, b) {
    const cos = Math.sin(a[1] * RAD) * Math.sin(b[1] * RAD) +
        Math.cos(a[1] * RAD) * Math.cos(b[1] * RAD) * Math.cos((a[0] - b[0]) * RAD);
    return Math.acos(Math.max(-1, Math.min(1, cos))) / RAD;
}

export function buildWorld(seed, sides = [], regions = []) {
    const next = random(seed);
    const lands = Array.from({ length: 8 }, () => [next() * 360 - 180, next() * 100 - 50, 20 + next() * 24]);

    // Общие углы соседних клеток сдвинуты одинаково, поэтому в карте нет дыр.
    const corners = Array.from({ length: ROWS + 1 }, (_, row) => Array.from({ length: COLS }, (_, col) => [
        -180 + col * STEP + (next() - 0.5) * 2.8, TOP - row * STEP + (next() - 0.5) * 2.8
    ]));
    const corner = (row, col) => {
        const [lon, lat] = corners[row][col % COLS];
        const shifted = col === COLS ? lon + 360 : lon;
        return [Math.round(shifted * 10), Math.round(lat * 10)];
    };

    const cells = [];

    for (let row = 0; row < ROWS; row += 1) {
        for (let col = 0; col < COLS; col += 1) {
            const at = [-180 + (col + 0.5) * STEP, TOP - (row + 0.5) * STEP];
            const rough = (next() - 0.5) * 0.45;

            if (lands.some((land) => distance(at, land) / land[2] + rough < 1)) {
                cells.push({ at, ring: [...corner(row, col), ...corner(row, col + 1),
                    ...corner(row + 1, col + 1), ...corner(row + 1, col)] });
            }
        }
    }

    const wanted = sides.slice(0, 24);

    for (let i = 0; wanted.length < 12 && i < NAMES.length; i += 1) {
        wanted.push([`free${i}`, NAMES[i]]);
    }

    // Столицы расставляются как можно дальше друг от друга.
    const seeds = [cells[Math.floor(next() * cells.length)].at];

    while (seeds.length < wanted.length) {
        let best = null;
        let far = -1;

        for (const cell of cells) {
            const gap = Math.min(...seeds.map((point) => distance(point, cell.at)));
            if (gap > far) {
                far = gap;
                best = cell.at;
            }
        }

        seeds.push(best);
    }

    const owned = wanted.map(() => []);

    for (const cell of cells) {
        let index = 0;
        let near = Infinity;

        seeds.forEach((point, i) => {
            const gap = distance(point, cell.at);
            if (gap < near) {
                near = gap;
                index = i;
            }
        });

        owned[index].push(cell);
    }

    const countries = wanted.map(([id, name], i) => ({
        id, name, people: 0, gdp: 0, label: seeds[i], rings: owned[i].map((cell) => cell.ring)
    }));
    const cities = countries.map((country, i) => [`Столица: ${country.name}`, seeds[i][0], seeds[i][1] - 1.5, 1, country.id]);

    for (const region of regions) {
        const found = countries.findIndex((country) => region.owner && region.owner.endsWith(country.name));
        const pool = found >= 0 ? owned[found] : cells;
        const cell = pool[Math.floor(next() * pool.length)];
        if (cell) cities.push([region.name, cell.at[0], cell.at[1], 1, found >= 0 ? countries[found].id : ""]);
    }

    return { countries, cities, seamless: true };
}
