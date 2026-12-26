"use strict";

/**
 * Объёмный фон: вращающееся звёздное кольцо на canvas, без библиотек.
 * Выключается в профиле и сам не запускается при «уменьшить движение».
 */

const KEY = "path_rpg_v4_3d";
const POINTS = 170;
const FRAME_MS = 40;

let canvas = null;
let frame = 0;
let previous = 0;
let angle = 0;
let points = [];

function enabled() {
    try {
        return localStorage.getItem(KEY) !== "off";
    } catch {
        return true;
    }
}

function calm() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function seed() {
    points = Array.from({ length: POINTS }, (_, index) => {
        const turn = index * 2.399963;
        const radius = 0.55 + (index % 7) * 0.09;

        return [Math.cos(turn) * radius, ((index % 23) / 23 - 0.5) * 0.9, Math.sin(turn) * radius];
    });
}

function draw(time) {
    frame = window.requestAnimationFrame(draw);
    if (time - previous < FRAME_MS) return;
    previous = time;
    angle += 0.004;

    const context = canvas.getContext("2d");
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;

    if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
    }

    context.clearRect(0, 0, width, height);
    context.fillStyle = getComputedStyle(document.documentElement)
        .getPropertyValue("--accent").trim() || "#a78bfa";

    const size = Math.max(width, height) * 0.55;
    const sin = Math.sin(angle);
    const cos = Math.cos(angle);

    for (const [x, y, z] of points) {
        const turnedX = x * cos - z * sin;
        const depth = x * sin + z * cos + 2.1;
        const tilted = y + (depth - 2.1) * 0.28;
        const scale = size / depth;

        context.globalAlpha = Math.max(0.15, 1.6 - depth * 0.5);
        context.beginPath();
        context.arc(width / 2 + turnedX * scale, height / 2 + tilted * scale,
            Math.max(0.6, 3.2 / depth), 0, Math.PI * 2);
        context.fill();
    }
}

function stop() {
    window.cancelAnimationFrame(frame);
    frame = 0;
}

function apply() {
    const on = enabled() && !calm();

    document.documentElement.dataset.depth = enabled() ? "on" : "off";
    if (canvas) canvas.hidden = !on;
    stop();
    if (on && !document.hidden) frame = window.requestAnimationFrame(draw);
}

function label(button) {
    if (button) button.textContent = enabled() ? "включены" : "выключены";
}

export function initializeScene() {
    canvas = document.createElement("canvas");
    canvas.className = "scene3d";
    canvas.setAttribute("aria-hidden", "true");
    document.body.append(canvas);
    seed();
    apply();

    document.addEventListener("visibilitychange", apply);

    const state = document.getElementById("profile-3d-state");
    label(state);
    document.getElementById("profile-3d")?.addEventListener("click", () => {
        try {
            localStorage.setItem(KEY, enabled() ? "off" : "on");
        } catch {
            // Настройка не сохранится, но страница продолжит работать.
        }
        label(state);
        apply();
    });
}
