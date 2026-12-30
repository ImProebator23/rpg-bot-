"use strict";

/**
 * Свои пиксельные картинки «Бункера»: каждая катастрофа рисуется кодом
 * в маленький холст и растягивается без сглаживания.
 */

const WIDTH = 240;
const HEIGHT = 112;

// Небо (верх, низ), земля.
const SKIES = {
    nuclear: ["#2a1608", "#c2571c", "#241610"],
    virus: ["#0d1a16", "#4f7a58", "#161d18"],
    zombie: ["#10120c", "#5a5e33", "#181a10"],
    flood: ["#0b1626", "#4a6d86", "#14324a"],
    asteroid: ["#160b14", "#8c3b2e", "#1f1310"],
    machines: ["#07101a", "#2d4356", "#10161c"],
    aliens: ["#0a0820", "#3b2c66", "#121022"],
    heat: ["#5a1c05", "#f09a35", "#3a1e0c"],
    volcano: ["#120808", "#6e2716", "#1a0f0c"],
    war: ["#14100e", "#7a4b30", "#1c1612"],
    gas: ["#111706", "#8a9a2a", "#1a1f0e"],
    sleep: ["#06081a", "#29346a", "#10122a"]
};

function seeded(text) {
    let state = 7;
    for (const char of text) state = (state * 31 + char.charCodeAt(0)) % 2147483647;

    return () => {
        state = (state * 48271) % 2147483647;
        return state / 2147483647;
    };
}

