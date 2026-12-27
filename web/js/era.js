"use strict";

/** Время истории: год из игровой даты и карта мира того времени. */

// Карты границ: с какого года действует каждая.
const SNAPSHOTS = [
    [-500, "bc500"], [-1, "bc1"], [400, "400"], [800, "800"], [1000, "1000"], [1200, "1200"],
    [1279, "1279"], [1400, "1400"], [1492, "1492"], [1530, "1530"], [1600, "1600"], [1715, "1715"],
    [1815, "1815"], [1880, "1880"], [1900, "1900"], [1914, "1914"], [1920, "1920"], [1930, "1930"],
    [1938, "1938"], [1941, "1941"], [1945, "1945"], [1960, "1960"], [1994, "1994"], [2000, "2000"],
    [2010, "2010"]
];
const LEADERS = [
    [/гитлер|фюрер|бисмарк|кайзер/i, "de"], [/сталин|ленин|хрущ|брежнев|горбач|ельцин|путин|петр i|пётр i|екатерин|иван грозн|николай ii/i, "ru"],
    [/черчил|чемберлен|тэтчер|королева виктория/i, "uk"], [/рузвельт|трумэн|кеннеди|линкольн|вашингтон|рейган|трамп/i, "us"],
    [/наполеон|де голль|людовик/i, "fr"], [/муссолини|цезарь/i, "it"], [/мао|дэн сяопин|си цзиньпин/i, "cn"],
    [/хирохито|тодзио|сёгун|император японии/i, "jp"], [/ататюрк|султан|эрдоган/i, "tr"]
];

export function storyYear(text) {
    const value = String(text || "");
    const found = value.match(/(\d{1,4})\s*(?:-?м\s+)?(?:год|г\.)/i) || value.match(/(?<!\d)(1\d{3}|20\d{2})(?!\d)/);
    if (!found) return null;

    const year = Number(found[1]);
    return /до\s+н/i.test(value) ? -year : year;
}

export function guessCountry(text) {
    const value = String(text || "");
    return LEADERS.find(([pattern]) => pattern.test(value))?.[1] || "";
}

// null — наше время, тогда берётся современная карта.
export function snapshotFor(year) {
    if (year === null || year > 2011) return null;

    // Карта 1941 года показывает оккупацию и действует только в войну.
    if (year >= 1941 && year <= 1944) return "1941";

    const past = SNAPSHOTS.filter(([from, key]) => from <= year && key !== "1941");
    return past.length ? past[past.length - 1][1] : "bc500";
}

const loaded = new Map();

export async function loadEra(key) {
    if (!loaded.has(key)) {
        const response = await fetch(`./history/${key}.json`);
        if (!response.ok) throw new Error(String(response.status));
        loaded.set(key, await response.json());
    }

    return loaded.get(key);
}
