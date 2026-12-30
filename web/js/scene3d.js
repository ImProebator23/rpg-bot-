"use strict";

/**
 * Объёмный фон: вращающееся звёздное кольцо на canvas, без библиотек.
 * Выключается в профиле и сам не запускается при «уменьшить движение».
 */

import { depthOn, toggleDepth } from "./depth.js";

const POINTS = 170;
const FRAME_MS = 40;

let canvas = null;
let frame = 0;
let previous = 0;
let angle = 0;
let points = [];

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
    const accent = getComputedStyle(document.documentElement)
        .getPropertyValue("--accent").trim() || "#a78bfa";

    drawFloor(context, width, height, accent);
    context.fillStyle = accent;

    const size = Math.max(width, height) * 0.55;
    const sin = Math.sin(angle);
    const cos = Math.cos(angle);

    for (const [x, y, z] of points) {
        const turnedX = x * cos - z * sin;
        const depth = x * sin + z * cos + 2.1;
        const tilted = y + (depth - 2.1) * 0.28;
        const scale = size / depth;
        const px = width / 2 + turnedX * scale;
        const py = height / 2 + tilted * scale;
        const radius = Math.max(0.6, 3.2 / depth);
        const alpha = Math.max(0.15, 1.6 - depth * 0.5);

        // Мягкое свечение вокруг каждой искры.
        context.globalAlpha = alpha * 0.18;
        context.beginPath();
        context.arc(px, py, radius * 3.5, 0, Math.PI * 2);
        context.fill();
        context.globalAlpha = alpha;
        context.beginPath();
        context.arc(px, py, radius, 0, Math.PI * 2);
        context.fill();
    }

    context.globalAlpha = 1;
}

/** Сетка пола, уходящая к горизонту и плывущая навстречу. */
function drawFloor(context, width, height, color) {
    const horizon = height * 0.68;
    const deep = height - horizon;
    const move = (angle * 6) % 1;

    context.strokeStyle = color;
    context.lineWidth = 1;

    for (let i = 0; i < 12; i += 1) {
        const near = (i + move) / 12;
        context.globalAlpha = near * 0.3;
        context.beginPath();
        context.moveTo(0, horizon + deep * near * near);
        context.lineTo(width, horizon + deep * near * near);
        context.stroke();
    }

    context.globalAlpha = 0.12;
    context.beginPath();
    for (let i = -9; i <= 9; i += 1) {
        context.moveTo(width / 2 + i * width * 0.025, horizon);
        context.lineTo(width / 2 + i * width * 0.17, height);
    }
    context.stroke();
}

function stop() {
    window.cancelAnimationFrame(frame);
    frame = 0;
}

function apply() {
    const on = depthOn() && !calm();

    document.documentElement.dataset.depth = depthOn() ? "on" : "off";
    if (canvas) canvas.hidden = !on;
    stop();
    if (on && !document.hidden) frame = window.requestAnimationFrame(draw);
}

function label(button) {
    if (button) button.textContent = depthOn() ? "включены" : "выключены";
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
    document.getElementById("profile-3d")?.addEventListener("click", toggleDepth);
    window.addEventListener("rpg:depth", () => {
        label(state);
        apply();
    });
    // Настройку могли поменять на странице, открытой поверх игры.
    window.addEventListener("storage", () => {
        label(state);
        apply();
    });
}
