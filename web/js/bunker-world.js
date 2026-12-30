"use strict";

/**
 * «Бункер» глазами игрока: ходьба, осмотр и действия в трёх видах.
 * 3D — от первого лица, 2D — сверху, 1D — сбоку (только влево и вправо).
 */

import { buildPerson, buildStatic, buildThing, createScene, hex, Mesh, project, viewMatrix } from "./bunker3d.js";
import { el } from "./ui.js";

const SPEED = 4;
const RADIUS = 0.28;
const REACH = 2.2;
const REACH_1D = 1.6;
const HOLD = 1200;          // сколько «чинить» за один подход, мс
const COLORS = ["#c0392b", "#2980b9", "#27ae60", "#8e44ad", "#d35400", "#16a085", "#c2185b", "#7f8c8d",
    "#f39c12", "#2c3e50", "#6d4c41", "#00897b", "#5c6bc0", "#9e9d24", "#ad1457", "#0277bd"];
const VERBS = {
    system: "Чинить", locker: "Костюм", airlock: "Выйти наружу", hatch: "Вернуться в бункер", loot: "Обыскать",
    garden: "Собрать урожай", tap: "Набрать воды", medicine: "Сделать лекарства", cook: "Приготовить",
    eat: "Поесть", sleep: "Поспать", look: "Посмотреться", play: "Сыграть", train: "Тренироваться",
    read: "Почитать", camera: "Посмотреть наружу", tools: "Покопаться", guard: "Проверить посты"
};

const clamp = (value, low, high) => Math.max(low, Math.min(high, value));

