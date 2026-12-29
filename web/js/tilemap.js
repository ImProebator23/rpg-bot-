"use strict";

/**
 * Настоящая карта из плиток OpenStreetMap: сдвиг, масштаб, нажатие и свои метки.
 * Плитки берутся только для видимой части.
 */

import { el } from "./ui.js";

const TILES = "https://tile.openstreetmap.org";
export const MAX_ZOOM = 19;
const tiles = new Map();

const worldSize = (zoom) => 256 * 2 ** zoom;

function toWorld(lon, lat, zoom) {
    const size = worldSize(zoom);
    const sin = Math.sin(Math.max(-85, Math.min(85, lat)) * Math.PI / 180);
    return [(lon + 180) / 360 * size, (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * size];
}

function fromWorld(x, y, zoom) {
    const size = worldSize(zoom);
    return [((x / size * 360) % 360 + 360) % 360 - 180,
        Math.atan(Math.sinh(Math.PI * (1 - 2 * y / size))) * 180 / Math.PI];
}

/** Подпись об источнике карты: без неё плитки использовать нельзя. */
export function credit() {
    const link = el("a", "city-credit", "© участники OpenStreetMap");
    link.href = "https://www.openstreetmap.org/copyright";
    link.target = "_blank";
    link.rel = "noopener";
    link.dataset.noDot = "";
    return link;
}

/**
 * camera — {lon, lat, zoom}, его можно менять снаружи и звать draw().
 * onTap(x, y) — короткое нажатие, onSettle() — карту отпустили,
 * overlay(pen, screenAt) — метки поверх плиток.
 */
export function createTileMap(canvas, { camera, onTap, onSettle, overlay }) {
    const points = new Map();
    let moved = 0;
    let spread = 0;

    function pointAt(x, y) {
        const [cx, cy] = toWorld(camera.lon, camera.lat, camera.zoom);
        return fromWorld(cx + x - canvas.clientWidth / 2, cy + y - canvas.clientHeight / 2, camera.zoom);
    }

    function screenAt(lon, lat) {
        const [cx, cy] = toWorld(camera.lon, camera.lat, camera.zoom);
        const [x, y] = toWorld(lon, lat, camera.zoom);
        return [x - cx + canvas.clientWidth / 2, y - cy + canvas.clientHeight / 2];
    }

    function tile(z, x, y) {
        const key = `${z}/${x}/${y}`;
        let image = tiles.get(key);

        if (!image) {
            image = new Image();
            image.referrerPolicy = "origin";
            image.onerror = () => setTimeout(() => tiles.delete(key), 5000);
            image.src = `${TILES}/${key}.png`;
            tiles.set(key, image);
            if (tiles.size > 300) tiles.delete(tiles.keys().next().value);
        }

        if (!image.complete) image.addEventListener("load", draw, { once: true });
        return image;
    }

    function draw() {
        const width = canvas.clientWidth;
        const height = canvas.clientHeight;
        if (!width || !height) return;
        const ratio = window.devicePixelRatio || 1;
        canvas.width = width * ratio;
        canvas.height = height * ratio;
        const pen = canvas.getContext("2d");
        pen.scale(ratio, ratio);
        pen.fillStyle = "#aad3df";
        pen.fillRect(0, 0, width, height);

        const z = Math.max(0, Math.min(MAX_ZOOM, Math.round(camera.zoom)));
        const size = 256 * 2 ** (camera.zoom - z);
        const [cx, cy] = toWorld(camera.lon, camera.lat, camera.zoom);
        const left = cx - width / 2;
        const top = cy - height / 2;
        const count = 2 ** z;

        for (let x = Math.floor(left / size); x * size < left + width; x += 1) {
            for (let y = Math.floor(top / size); y * size < top + height; y += 1) {
                if (y < 0 || y >= count) continue;
                const image = tile(z, ((x % count) + count) % count, y);
                if (image.complete && image.naturalWidth) {
                    pen.drawImage(image, x * size - left, y * size - top, size + 0.5, size + 0.5);
                }
            }
        }

        overlay?.(pen, screenAt, width, height);
    }

    function zoomBy(step, x = canvas.clientWidth / 2, y = canvas.clientHeight / 2) {
        const [lon, lat] = pointAt(x, y);
        camera.zoom = Math.max(2, Math.min(MAX_ZOOM, camera.zoom + step));
        // Точка под пальцем остаётся на месте.
        const [px, py] = toWorld(lon, lat, camera.zoom);
        [camera.lon, camera.lat] = fromWorld(px - x + canvas.clientWidth / 2,
            py - y + canvas.clientHeight / 2, camera.zoom);
        draw();
    }

    canvas.addEventListener("pointerdown", (event) => {
        canvas.setPointerCapture(event.pointerId);
        points.set(event.pointerId, [event.offsetX, event.offsetY]);
        if (points.size === 1) moved = 0;
        spread = 0;
    });
    canvas.addEventListener("pointermove", (event) => {
        const before = points.get(event.pointerId);
        if (!before) return;
        points.set(event.pointerId, [event.offsetX, event.offsetY]);

        if (points.size > 1) {
            const [a, b] = [...points.values()];
            const now = Math.hypot(a[0] - b[0], a[1] - b[1]);
            if (spread && now) zoomBy(Math.log2(now / spread), (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
            spread = now;
            moved = 99;
            return;
        }

        const dx = event.offsetX - before[0];
        const dy = event.offsetY - before[1];
        moved += Math.abs(dx) + Math.abs(dy);
        const [cx, cy] = toWorld(camera.lon, camera.lat, camera.zoom);
        [camera.lon, camera.lat] = fromWorld(cx - dx, cy - dy, camera.zoom);
        draw();
    });

    const up = (event) => {
        if (!points.delete(event.pointerId) || points.size) return;
        if (event.type === "pointerup" && moved < 8) onTap?.(event.offsetX, event.offsetY);
        else onSettle?.();
        spread = 0;
    };
    canvas.addEventListener("pointerup", up);
    canvas.addEventListener("pointercancel", up);
    canvas.addEventListener("wheel", (event) => {
        event.preventDefault();
        zoomBy(event.deltaY < 0 ? 0.5 : -0.5, event.offsetX, event.offsetY);
        onSettle?.();
    }, { passive: false });

    return { draw, zoomBy, pointAt, screenAt };
}
