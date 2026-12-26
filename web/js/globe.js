"use strict";

/**
 * Карта мира на canvas без библиотек: объёмный глобус, а при выключенном
 * 3D — плоская карта. Перетаскивание, масштаб, выбор страны.
 */

import { depthOn } from "./depth.js";

const RAD = Math.PI / 180;
const PALETTE = ["#c98a5e", "#7aa36b", "#6f86b8", "#b7a44e", "#9b72a8", "#5f9e9e",
    "#c06c78", "#8f9b57", "#7d8fc4", "#b98ab0"];

export async function loadWorld() {
    const response = await fetch("./world.json");
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
}

function inside(rings, lon, lat) {
    const x = lon * 10;
    const y = lat * 10;
    let hit = false;

    for (const ring of rings) {
        for (let i = 0, j = ring.length - 2; i < ring.length; j = i, i += 2) {
            if ((ring[i + 1] > y) !== (ring[j + 1] > y) &&
                x < (ring[j] - ring[i]) * (y - ring[i + 1]) / (ring[j + 1] - ring[i + 1]) + ring[i]) {
                hit = !hit;
            }
        }
    }

    return hit;
}

export function countryAt(world, lon, lat) {
    return world.countries.find((country) => inside(country.rings, lon, lat)) || null;
}

export function createGlobe(canvas, world, { onPick = null, spin = false } = {}) {
    const context = canvas.getContext("2d");
    const view = { lon: 40, lat: 30, zoom: 1 };
    const pointers = new Map();
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let layer = "countries";
    let selected = null;
    let width = 0;
    let height = 0;
    let frame = 0;
    let previous = 0;
    let moved = 0;
    let idle = true;

    const radius = () => Math.min(width, height) * 0.46 * view.zoom;
    const flatScale = () => Math.max(width / 360, height / 180) * view.zoom;

    // Точка карты на экране: [x, y, видна ли].
    function project(lon, lat) {
        if (!depthOn()) {
            const scale = flatScale();
            const shift = ((lon - view.lon + 540) % 360) - 180;
            return [width / 2 + shift * scale, height / 2 - (lat - view.lat) * scale, true];
        }

        const r = radius();
        const phi = lat * RAD;
        const phi0 = view.lat * RAD;
        const delta = (lon - view.lon) * RAD;
        const front = Math.sin(phi0) * Math.sin(phi) + Math.cos(phi0) * Math.cos(phi) * Math.cos(delta);
        let x = r * Math.cos(phi) * Math.sin(delta);
        let y = r * (Math.cos(phi0) * Math.sin(phi) - Math.sin(phi0) * Math.cos(phi) * Math.cos(delta));

        if (front < 0) {
            // Обратная сторона прижимается к краю шара.
            const length = Math.hypot(x, y) || 1;
            x *= r / length;
            y *= r / length;
        }

        return [width / 2 + x, height / 2 - y, front >= 0];
    }

    function unproject(px, py) {
        if (!depthOn()) {
            const scale = flatScale();
            const lon = view.lon + (px - width / 2) / scale;
            const lat = view.lat - (py - height / 2) / scale;
            return [((lon + 540) % 360) - 180, lat];
        }

        const r = radius();
        const x = px - width / 2;
        const y = height / 2 - py;
        const rho = Math.hypot(x, y);
        if (rho > r) return null;
        if (rho === 0) return [view.lon, view.lat];

        const angle = Math.asin(rho / r);
        const phi0 = view.lat * RAD;
        const lat = Math.asin(Math.cos(angle) * Math.sin(phi0) +
            y * Math.sin(angle) * Math.cos(phi0) / rho);
        const lon = view.lon * RAD + Math.atan2(x * Math.sin(angle),
            rho * Math.cos(angle) * Math.cos(phi0) - y * Math.sin(angle) * Math.sin(phi0));

        return [((lon / RAD + 540) % 360) - 180, lat / RAD];
    }

    function color(country, index) {
        if (layer === "countries") return PALETTE[index % PALETTE.length];

        const value = layer === "people" ? country.people : country.gdp;
        const top = layer === "people" ? 9.2 : 7.4;
        const low = layer === "people" ? 5 : 3;
        const share = Math.max(0, Math.min(1, (Math.log10(value + 1) - low) / (top - low)));

        return `hsl(${210 - share * 190}, 62%, ${30 + share * 28}%)`;
    }

    function drawRing(ring) {
        const flat = !depthOn();
        let visible = false;
        let last = null;

        context.beginPath();

        for (let i = 0; i < ring.length; i += 2) {
            const [x, y, front] = project(ring[i] / 10, ring[i + 1] / 10);
            visible = visible || front;
            // На плоской карте контур не тянется через весь экран.
            if (last === null || (flat && Math.abs(x - last) > flatScale() * 180)) context.moveTo(x, y);
            else context.lineTo(x, y);
            last = x;
        }

        if (!visible) return;
        context.closePath();
        context.fill();
        context.stroke();
    }

    function draw() {
        width = canvas.clientWidth;
        height = canvas.clientHeight;
        if (!width || !height) return;

        const ratio = Math.min(2, window.devicePixelRatio || 1);

        if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
            canvas.width = Math.round(width * ratio);
            canvas.height = Math.round(height * ratio);
        }

        context.setTransform(ratio, 0, 0, ratio, 0, 0);
        context.clearRect(0, 0, width, height);

        const ball = depthOn();
        const r = radius();

        if (ball) {
            const halo = context.createRadialGradient(width / 2, height / 2, r * 0.96,
                width / 2, height / 2, r * 1.14);
            halo.addColorStop(0, "rgba(110, 170, 255, .45)");
            halo.addColorStop(1, "rgba(110, 170, 255, 0)");
            context.fillStyle = halo;
            context.beginPath();
            context.arc(width / 2, height / 2, r * 1.14, 0, Math.PI * 2);
            context.fill();
            context.save();
            context.beginPath();
            context.arc(width / 2, height / 2, r, 0, Math.PI * 2);
            context.clip();
        }

        context.fillStyle = "#10243d";
        context.fillRect(0, 0, width, height);
        context.lineWidth = 0.7;

        world.countries.forEach((country, index) => {
            context.fillStyle = country === selected ? "#f4e3a1" : color(country, index);
            context.strokeStyle = country === selected ? "#ffffff" : "rgba(8, 14, 26, .75)";
            country.rings.forEach(drawRing);
        });

        context.textAlign = "center";
        const near = ball ? r / 260 : flatScale() / 3;

        for (const [name, lon, lat, capital] of world.cities) {
            if (!capital && near < 1.6) continue;
            const [x, y, front] = project(lon, lat);
            if (!front) continue;
            context.fillStyle = "rgba(255, 196, 92, .28)";
            context.beginPath();
            context.arc(x, y, 4, 0, Math.PI * 2);
            context.fill();
            context.fillStyle = "#ffd27a";
            context.fillRect(x - 1, y - 1, 2, 2);

            if (capital && near > 1.8) {
                context.font = "11px system-ui, sans-serif";
                context.fillStyle = "rgba(255, 255, 255, .85)";
                context.fillText(name, x, y - 6);
            }
        }

        context.fillStyle = "#ffffff";
        context.strokeStyle = "rgba(0, 0, 0, .65)";
        context.lineWidth = 3;

        for (const country of world.countries) {
            const big = country.rings.reduce((sum, ring) => sum + ring.length, 0);
            if (country !== selected && big * near < 90) continue;
            const [x, y, front] = project(country.label[0], country.label[1]);
            if (!front) continue;
            context.font = `600 ${Math.min(16, 9 + near * 2)}px system-ui, sans-serif`;
            context.strokeText(country.name, x, y);
            context.fillText(country.name, x, y);
        }

        if (ball) {
            const shade = context.createRadialGradient(width / 2 - r * 0.45, height / 2 - r * 0.45,
                r * 0.15, width / 2, height / 2, r);
            shade.addColorStop(0, "rgba(255, 255, 255, .14)");
            shade.addColorStop(0.6, "rgba(0, 0, 0, 0)");
            shade.addColorStop(1, "rgba(0, 0, 10, .62)");
            context.fillStyle = shade;
            context.fillRect(0, 0, width, height);
            context.restore();
        }
    }

    function tick(time) {
        frame = window.requestAnimationFrame(tick);
        if (time - previous < 50) return;
        previous = time;
        view.lon = ((view.lon + 0.35 + 540) % 360) - 180;
        draw();
    }

    function motion() {
        window.cancelAnimationFrame(frame);
        frame = 0;

        if (spin && idle && !calm && depthOn() && !document.hidden) {
            frame = window.requestAnimationFrame(tick);
        }
    }

    function redraw() {
        draw();
        motion();
    }

    function zoom(factor) {
        view.zoom = Math.max(0.6, Math.min(12, view.zoom * factor));
        draw();
    }

    function drag(dx, dy) {
        const step = depthOn() ? 57 / radius() : 1 / flatScale();
        view.lon = ((view.lon - dx * step + 540) % 360) - 180;
        view.lat = Math.max(-80, Math.min(80, view.lat + dy * step));
        draw();
    }

    canvas.style.touchAction = "none";

    canvas.addEventListener("pointerdown", (event) => {
        canvas.setPointerCapture?.(event.pointerId);
        pointers.set(event.pointerId, [event.clientX, event.clientY]);
        moved = 0;
        idle = false;
        motion();
    });

    canvas.addEventListener("pointermove", (event) => {
        const before = pointers.get(event.pointerId);
        if (!before) return;

        const others = [...pointers.entries()].filter(([id]) => id !== event.pointerId);
        pointers.set(event.pointerId, [event.clientX, event.clientY]);

        if (others.length) {
            // Два пальца — масштаб.
            const [ox, oy] = others[0][1];
            const was = Math.hypot(before[0] - ox, before[1] - oy);
            const now = Math.hypot(event.clientX - ox, event.clientY - oy);
            moved += 10;
            if (was > 0) zoom(now / was);
            return;
        }

        const dx = event.clientX - before[0];
        const dy = event.clientY - before[1];
        moved += Math.abs(dx) + Math.abs(dy);
        drag(dx, dy);
    });

    const release = (event) => {
        const held = pointers.delete(event.pointerId);
        if (!held || pointers.size || event.type !== "pointerup" || moved > 8 || !onPick) return;

        const box = canvas.getBoundingClientRect();
        const point = unproject(event.clientX - box.left, event.clientY - box.top);
        selected = point ? countryAt(world, point[0], point[1]) : null;
        draw();
        onPick(selected);
    };

    canvas.addEventListener("pointerup", release);
    canvas.addEventListener("pointercancel", release);
    canvas.addEventListener("wheel", (event) => {
        event.preventDefault();
        idle = false;
        motion();
        zoom(event.deltaY < 0 ? 1.15 : 1 / 1.15);
    }, { passive: false });

    window.addEventListener("resize", redraw);
    window.addEventListener("rpg:depth", redraw);
    document.addEventListener("visibilitychange", motion);
    redraw();

    return {
        redraw,
        zoom,
        setLayer(value) {
            layer = value;
            draw();
        },
        focus(country) {
            selected = country;
            idle = false;
            if (country) {
                view.lon = country.label[0];
                view.lat = Math.max(-80, Math.min(80, country.label[1]));
                view.zoom = Math.max(view.zoom, 1.6);
            }
            redraw();
        },
        stop() {
            spin = false;
            motion();
        },
        start() {
            spin = true;
            idle = true;
            redraw();
        }
    };
}