/** onUse(id, x, y) — действие с предметом уходит на сервер. */
export function createWorld(container, { map, view, onUse }) {
    const canvas = el("canvas", "bunker-canvas");
    const overlay = el("canvas", "bunker-overlay");
    const prompt = el("button", "bunker-act");
    const stick = el("div", "bunker-stick");
    const knob = el("i");
    const jumpButton = el("button", "bunker-jump", "⤒");
    prompt.type = "button";
    prompt.hidden = true;
    prompt.dataset.noDot = "";
    jumpButton.type = "button";
    jumpButton.setAttribute("aria-label", "Подпрыгнуть");
    stick.append(knob);
    container.replaceChildren(canvas, overlay, stick, jumpButton, prompt);

    const scene = view === "3d" ? createScene(canvas) : null;
    const flat = view === "3d" && !scene ? "2d" : view;
    const still = scene ? buildStatic(map) : null;
    canvas.hidden = !scene;
    jumpButton.hidden = flat === "2d";

    const me = { x: 3, y: 7.5, yaw: -Math.PI / 2, pitch: 0, walk: 0, lift: 0, fall: 0 };
    const keys = new Set();
    const others = new Map();
    const stickMove = [0, 0];
    const pan = [0, 0];
    let state = null;
    let names = [];
    let zone = "";
    let target = null;
    let holding = 0;
    let frame = 0;
    let last = performance.now();
    let matrix = null;
    let scale = 30;

    // --------------------------------------------------------
    // Где можно стоять
    // --------------------------------------------------------

    function blocked(x, y) {
        if (me.zone === "out") {
            return x < 0.5 || x > map.width - 0.5 || y < map.surface[0] + 0.5 || y > map.surface[1] - 0.5;
        }

        return map.walls.some(([wx, wy, w, h]) =>
            x + RADIUS > wx && x - RADIUS < wx + w && y + RADIUS > wy && y - RADIUS < wy + h);
    }

    function move(dx, dy) {
        if (flat === "1d") {
            me.x = clamp(me.x + dx, 0.5, map.width - 0.5);
            return;
        }

        if (!blocked(me.x + dx, me.y)) me.x += dx;
        if (!blocked(me.x, me.y + dy)) me.y += dy;
    }

    /** Видно ли точку: стены закрывают подписи. */
    function visible(x, y) {
        if (me.zone === "out") return true;
        const length = Math.hypot(x - me.x, y - me.y);
        const steps = Math.ceil(length / 0.25);

        for (let i = 1; i < steps; i += 1) {
            const px = me.x + (x - me.x) * i / steps;
            const py = me.y + (y - me.y) * i / steps;
            if (map.walls.some(([wx, wy, w, h]) => px > wx && px < wx + w && py > wy && py < wy + h)) return false;
        }

        return true;
    }

    function place(nextZone) {
        me.zone = nextZone;
        pan[0] = 0;
        pan[1] = 0;

        if (nextZone === "out") {
            Object.assign(me, { x: 5, y: 28, yaw: 0 });
        } else if (zone === "out") {
            Object.assign(me, { x: 4.5, y: flat === "1d" ? 7.5 : 5, yaw: Math.PI / 2 });
        } else {
            Object.assign(me, { x: 2.5 + state.you * 1.3, y: 7.5, yaw: -Math.PI / 2 });
        }

        zone = nextZone;
    }

    // --------------------------------------------------------
    // Что под рукой
    // --------------------------------------------------------

    function nearest() {
        let best = null;
        let score = Infinity;

        for (const thing of map.things) {
            if (thing.zone !== me.zone) continue;
            const dx = thing.x - me.x;
            const dy = thing.y - me.y;
            const length = flat === "1d" ? Math.abs(dx) : Math.hypot(dx, dy);
            if (length > (flat === "1d" ? REACH_1D : REACH)) continue;

            // В 3D важнее то, на что смотришь.
            const turn = scene ? Math.abs(Math.atan2(Math.sin(Math.atan2(dy, dx) - me.yaw),
                Math.cos(Math.atan2(dy, dx) - me.yaw))) : 0;
            const value = length + turn * 0.8;

            if (value < score) {
                best = thing;
                score = value;
            }
        }

        return best;
    }

    function label(thing) {
        const system = state?.world.systems[thing.id];
        if (thing.kind === "system") {
            return system.state < 100 ? `🔧 Чинить: ${thing.title} (${system.state}%)` : `${thing.icon} ${thing.title}: исправно`;
        }
        if (thing.kind === "locker") return state.world.gear ? "🧥 Снять костюм" : `🧥 Надеть костюм (${state.world.suits})`;
        return `${thing.icon} ${VERBS[thing.kind]}`;
    }

    function use() {
        if (!target || holding) return;
        const thing = target;
        const send = () => onUse(thing.id, me.x, me.y);
        const repairing = thing.kind === "system" && state.world.systems[thing.id].state < 100;

        if (!repairing) {
            send();
            return;
        }

        holding = performance.now();
        prompt.classList.add("is-busy");
        setTimeout(() => {
            holding = 0;
            prompt.classList.remove("is-busy");
            if (container.isConnected && target?.id === thing.id) send();
        }, HOLD);
    }

    function jump() {
        if (!me.lift) me.fall = 3.6;
    }

    // --------------------------------------------------------
    // Ввод
    // --------------------------------------------------------

    const typing = () => /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName);

    function down(event) {
        if (typing() || !container.offsetParent) return;
        if (event.code === "KeyE" || event.code === "Enter") use();
        else if (event.code === "Space") jump();
        else if (/^(Key[WASDQ]|Arrow)/.test(event.code)) keys.add(event.code);
        else return;
        event.preventDefault();
    }

    const up = (event) => keys.delete(event.code);
    const drop = () => keys.clear();
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", drop);
    prompt.addEventListener("click", use);
    jumpButton.addEventListener("click", jump);

    let drag = null;
    overlay.addEventListener("pointerdown", (event) => {
        overlay.setPointerCapture(event.pointerId);
        drag = [event.pointerId, event.clientX, event.clientY];
    });
    overlay.addEventListener("pointermove", (event) => {
        if (drag?.[0] !== event.pointerId) return;
        const dx = event.clientX - drag[1];
        const dy = event.clientY - drag[2];
        drag = [event.pointerId, event.clientX, event.clientY];

        if (scene) {
            me.yaw += dx * 0.006;
            me.pitch = clamp(me.pitch - dy * 0.005, -1.45, 1.45);
        } else {
            // В плоских видах потянув карту, можно заглянуть куда угодно.
            pan[0] = clamp(pan[0] - dx / scale, -map.width, map.width);
            pan[1] = flat === "1d" ? 0 : clamp(pan[1] - dy / scale, -20, 20);
        }
    });
    const release = () => { drag = null; };
    overlay.addEventListener("pointerup", release);
    overlay.addEventListener("pointercancel", release);

    let finger = null;
    const steer = (event) => {
        const box = stick.getBoundingClientRect();
        let x = (event.clientX - box.left - box.width / 2) / (box.width / 2);
        let y = (event.clientY - box.top - box.height / 2) / (box.height / 2);
        const length = Math.hypot(x, y);
        if (length > 1) {
            x /= length;
            y /= length;
        }
        stickMove[0] = x;
        stickMove[1] = y;
        knob.style.transform = `translate(${x * 32}px, ${y * 32}px)`;
    };
    stick.addEventListener("pointerdown", (event) => {
        stick.setPointerCapture(event.pointerId);
        finger = event.pointerId;
        steer(event);
    });
    stick.addEventListener("pointermove", (event) => {
        if (finger === event.pointerId) steer(event);
    });
    const rest = () => {
        finger = null;
        stickMove[0] = 0;
        stickMove[1] = 0;
        knob.style.transform = "";
    };
    stick.addEventListener("pointerup", rest);
    stick.addEventListener("pointercancel", rest);

    function walk(seconds) {
        const held = (...codes) => (codes.some((code) => keys.has(code)) ? 1 : 0);
        let ahead = held("KeyW", "ArrowUp") - held("KeyS", "ArrowDown") - stickMove[1];
        let side = held("KeyD") - held("KeyA") + stickMove[0];

        if (scene) {
            me.yaw += (held("ArrowRight") - held("ArrowLeft", "KeyQ")) * seconds * 2.2;
        } else {
            side += held("ArrowRight") - held("ArrowLeft");
        }

        const length = Math.hypot(ahead, side);
        if (length < 0.05) return;
        if (length > 1) {
            ahead /= length;
            side /= length;
        }

        let dx;
        let dy;

        if (scene) {
            dx = Math.cos(me.yaw) * ahead - Math.sin(me.yaw) * side;
            dy = Math.sin(me.yaw) * ahead + Math.cos(me.yaw) * side;
        } else {
            dx = side;
            dy = flat === "1d" ? 0 : -ahead;
            if (dx || dy) me.yaw = Math.atan2(dy, dx);
            pan[0] = 0;
            pan[1] = 0;
        }

        move(dx * SPEED * seconds, dy * SPEED * seconds);
        me.walk += seconds * 10;
    }

    // --------------------------------------------------------
    // Рисование
    // --------------------------------------------------------

    function text(pen, value, x, y, size = 13, color = "#fff") {
        pen.font = `600 ${size}px sans-serif`;
        pen.textAlign = "center";
        pen.lineWidth = 3;
        pen.lineJoin = "round";
        pen.strokeStyle = "rgba(0,0,0,.75)";
        pen.strokeText(value, x, y);
        pen.fillStyle = color;
        pen.fillText(value, x, y);
    }

    const broken = (thing) => thing.kind === "system" && state.world.systems[thing.id].state < 100;
    const dark = () => me.zone === "in" && state.world.systems.generator.state < 100;

    function draw3d(pen, width, height) {
        const blink = 0.4 + 0.6 * Math.abs(Math.sin(performance.now() / 260));
        const moving = new Mesh();

        for (const thing of map.things) {
            if (thing.zone !== me.zone) continue;
            const system = state.world.systems[thing.id];
            buildThing(moving, thing, thing.kind === "system" ? system.state : null, blink);
            if (broken(thing)) moving.box(thing.x, 2.25, thing.y, 0.18, 0.18, 0.18, [blink, 0.1, 0.05], performance.now() / 300, 1);
        }

        for (const other of others.values()) {
            if (other.zone !== me.zone) continue;
            buildPerson(moving, other.x, other.y, other.yaw, COLORS[other.seat % 16],
                { gear: other.gear, out: other.out, walk: other.walk });
        }

        const eye = [me.x, 1.6 + me.lift, me.y];
        matrix = viewMatrix(eye, me.yaw, me.pitch, canvas.clientWidth / Math.max(1, canvas.clientHeight));
        const outside = me.zone === "out";
        scene.render(matrix, {
            light: dark() ? 0.45 : 1,
            fog: outside ? [0.55, 0.45, 0.38] : [0.05, 0.055, 0.07],
            depth: outside ? 70 : dark() ? 14 : 34
        }, [[me.zone, still[me.zone]], ["moving", moving]]);

        for (const thing of map.things) {
            const far = Math.hypot(thing.x - me.x, thing.y - me.y);
            if (thing.zone !== me.zone || far > (outside ? 40 : 7) || !visible(thing.x, thing.y)) continue;
            const spot = project(matrix, [thing.x, 2.05, thing.y], width, height);
            if (spot) text(pen, `${broken(thing) ? "⚠ " : ""}${thing.icon} ${thing.title}`, spot[0], spot[1], 13, broken(thing) ? "#ff8a80" : "#fff");
        }

        for (const other of others.values()) {
            if (other.zone !== me.zone || !visible(other.x, other.y)) continue;
            const spot = project(matrix, [other.x, 2, other.y], width, height);
            if (spot) text(pen, `${other.voice ? "🎤 " : ""}${names[other.seat] || ""}`, spot[0], spot[1], 13, "#ffe9a6");
        }

        // Прицел.
        pen.fillStyle = "rgba(255,255,255,.7)";
        pen.fillRect(width / 2 - 1.5, height / 2 - 1.5, 3, 3);
    }

    function person2d(pen, other, x, y, color) {
        pen.beginPath();
        pen.arc(x, y, scale * 0.34, 0, 2 * Math.PI);
        pen.fillStyle = other.gear ? "#d8c122" : color;
        pen.fill();
        pen.lineWidth = 2;
        pen.strokeStyle = "#fff";
        pen.stroke();
        pen.beginPath();
        pen.moveTo(x, y);
        pen.lineTo(x + Math.cos(other.yaw) * scale * 0.55, y + Math.sin(other.yaw) * scale * 0.55);
        pen.stroke();
    }

    function draw2d(pen, width, height) {
        scale = clamp(Math.min(width / 16, height / 13), 18, 58);
        const cx = me.x + pan[0];
        const cy = (me.zone === "out" ? me.y : clamp(me.y, 2, 7)) + pan[1];
        const sx = (x) => width / 2 + (x - cx) * scale;
        const sy = (y) => height / 2 + (y - cy) * scale;
        const rect = (x, y, w, h, color) => {
            pen.fillStyle = color;
            pen.fillRect(sx(x), sy(y), w * scale + 1, h * scale + 1);
        };

        pen.fillStyle = me.zone === "out" ? "#5b4d3a" : "#0d0f14";
        pen.fillRect(0, 0, width, height);

        if (me.zone === "in") {
            for (const room of map.rooms) {
                rect(room.x, 0, room.w, room.h, room.color);
                text(pen, room.title, sx(room.x + 3), sy(3), clamp(scale * 0.34, 10, 16), "#e8e8f0");
            }
            rect(0, map.corridor[0], map.width, map.corridor[1] - map.corridor[0], "#383b45");
            for (const [x, y, w, h] of map.walls) rect(x, y, w, h, "#a4a7b3");
        } else {
            for (let i = 0; i < 60; i += 1) rect((i * 29) % map.width, map.surface[0] + (i * 13) % 16, 0.5, 0.35, "#44392b");
            pen.strokeStyle = "#c9a227";
            pen.strokeRect(sx(0), sy(map.surface[0]), map.width * scale, 16 * scale);
        }

        for (const thing of map.things) {
            if (thing.zone !== me.zone) continue;
            if (broken(thing)) {
                pen.beginPath();
                pen.arc(sx(thing.x), sy(thing.y), scale * (0.65 + 0.1 * Math.sin(performance.now() / 200)), 0, 2 * Math.PI);
                pen.fillStyle = "rgba(230,60,50,.65)";
                pen.fill();
            }
            text(pen, thing.icon, sx(thing.x), sy(thing.y) + scale * 0.25, scale * 0.75);
        }

        for (const other of others.values()) {
            if (other.zone !== me.zone) continue;
            person2d(pen, other, sx(other.x), sy(other.y), COLORS[other.seat % 16]);
            text(pen, `${other.voice ? "🎤 " : ""}${names[other.seat] || ""}`, sx(other.x), sy(other.y) - scale * 0.5, 12, "#ffe9a6");
        }

        person2d(pen, { ...me, gear: state.world.gear }, sx(me.x), sy(me.y), COLORS[state.you % 16]);
        text(pen, "Ты", sx(me.x), sy(me.y) - scale * 0.5, 13, "#9effd0");
    }

    function figure(pen, x, floor, unit, color, other) {
        const lift = (other.lift || 0) * unit;
        const swing = Math.sin(other.walk || 0) * unit * 0.22;
        const facing = Math.cos(other.yaw) < 0 ? -1 : 1;
        const y = floor - lift;
        pen.lineCap = "round";
        pen.strokeStyle = "#23283c";
        pen.lineWidth = unit * 0.18;
        pen.beginPath();
        pen.moveTo(x, y - unit * 0.75);
        pen.lineTo(x - swing, y);
        pen.moveTo(x, y - unit * 0.75);
        pen.lineTo(x + swing, y);
        pen.stroke();
        pen.fillStyle = other.gear ? "#d8c122" : color;
        pen.fillRect(x - unit * 0.24, y - unit * 1.45, unit * 0.48, unit * 0.72);
        pen.beginPath();
        pen.arc(x, y - unit * 1.68, unit * 0.22, 0, 2 * Math.PI);
        pen.fillStyle = other.gear ? "#333a33" : "#ebbd99";
        pen.fill();
        pen.fillStyle = "#111";
        pen.fillRect(x + facing * unit * 0.08 - 1.5, y - unit * 1.73, 3, 3);
    }

    function draw1d(pen, width, height) {
        scale = clamp(Math.min(width / 13, height / 6), 22, 80);
        const unit = scale;
        const floor = height * 0.68;
        const sx = (x) => width / 2 + (x - me.x - pan[0]) * scale;

        if (me.zone === "in") {
            pen.fillStyle = "#101218";
            pen.fillRect(0, 0, width, height);
            for (const room of map.rooms) {
                pen.fillStyle = room.color;
                pen.fillRect(sx(room.x), floor - unit * 3.2, room.w * scale + 1, unit * 3.2);
                pen.fillStyle = "#a4a7b3";
                pen.fillRect(sx(room.x), floor - unit * 3.2, 5, unit * 3.2);
                pen.fillStyle = "#ffedb0";
                pen.fillRect(sx(room.x + 2.5), floor - unit * 3.2, unit, 6);
                text(pen, room.title, sx(room.x + 3), floor - unit * 3.35, clamp(unit * 0.3, 11, 18));
            }
        } else {
            pen.fillStyle = "#8a6f5a";
            pen.fillRect(0, 0, width, floor);
            pen.fillStyle = "#5d4a3e";
            for (let i = 0; i < 24; i += 1) pen.fillRect(sx(i * 3.3), floor - unit * (1 + (i * 7) % 4 * 0.6), unit * 1.4, unit * (1 + (i * 7) % 4 * 0.6));
        }

        pen.fillStyle = me.zone === "in" ? "#383b45" : "#4a3d2c";
        pen.fillRect(0, floor, width, height - floor);

        // Соседние подписи — на разной высоте, чтобы не налезали друг на друга.
        const row = new Map(map.things.filter((thing) => thing.zone === me.zone)
            .sort((a, b) => a.x - b.x).map((thing, i) => [thing.id, i % 3]));

        for (const thing of map.things) {
            if (thing.zone !== me.zone) continue;
            if (broken(thing)) {
                pen.fillStyle = `rgba(230,60,50,${0.35 + 0.3 * Math.abs(Math.sin(performance.now() / 250))})`;
                pen.fillRect(sx(thing.x) - unit * 0.65, floor - unit * 1.5, unit * 1.3, unit * 1.5);
            }
            pen.fillStyle = "rgba(0,0,0,.35)";
            pen.fillRect(sx(thing.x) - unit * 0.5, floor - unit * 0.55, unit, unit * 0.55);
            text(pen, thing.icon, sx(thing.x), floor - unit * 0.55, unit * 0.8);
            text(pen, thing.title, sx(thing.x), floor + 16 + row.get(thing.id) * 15, 11, broken(thing) ? "#ff8a80" : "#cfd4ea");
        }

        for (const other of others.values()) {
            if (other.zone !== me.zone) continue;
            figure(pen, sx(other.x), floor, unit, COLORS[other.seat % 16], other);
            text(pen, `${other.voice ? "🎤 " : ""}${names[other.seat] || ""}`, sx(other.x), floor - unit * (2 + (other.seat % 3) * 0.28), 12, "#ffe9a6");
        }

        figure(pen, sx(me.x), floor, unit, COLORS[state.you % 16], { ...me, gear: state.world.gear });
        text(pen, "Ты", sx(me.x), floor - unit * 2.05, 13, "#9effd0");

        if (dark()) {
            pen.fillStyle = "rgba(0,0,10,.45)";
            pen.fillRect(0, 0, width, height);
        }
    }

    function tick(now) {
        frame = requestAnimationFrame(tick);
        const seconds = Math.min(0.05, (now - last) / 1000);
        last = now;
        if (!state || !container.offsetParent) return;

        walk(seconds);
        if (me.lift || me.fall) {
            me.lift = Math.max(0, me.lift + me.fall * seconds);
            me.fall = me.lift ? me.fall - 14 * seconds : 0;
        }

        for (const other of others.values()) {
            const step = Math.min(1, seconds * 8);
            const far = Math.hypot(other.tx - other.x, other.ty - other.y);
            if (far > 8) {
                other.x = other.tx;
                other.y = other.ty;
            }
            other.x += (other.tx - other.x) * step;
            other.y += (other.ty - other.y) * step;
            if (far > 0.05) other.walk += seconds * 10;
        }

        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        const width = container.clientWidth;
        const height = container.clientHeight;
        if (overlay.width !== Math.round(width * ratio) || overlay.height !== Math.round(height * ratio)) {
            overlay.width = Math.round(width * ratio);
            overlay.height = Math.round(height * ratio);
        }
        const pen = overlay.getContext("2d");
        pen.setTransform(ratio, 0, 0, ratio, 0, 0);
        pen.clearRect(0, 0, width, height);

        if (scene) draw3d(pen, width, height);
        else if (flat === "1d") draw1d(pen, width, height);
        else draw2d(pen, width, height);

        target = nearest();
        prompt.hidden = !target;
        if (target) {
            const value = holding ? "🔧 Чиню…" : label(target);
            if (prompt.textContent !== value) prompt.textContent = value;
        }
    }

    frame = requestAnimationFrame(tick);

    return {
        flat,
        /** Свежее состояние партии с сервера. */
        update(game) {
            state = game;
            names = game.players.map((player) => player.name);
            if (game.world.zone !== zone) place(game.world.zone);
        },
        /** Положения остальных. */
        people(list) {
            const seen = new Set();
            for (const item of list) {
                seen.add(item.seat);
                const other = others.get(item.seat) || { x: item.x, y: item.y, walk: 0 };
                Object.assign(other, {
                    seat: item.seat, tx: item.x, ty: flat === "1d" && !item.out ? 7.5 : item.y, yaw: item.yaw,
                    gear: item.gear, out: item.out, voice: item.voice, zone: item.out ? "out" : "in"
                });
                others.set(item.seat, other);
            }
            for (const seat of others.keys()) if (!seen.has(seat)) others.delete(seat);
        },
        position: () => ({ x: Math.round(me.x * 100) / 100, y: Math.round(me.y * 100) / 100,
            yaw: Math.round(Math.atan2(Math.sin(me.yaw), Math.cos(me.yaw)) * 100) / 100 }),
        /** Для проверок: переставить героя. */
        teleport(x, y) {
            me.x = x;
            me.y = y;
        },
        destroy() {
            cancelAnimationFrame(frame);
            window.removeEventListener("keydown", down);
            window.removeEventListener("keyup", up);
            window.removeEventListener("blur", drop);
            container.replaceChildren();
        }
    };
}
