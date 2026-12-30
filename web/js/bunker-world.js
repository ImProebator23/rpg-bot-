"use strict";

/**
 * «Бункер» глазами игрока: ходьба, осмотр и действия в трёх видах.
 * 3D — от первого лица, 2D — сверху, 1D — сбоку (только влево и вправо).
 */

import { buildPerson, buildStatic, buildThing, createScene, LAMPS, Mesh, project, viewMatrix } from "./bunker3d.js";
import { el } from "./ui.js";

const SPEED = 4;
const RUN = 1.75;             // во сколько раз бег быстрее шага
const STRIDE = 1.5;           // клеток между звуками шагов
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

/** Плитка случайных тёмных и светлых точек, всегда одна и та же. */
function noiseTile() {
    const tile = document.createElement("canvas");
    tile.width = 96;
    tile.height = 96;
    const pen = tile.getContext("2d");

    let seed = 12345;
    const next = () => {
        seed = (seed * 48271) % 2147483647;
        return seed % 96;
    };

    for (let i = 0; i < 1100; i += 1) {
        pen.fillStyle = i % 3 ? "rgba(0,0,0,.5)" : "rgba(255,240,200,.22)";
        pen.fillRect(next(), next(), 3, 3);
    }

    return tile;
}

/** onUse(id, x, y) — действие с предметом уходит на сервер. */
export function createWorld(container, {
    map, view, onUse, retro = () => true, paused = () => false, rotated = () => false,
    sensitivity = () => 1, sound = () => {}, onMenu = () => {}
}) {
    const canvas = el("canvas", "bunker-canvas");
    const overlay = el("canvas", "bunker-overlay");
    const prompt = el("button", "bunker-act");
    const stick = el("div", "bunker-stick");
    const knob = el("i");
    const jumpButton = el("button", "bunker-jump", "⤒");
    const runButton = el("button", "bunker-run", "🏃");
    runButton.type = "button";
    runButton.setAttribute("aria-label", "Бег");
    runButton.setAttribute("aria-pressed", "false");
    prompt.type = "button";
    prompt.hidden = true;
    prompt.dataset.noDot = "";
    jumpButton.type = "button";
    jumpButton.setAttribute("aria-label", "Подпрыгнуть");
    stick.append(knob);
    container.replaceChildren(canvas, overlay, stick, jumpButton, runButton, prompt);

    const scene = view === "3d" ? createScene(canvas) : null;
    // Плоские виды рисуются в маленький холст и растягиваются — это и есть пиксели.
    const art = scene ? null : canvas.getContext("2d");
    const noise = scene ? null : noiseTile();
    const lamps = [
        ...map.rooms.map((room) => [room.x + room.w / 2, 2.55, room.h / 2]),
        ...map.rooms.map((room) => [room.x + room.w / 2, 2.55, (map.corridor[0] + map.corridor[1]) / 2])
    ];
    const flat = view === "3d" && !scene ? "2d" : view;
    const still = scene ? buildStatic(map) : null;
    canvas.hidden = !scene && !art;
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
    let running = false;       // кнопка бега на телефоне
    let strode = 0;            // пройдено после прошлого шага
    let hover = false;         // мышь без захвата: там, где захват запрещён
    let letting = false;       // захват снимаем сами — меню не открывать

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
        sound("repair");
        setTimeout(() => {
            holding = 0;
            prompt.classList.remove("is-busy");
            if (container.isConnected && target?.id === thing.id) send();
        }, HOLD);
    }

    function jump() {
        if (!me.lift) {
            me.fall = 3.6;
            sound("jump");
        }
    }

    // --------------------------------------------------------
    // Ввод
    // --------------------------------------------------------

    const typing = () => /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName);

    function down(event) {
        if (typing() || !container.offsetParent || paused()) return;
        if (event.code === "KeyE" || event.code === "Enter") use();
        else if (event.code === "Space") jump();
        else if (/^(Key[WASDQ]|Arrow|Shift)/.test(event.code)) keys.add(event.code);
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
    runButton.addEventListener("click", () => {
        running = !running;
        runButton.classList.toggle("is-on", running);
        runButton.setAttribute("aria-pressed", String(running));
    });

    // Мышь: щелчок по экрану захватывает курсор, дальше голова поворачивается
    // простым движением мыши, левая кнопка — действие, Esc — меню.
    const locked = () => document.pointerLockElement === overlay;

    function turn(dx, dy) {
        const speed = sensitivity();
        me.yaw += dx * 0.0026 * speed;
        me.pitch = clamp(me.pitch - dy * 0.0022 * speed, -1.45, 1.45);
    }

    function capture() {
        if (!overlay.requestPointerLock) {
            hover = true;
            return;
        }

        Promise.resolve(overlay.requestPointerLock()).catch(() => { hover = true; });
    }

    function mouse(event) {
        if (locked() && !paused()) turn(event.movementX, event.movementY);
    }

    function lockChange() {
        if (locked()) return;
        keys.clear();
        if (!letting && container.isConnected) onMenu();
        letting = false;
    }

    const lockFailed = () => { hover = true; };
    document.addEventListener("mousemove", mouse);
    document.addEventListener("pointerlockchange", lockChange);
    document.addEventListener("pointerlockerror", lockFailed);

    let drag = null;
    overlay.addEventListener("pointerdown", (event) => {
        if (scene && event.pointerType === "mouse" && !hover) {
            if (locked()) use();
            else capture();
            if (!hover) return;
        }

        overlay.setPointerCapture(event.pointerId);
        drag = [event.pointerId, event.clientX, event.clientY];
    });
    /** Сдвиг пальца на повёрнутом экране — в оси самой игры. */
    const local = (x, y) => (rotated() ? [y, -x] : [x, y]);

    overlay.addEventListener("pointermove", (event) => {
        if (locked()) return;

        if (scene && hover && event.pointerType === "mouse") {
            turn(event.movementX, event.movementY);
            return;
        }

        if (drag?.[0] !== event.pointerId) return;
        const [dx, dy] = local(event.clientX - drag[1], event.clientY - drag[2]);
        drag = [event.pointerId, event.clientX, event.clientY];

        if (scene) {
            me.yaw += dx * 0.006 * sensitivity();
            me.pitch = clamp(me.pitch - dy * 0.005 * sensitivity(), -1.45, 1.45);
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
        let [x, y] = local((event.clientX - box.left - box.width / 2) / (box.width / 2),
            (event.clientY - box.top - box.height / 2) / (box.height / 2));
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

        const fast = running || keys.has("ShiftLeft") || keys.has("ShiftRight") ? RUN : 1;
        const [was, before] = [me.x, me.y];
        move(dx * SPEED * fast * seconds, dy * SPEED * fast * seconds);
        me.walk += seconds * 10 * fast;
        strode += Math.hypot(me.x - was, me.y - before);

        if (strode >= STRIDE * (fast > 1 ? 1.2 : 1)) {
            strode = 0;
            if (!me.lift) sound(me.zone === "out" ? "gravel" : "step", fast > 1 ? 1 : 0.7);
        }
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
                { gear: other.gear, out: other.out, walk: other.walk, ...looks(other.seat) });
        }

        const eye = [me.x, 1.6 + me.lift, me.y];
        matrix = viewMatrix(eye, me.yaw, me.pitch, canvas.clientWidth / Math.max(1, canvas.clientHeight));
        const outside = me.zone === "out";
        // Лампы изредка мигают; без генератора горит тусклый красный свет.
        const flicker = 0.96 + 0.04 * Math.sin(performance.now() / 70) * Math.sin(performance.now() / 530);
        const near = outside || dark() ? [] : [...lamps].sort((a, b) =>
            Math.hypot(a[0] - me.x, a[2] - me.y) - Math.hypot(b[0] - me.x, b[2] - me.y)).slice(0, LAMPS);
        scene.render(matrix, {
            light: outside ? 1 : dark() ? 0.6 : flicker,
            ambient: outside ? 1 : dark() ? 0.5 : 0.34,
            lamps: dark() ? [[me.x, 2.4, me.y]] : near,
            fog: outside ? [0.5, 0.4, 0.33] : dark() ? [0.09, 0.015, 0.01] : [0.025, 0.028, 0.035],
            depth: outside ? 60 : dark() ? 12 : 26,
            retro: retro()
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
        if (other.female && !other.gear) {
            pen.beginPath();
            pen.arc(x - Math.cos(other.yaw) * scale * 0.2, y - Math.sin(other.yaw) * scale * 0.2, scale * 0.3, 0, 2 * Math.PI);
            pen.fillStyle = "#4d2b14";
            pen.fill();
        }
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

    function draw2d(art, pen, width, height) {
        scale = clamp(Math.min(width / 16, height / 13), 18, 58);
        const cx = me.x + pan[0];
        const cy = (me.zone === "out" ? me.y : clamp(me.y, 2, 7)) + pan[1];
        const sx = (x) => width / 2 + (x - cx) * scale;
        const sy = (y) => height / 2 + (y - cy) * scale;
        const rect = (x, y, w, h, color) => {
            art.fillStyle = color;
            art.fillRect(sx(x), sy(y), w * scale + 1, h * scale + 1);
        };

        art.fillStyle = me.zone === "out" ? "#5b4d3a" : "#0d0f14";
        art.fillRect(0, 0, width, height);

        if (me.zone === "in") {
            for (const room of map.rooms) {
                rect(room.x, 0, room.w, room.h, room.color);
                text(pen, room.title, sx(room.x + 3), sy(3), clamp(scale * 0.34, 10, 16), "#e8e8f0");
            }
            rect(0, map.corridor[0], map.width, map.corridor[1] - map.corridor[0], "#383b45");
            grain(art, sx(0), sy(0), map.width * scale, map.corridor[1] * scale, 0.3);
            art.fillStyle = "rgba(0,0,0,.28)";
            for (let x = 0; x <= map.width; x += 1) art.fillRect(sx(x), sy(0), 1, map.corridor[1] * scale);
            for (let y = 0; y <= map.corridor[1]; y += 1) art.fillRect(sx(0), sy(y), map.width * scale, 1);
            for (const [x, y, w, h] of map.walls) {
                rect(x, y + 0.18, w, h, "rgba(0,0,0,.45)");
                rect(x, y, w, h, "#8b8a84");
            }
        } else {
            for (let i = 0; i < 60; i += 1) rect((i * 29) % map.width, map.surface[0] + (i * 13) % 16, 0.5, 0.35, "#44392b");
            art.strokeStyle = "#c9a227";
            art.strokeRect(sx(0), sy(map.surface[0]), map.width * scale, 16 * scale);
        }

        if (me.zone === "out") grain(art, 0, 0, width, height, 0.4);

        // Свет вокруг героя и лампы комнат, дальше темнота.
        const shade = art.createRadialGradient(sx(me.x), sy(me.y), scale, sx(me.x), sy(me.y), scale * 10);
        shade.addColorStop(0, "rgba(0,0,0,0)");
        shade.addColorStop(1, dark() ? "rgba(30,0,0,.9)" : "rgba(0,0,0,.72)");
        art.fillStyle = shade;
        art.fillRect(0, 0, width, height);

        if (me.zone === "in" && !dark()) {
            art.globalCompositeOperation = "lighter";
            for (const room of map.rooms) {
                const x = sx(room.x + room.w / 2);
                const y = sy(room.h / 2);
                const glow = art.createRadialGradient(x, y, 0, x, y, scale * 3.2);
                glow.addColorStop(0, "rgba(255,205,120,.13)");
                glow.addColorStop(1, "rgba(255,205,120,0)");
                art.fillStyle = glow;
                art.fillRect(x - scale * 3.2, y - scale * 3.2, scale * 6.4, scale * 6.4);
            }
            art.globalCompositeOperation = "source-over";
        }

        for (const thing of map.things) {
            if (thing.zone !== me.zone) continue;
            if (broken(thing)) {
                art.beginPath();
                art.arc(sx(thing.x), sy(thing.y), scale * (0.65 + 0.1 * Math.sin(performance.now() / 200)), 0, 2 * Math.PI);
                art.fillStyle = "rgba(230,60,50,.65)";
                art.fill();
            }
            text(pen, thing.icon, sx(thing.x), sy(thing.y) + scale * 0.25, scale * 0.75);
        }

        for (const other of others.values()) {
            if (other.zone !== me.zone) continue;
            person2d(art, { ...other, ...looks(other.seat) }, sx(other.x), sy(other.y), COLORS[other.seat % 16]);
            text(pen, `${other.voice ? "🎤 " : ""}${names[other.seat] || ""}`, sx(other.x), sy(other.y) - scale * 0.5, 12, "#ffe9a6");
        }

        person2d(art, { ...me, gear: state.world.gear, ...looks(state.you) }, sx(me.x), sy(me.y), COLORS[state.you % 16]);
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
        const half = other.female && !other.gear ? 0.19 : 0.26;
        pen.fillRect(x - unit * half, y - unit * 1.45, unit * half * 2, unit * 0.72);
        if (other.female && !other.gear) {
            pen.beginPath();
            pen.moveTo(x - unit * half, y - unit * 0.85);
            pen.lineTo(x + unit * half, y - unit * 0.85);
            pen.lineTo(x + unit * 0.34, y - unit * 0.55);
            pen.lineTo(x - unit * 0.34, y - unit * 0.55);
            pen.fill();
            pen.fillStyle = "#4d2b14";
            pen.fillRect(x - facing * unit * 0.28 - unit * 0.1, y - unit * 1.86, unit * 0.2, unit * 0.55);
        }
        if (other.pregnant && !other.gear) {
            pen.beginPath();
            pen.arc(x + facing * unit * half, y - unit * 1.02, unit * 0.16, 0, 2 * Math.PI);
            pen.fill();
        }
        pen.beginPath();
        pen.arc(x, y - unit * 1.68, unit * 0.22, 0, 2 * Math.PI);
        pen.fillStyle = other.gear ? "#333a33" : "#ebbd99";
        pen.fill();
        pen.fillStyle = "#111";
        pen.fillRect(x + facing * unit * 0.08 - 1.5, y - unit * 1.73, 3, 3);
    }

    function draw1d(art, pen, width, height) {
        scale = clamp(Math.min(width / 13, height / 6), 22, 80);
        const unit = scale;
        const floor = height * 0.68;
        const sx = (x) => width / 2 + (x - me.x - pan[0]) * scale;

        if (me.zone === "in") {
            art.fillStyle = "#101218";
            art.fillRect(0, 0, width, height);
            for (const room of map.rooms) {
                art.fillStyle = room.color;
                art.fillRect(sx(room.x), floor - unit * 3.2, room.w * scale + 1, unit * 3.2);
                grain(art, sx(room.x), floor - unit * 3.2, room.w * scale, unit * 3.2, 0.45);
                art.fillStyle = "rgba(0,0,0,.35)";
                for (let y = 0.8; y < 3.2; y += 0.8) art.fillRect(sx(room.x), floor - unit * y, room.w * scale, 2);
                for (let x = 1.5; x < room.w; x += 1.5) art.fillRect(sx(room.x + x), floor - unit * 3.2, 2, unit * 3.2);
                art.fillStyle = "#6e4a32";
                art.fillRect(sx(room.x), floor - unit * 2.9, room.w * scale, unit * 0.12);
                art.fillStyle = "#77756d";
                art.fillRect(sx(room.x), floor - unit * 3.2, 5, unit * 3.2);
                if (!dark()) {
                    const x = sx(room.x + 3);
                    const cone = art.createLinearGradient(0, floor - unit * 3.2, 0, floor);
                    cone.addColorStop(0, "rgba(255,215,130,.32)");
                    cone.addColorStop(1, "rgba(255,215,130,0)");
                    art.fillStyle = cone;
                    art.beginPath();
                    art.moveTo(x - unit * 0.5, floor - unit * 3.2);
                    art.lineTo(x + unit * 0.5, floor - unit * 3.2);
                    art.lineTo(x + unit * 2, floor);
                    art.lineTo(x - unit * 2, floor);
                    art.fill();
                }
                art.fillStyle = "#ffedb0";
                art.fillRect(sx(room.x + 2.5), floor - unit * 3.2, unit, 6);
                text(pen, room.title, sx(room.x + 3), floor - unit * 3.35, clamp(unit * 0.3, 11, 18));
            }
        } else {
            art.fillStyle = "#8a6f5a";
            art.fillRect(0, 0, width, floor);
            art.fillStyle = "#5d4a3e";
            for (let i = 0; i < 24; i += 1) art.fillRect(sx(i * 3.3), floor - unit * (1 + (i * 7) % 4 * 0.6), unit * 1.4, unit * (1 + (i * 7) % 4 * 0.6));
        }

        art.fillStyle = me.zone === "in" ? "#383b45" : "#4a3d2c";
        art.fillRect(0, floor, width, height - floor);

        // Соседние подписи — на разной высоте, чтобы не налезали друг на друга.
        const row = new Map(map.things.filter((thing) => thing.zone === me.zone)
            .sort((a, b) => a.x - b.x).map((thing, i) => [thing.id, i % 3]));

        for (const thing of map.things) {
            if (thing.zone !== me.zone) continue;
            if (broken(thing)) {
                art.fillStyle = `rgba(230,60,50,${0.35 + 0.3 * Math.abs(Math.sin(performance.now() / 250))})`;
                art.fillRect(sx(thing.x) - unit * 0.65, floor - unit * 1.5, unit * 1.3, unit * 1.5);
            }
            art.fillStyle = "rgba(0,0,0,.35)";
            art.fillRect(sx(thing.x) - unit * 0.5, floor - unit * 0.55, unit, unit * 0.55);
            text(pen, thing.icon, sx(thing.x), floor - unit * 0.55, unit * 0.8);
            text(pen, thing.title, sx(thing.x), floor + 16 + row.get(thing.id) * 15, 11, broken(thing) ? "#ff8a80" : "#cfd4ea");
        }

        for (const other of others.values()) {
            if (other.zone !== me.zone) continue;
            figure(art, sx(other.x), floor, unit, COLORS[other.seat % 16], { ...other, ...looks(other.seat) });
            text(pen, `${other.voice ? "🎤 " : ""}${names[other.seat] || ""}`, sx(other.x), floor - unit * (2 + (other.seat % 3) * 0.28), 12, "#ffe9a6");
        }

        figure(art, sx(me.x), floor, unit, COLORS[state.you % 16], { ...me, gear: state.world.gear, ...looks(state.you) });
        text(pen, "Ты", sx(me.x), floor - unit * 2.05, 13, "#9effd0");

        grain(art, 0, floor, width, height - floor, 0.4);
        const edge = art.createRadialGradient(width / 2, floor - unit, unit * 2, width / 2, floor - unit, Math.max(width, height) * 0.75);
        edge.addColorStop(0, "rgba(0,0,0,0)");
        edge.addColorStop(1, "rgba(0,0,0,.75)");
        art.fillStyle = edge;
        art.fillRect(0, 0, width, height);

        if (dark()) {
            art.fillStyle = "rgba(40,0,0,.45)";
            art.fillRect(0, 0, width, height);
        }
    }

    /** Кто это: пол и беременность видны со стороны. */
    function looks(seat) {
        const person = state.players[seat];

        return { female: person?.sex === "Женщина", pregnant: Boolean(person?.pregnant) };
    }

    /** Зернистая фактура поверх поверхности. */
    function grain(pen, x, y, w, h, strength) {
        pen.save();
        pen.globalAlpha = strength;
        pen.fillStyle = pen.createPattern(noise, "repeat");
        pen.translate(x, y);
        pen.fillRect(0, 0, w, h);
        pen.restore();
    }

    function tick(now) {
        frame = requestAnimationFrame(tick);
        const seconds = Math.min(0.05, (now - last) / 1000);
        last = now;
        if (!state || !container.offsetParent) return;

        if (!paused()) walk(seconds);
        if (me.lift || me.fall) {
            me.lift = Math.max(0, me.lift + me.fall * seconds);
            me.fall = me.lift ? me.fall - 14 * seconds : 0;
            if (!me.lift) sound("land");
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

            // Чужие шаги слышно, пока человек рядом.
            const away = Math.hypot(other.x - me.x, other.y - me.y);
            other.strode = (other.strode || 0) + Math.min(far, seconds * SPEED);
            if (far > 0.2 && other.strode >= STRIDE && other.zone === me.zone && away < 8) {
                other.strode = 0;
                sound(me.zone === "out" ? "gravel" : "step", 0.5 * (1 - away / 8));
            }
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

        if (scene) {
            canvas.classList.toggle("is-retro", retro());
            draw3d(pen, width, height);
        } else {
            // Пиксельный стиль — короткая сторона около 270 точек.
            const low = retro() ? Math.min(1, 270 / Math.max(1, Math.min(width, height))) : ratio;
            if (canvas.width !== Math.round(width * low) || canvas.height !== Math.round(height * low)) {
                canvas.width = Math.round(width * low);
                canvas.height = Math.round(height * low);
            }
            canvas.classList.toggle("is-retro", retro());
            art.setTransform(low, 0, 0, low, 0, 0);
            art.imageSmoothingEnabled = false;
            (flat === "1d" ? draw1d : draw2d)(art, pen, width, height);
        }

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
        /** Где мы — для фонового звука. */
        ambience: () => (state ? (me.zone === "out" ? "out" : dark() ? "dark" : "in") : null),
        /** Открылось окно поверх мира: отпустить мышь и клавиши. */
        release() {
            keys.clear();
            rest();
            if (locked()) {
                letting = true;
                document.exitPointerLock();
            }
        },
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
            letting = true;
            if (locked()) document.exitPointerLock();
            document.removeEventListener("mousemove", mouse);
            document.removeEventListener("pointerlockchange", lockChange);
            document.removeEventListener("pointerlockerror", lockFailed);
            container.replaceChildren();
        }
    };
}