function scene(pen, key, time) {
    const [top, bottom, ground] = SKIES[key] || SKIES.nuclear;
    const random = seeded(key);
    const rect = (x, y, w, h, color) => {
        pen.fillStyle = color;
        pen.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h));
    };
    const disc = (x, y, r, color) => {
        for (let dy = -r; dy <= r; dy += 1) {
            const half = Math.floor(Math.sqrt(r * r - dy * dy));
            rect(x - half, y + dy, half * 2 + 1, 1, color);
        }
    };

    // Небо полосами — как на старой приставке.
    const sky = pen.createLinearGradient(0, 0, 0, 84);
    sky.addColorStop(0, top);
    sky.addColorStop(1, bottom);
    pen.fillStyle = sky;
    pen.fillRect(0, 0, WIDTH, HEIGHT);

    if (key === "nuclear") {
        rect(166, 38, 10, 46, "#e8a04a");
        disc(171, 36, 18, "#e8a04a");
        disc(157, 40, 10, "#c9702c");
        disc(185, 40, 10, "#c9702c");
        disc(171, 30, 12, "#ffd98a");
    } else if (key === "asteroid") {
        for (let i = 0; i < 26; i += 1) rect(196 - i * 3, 8 + i, 6, 3, i < 8 ? "#ffd08a" : "#b8502a");
        disc(200, 9, 6, "#ffe9b0");
    } else if (key === "aliens") {
        for (const [x, y] of [[60, 20], [170, 30]]) {
            disc(x, y - 3, 6, "#9be8ff");
            rect(x - 18, y, 36, 4, "#7a6fb0");
            rect(x - 10, y + 4, 20, 2, "#4d4478");
            for (let i = 0; i < 40; i += 2) rect(x - i / 4, y + 6 + i, i / 2 + 1, 1, "rgba(160,240,220,.25)");
        }
    } else if (key === "heat") {
        disc(120, 28, 20, "#ffe7a0");
        disc(120, 28, 13, "#fff6d6");
    } else if (key === "sleep") {
        disc(188, 22, 13, "#dfe4ff");
        disc(182, 18, 11, top);
        for (const [x, y, s] of [[70, 40, 3], [84, 28, 4], [102, 14, 6]]) {
            rect(x, y, s * 2, 2, "#aab4ff");
            for (let i = 0; i < s * 2; i += 1) rect(x + s * 2 - i - 1, y + i, 2, 1, "#aab4ff");
            rect(x, y + s * 2, s * 2, 2, "#aab4ff");
        }
    }

    // Два ряда руин.
    for (const [base, color, tall] of [[80, "rgba(0,0,0,.42)", 34], [86, "rgba(0,0,0,.72)", 24]]) {
        for (let x = -4; x < WIDTH; x += 10 + Math.floor(random() * 8)) {
            const w = 9 + Math.floor(random() * 10);
            const h = 8 + Math.floor(random() * tall);
            rect(x, base - h, w, h, color);
            rect(x + 1, base - h - 3, 2 + Math.floor(random() * 4), 3, color);
            for (let i = 0; i < 4; i += 1) {
                if (random() < 0.25) rect(x + 2 + random() * (w - 4), base - h + 3 + random() * (h - 6), 2, 2, "#e0b45a");
            }
        }
    }

    if (key === "volcano") {
        for (let i = 0; i < 40; i += 1) rect(160 - i, 36 + i, i * 2 + 14, 1, "#140c0b");
        rect(160, 36, 14, 3, "#ff7a1e");
        for (let i = 0; i < 26; i += 1) rect(166 + Math.sin(i) * 3, 39 + i, 3, 2, "#ff5a10");
        for (let i = 0; i < 9; i += 1) disc(166 - i * 8, 30 - i * 3, 6 + i, "rgba(40,30,30,.75)");
    }

    rect(0, 84, WIDTH, HEIGHT - 84, ground);

    if (key === "flood") {
        for (let y = 76; y < HEIGHT; y += 4) {
            rect(0, y, WIDTH, 2, "#1d4b6c");
            for (let x = (y * 7) % 23; x < WIDTH; x += 23) rect(x + Math.sin(time + y) * 3, y, 7, 1, "#8ec4dd");
        }
    }
    if (key === "zombie" || key === "war") {
        for (let x = 18; x < WIDTH; x += 34) {
            const y = 86 + (x % 9);
            const color = "#07080a";
            disc(x, y - 13, 3, color);
            rect(x - 3, y - 10, 6, 9, color);
            rect(x - 3, y - 1, 2, 7, color);
            rect(x + 1, y - 1, 2, 7, color);
            if (key === "zombie") rect(x + 3, y - 9, 6, 2, color);
            else rect(x - 8, y - 7, 16, 2, color);
        }
        if (key === "war") for (const x of [40, 150, 205]) disc(x, 80 - ((time * 6 + x) % 5), 4, "#ff8a2a");
    }
    if (key === "machines") {
        for (const [x, y] of [[50, 30], [130, 18], [190, 42]]) {
            rect(x - 9, y, 18, 5, "#0a0d10");
            rect(x - 14, y - 2, 8, 1, "#9ab");
            rect(x + 6, y - 2, 8, 1, "#9ab");
            rect(x - 2, y + 1, 4, 3, "#ff3b30");
        }
    }
    if (key === "gas" || key === "virus") {
        const color = key === "gas" ? "rgba(170,200,40,.28)" : "rgba(120,220,140,.2)";
        for (let i = 0; i < 16; i += 1) disc((i * 47 + time * 4) % WIDTH, 66 + (i % 5) * 7, 9 + (i % 4) * 3, color);
    }

    // Вход в бункер и костёр рядом.
    rect(92, 70, 56, 28, "#3c3b37");
    rect(96, 66, 48, 4, "#55534c");
    rect(108, 76, 24, 22, "#14130f");
    for (let i = 0; i < 6; i += 1) rect(108 + i * 4, 72, 2, 4, "#e2b60f");
    disc(120, 87, 4, "#8a887c");

    const flame = 3 + Math.floor((Math.sin(time * 9) + Math.sin(time * 23)) + 2);
    disc(70, 99, 9, "rgba(255,150,40,.22)");
    rect(64, 101, 13, 2, "#3a2414");
    rect(67, 101 - flame, 7, flame, "#ff7a1a");
    rect(69, 101 - flame - 2, 3, flame, "#ffd35a");

    // Осадки и пепел.
    for (let i = 0; i < 70; i += 1) {
        const x = (random() * WIDTH + time * 6) % WIDTH;
        const y = (random() * HEIGHT + time * 11) % HEIGHT;
        rect(x, y, 1, key === "flood" ? 4 : 1, "rgba(235,230,215,.45)");
    }
}

/** Холст с картиной катастрофы; animated — медленно шевелится, пока виден. */
export function cover(key, animated = false) {
    const canvas = document.createElement("canvas");
    canvas.className = "bunker-cover";
    canvas.width = WIDTH;
    canvas.height = HEIGHT;
    canvas.setAttribute("aria-hidden", "true");
    const pen = canvas.getContext("2d");
    scene(pen, key, 0);

    if (animated && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        const start = performance.now();
        // Восемь кадров в секунду — живо и почти не тратит батарею.
        const timer = setInterval(() => {
            if (!canvas.isConnected) clearInterval(timer);
            else if (!document.hidden && canvas.offsetParent) scene(pen, key, (performance.now() - start) / 1000);
        }, 125);
    }

    return canvas;
}
