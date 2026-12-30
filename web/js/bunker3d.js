"use strict";

/**
 * «Бункер» в 3D: своя небольшая отрисовка на WebGL, без сторонних библиотек.
 * Мир состоит из коробок: стены, полы, мебель и люди.
 */

const HEIGHT = 2.8;

const VERTEX = `
attribute vec3 position;
attribute vec3 color;
attribute float glow;
uniform mat4 view;
varying vec3 paint;
varying float far;
void main() {
    gl_Position = view * vec4(position, 1.0);
    paint = color;
    far = glow > 0.5 ? -1.0 : gl_Position.w;
}`;

const FRAGMENT = `
precision mediump float;
varying vec3 paint;
varying float far;
uniform float light;
uniform vec3 fog;
uniform float depth;
void main() {
    if (far < 0.0) { gl_FragColor = vec4(paint, 1.0); return; }
    float hidden = clamp(far / depth, 0.0, 0.92);
    gl_FragColor = vec4(mix(paint * light, fog, hidden), 1.0);
}`;

export function hex(value) {
    return [1, 3, 5].map((at) => parseInt(value.slice(at, at + 2), 16) / 255);
}

/** Набор вершин: каждая — место, цвет и свечение. */
export class Mesh {
    constructor() {
        this.data = [];
    }

    quad(a, b, c, d, color, shade = 1, glow = 0) {
        for (const point of [a, b, c, a, c, d]) {
            this.data.push(...point, color[0] * shade, color[1] * shade, color[2] * shade, glow);
        }
    }

    /** Коробка с центром (x, z), низом y; поворот angle вокруг вертикали. */
    box(x, y, z, w, h, d, color, angle = 0, glow = 0) {
        const cos = Math.cos(angle);
        const sin = Math.sin(angle);
        const at = (dx, dy, dz) => [x + dx * cos - dz * sin, y + dy, z + dx * sin + dz * cos];
        const [l, r, n, f] = [-w / 2, w / 2, -d / 2, d / 2];

        this.quad(at(l, h, n), at(r, h, n), at(r, h, f), at(l, h, f), color, 1.1, glow);
        this.quad(at(l, 0, f), at(r, 0, f), at(r, h, f), at(l, h, f), color, 0.92, glow);
        this.quad(at(r, 0, n), at(l, 0, n), at(l, h, n), at(r, h, n), color, 0.72, glow);
        this.quad(at(r, 0, f), at(r, 0, n), at(r, h, n), at(r, h, f), color, 0.82, glow);
        this.quad(at(l, 0, n), at(l, 0, f), at(l, h, f), at(l, h, n), color, 0.62, glow);
    }

    floor(x, z, w, d, color, y = 0, glow = 0) {
        this.quad([x, y, z], [x + w, y, z], [x + w, y, z + d], [x, y, z + d], color, 1, glow);
    }
}

/** Неподвижная часть: стены, полы, потолок, лампы и трубы. */
export function buildStatic(map) {
    const inside = new Mesh();
    const [top, bottom] = map.corridor;

    for (const room of map.rooms) {
        const color = hex(room.color);
        inside.floor(room.x, 0, room.w, room.h, color);
        inside.floor(room.x, 0, room.w, room.h, [0.16, 0.17, 0.2], HEIGHT);
        inside.box(room.x + room.w / 2, HEIGHT - 0.08, room.h / 2, 1.2, 0.06, 0.4, [1, 0.95, 0.75], 0, 1);

        // Полоса цвета комнаты и ящики по углам.
        inside.box(room.x + room.w / 2, 1.9, 0.02, room.w - 0.5, 0.18, 0.05, color.map((c) => c * 1.7));
        inside.box(room.x + 0.5, 0, 5.3, 0.6, 0.6, 0.6, [0.4, 0.33, 0.2]);
        inside.box(room.x + 0.5, 0.6, 5.3, 0.45, 0.4, 0.45, [0.46, 0.38, 0.23]);
    }

    for (let x = 0; x < map.width; x += 3) {
        inside.floor(x, top, 3, bottom - top, x % 6 ? [0.22, 0.23, 0.27] : [0.26, 0.27, 0.31]);
    }

    inside.floor(0, top, map.width, bottom - top, [0.13, 0.14, 0.17], HEIGHT);

    for (let x = 3; x < map.width; x += 6) {
        inside.box(x, HEIGHT - 0.08, (top + bottom) / 2, 0.8, 0.06, 0.3, [1, 0.95, 0.75], 0, 1);
    }

    inside.box(map.width / 2, 2.4, bottom - 0.15, map.width, 0.14, 0.14, [0.55, 0.3, 0.18]);
    inside.box(map.width / 2, 2.15, bottom - 0.15, map.width, 0.1, 0.1, [0.25, 0.4, 0.55]);

    for (const [x, y, w, d] of map.walls) {
        inside.box(x + w / 2, 0, y + d / 2, w, HEIGHT, d, [0.46, 0.47, 0.52]);
    }

    const outside = new Mesh();
    const [start, end] = map.surface;

    for (let x = -12; x < map.width + 12; x += 6) {
        for (let z = start - 12; z < end + 12; z += 6) {
            outside.floor(x, z, 6, 6, (x + z) % 12 ? [0.34, 0.29, 0.22] : [0.3, 0.26, 0.2]);
        }
    }

    // Руины домов и мёртвые деревья вокруг.
    for (let i = 0; i < 26; i += 1) {
        const x = (i * 29) % map.width;
        const z = i % 2 ? start - 3 - (i % 5) : end + 2 + (i % 4);
        outside.box(x, 0, z, 3 + (i % 3), 2 + ((i * 7) % 6), 3, [0.33, 0.31, 0.3]);
        outside.box(x + 0.8, 2 + ((i * 7) % 6), z, 1, 1.1, 1, [0.27, 0.25, 0.24]);
    }

    for (let i = 0; i < 18; i += 1) {
        const x = (i * 41 + 7) % map.width;
        const z = start + 1 + ((i * 11) % (end - start - 2));
        // У люка и у мест поиска деревья не закрывают обзор.
        if (map.things.some((thing) => thing.zone === "out"
            && Math.hypot(thing.x - x, thing.y - z) < (thing.id === "hatch" ? 7 : 3))) continue;
        outside.box(x, 0, z, 0.25, 2.2, 0.25, [0.2, 0.15, 0.1]);
        outside.box(x + 0.35, 1.6, z, 0.8, 0.12, 0.12, [0.2, 0.15, 0.1]);
    }

    return { in: inside, out: outside };
}

/** Мебель и механизмы; сломанное мигает красным. */
export function buildThing(mesh, thing, state, blink) {
    const { x, y: z, id } = thing;
    const bad = state !== null && state < 100;
    const paint = (color) => (bad ? color.map((c, i) => (i ? c * 0.45 : Math.min(1, c * 0.6 + 0.4))) : color);
    const box = (dx, y, dz, w, h, d, color) => mesh.box(x + dx, y, z + dz, w, h, d, color);

    if (id === "generator") {
        box(0, 0, 0, 1.4, 0.9, 0.9, paint([0.7, 0.5, 0.15]));
        box(-0.35, 0.9, 0, 0.3, 0.7, 0.3, [0.2, 0.2, 0.22]);
        box(0.35, 0.9, 0, 0.5, 0.35, 0.5, paint([0.35, 0.36, 0.4]));
    } else if (id === "vents") {
        box(0, 0, 0, 1.2, 1.5, 0.6, paint([0.55, 0.62, 0.68]));
        for (let i = 0; i < 4; i += 1) box(0, 0.3 + i * 0.3, 0.32, 1, 0.08, 0.04, [0.12, 0.13, 0.15]);
        box(0, 1.5, 0, 0.4, 1.3, 0.4, [0.45, 0.5, 0.55]);
    } else if (id === "water") {
        box(-0.35, 0, 0, 0.65, 1.6, 0.65, paint([0.2, 0.45, 0.65]));
        box(0.4, 0, 0, 0.55, 1.1, 0.55, paint([0.25, 0.55, 0.75]));
        box(0.05, 1.15, 0, 0.9, 0.1, 0.1, [0.6, 0.6, 0.65]);
    } else if (id === "greenhouse" || id === "beds") {
        box(0, 0, 0, 1.6, 0.5, 0.9, [0.35, 0.22, 0.12]);
        for (let i = -2; i <= 2; i += 1) box(i * 0.3, 0.5, 0, 0.14, 0.25 + (i % 2) * 0.1, 0.14, [0.2, 0.62, 0.22]);
        if (id === "greenhouse") box(0, 1.9, 0, 1.6, 0.08, 0.3, bad ? paint([0.3, 0.3, 0.3]) : [0.85, 0.55, 0.95]);
    } else if (id === "bed") {
        box(0, 0, 0, 1.9, 0.4, 0.9, [0.3, 0.3, 0.5]);
        box(-0.7, 0.4, 0, 0.4, 0.15, 0.7, [0.85, 0.85, 0.9]);
        box(0, 1.3, 0, 1.9, 0.3, 0.9, [0.28, 0.28, 0.46]);
    } else if (id === "door") {
        box(0, 0, -1.1, 1.7, 2.4, 0.25, paint([0.42, 0.44, 0.48]));
        box(0, 1.1, -0.93, 0.5, 0.5, 0.1, paint([0.75, 0.65, 0.2]));
    } else if (id === "exit") {
        box(-0.5, 0, 0, 0.1, HEIGHT, 0.1, [0.6, 0.6, 0.62]);
        box(0.5, 0, 0, 0.1, HEIGHT, 0.1, [0.6, 0.6, 0.62]);
        for (let i = 0; i < 9; i += 1) box(0, 0.25 + i * 0.3, 0, 1, 0.06, 0.08, [0.75, 0.75, 0.3]);
    } else if (id === "locker") {
        for (let i = -1; i <= 1; i += 1) box(i * 0.45, 0, 0, 0.42, 1.9, 0.5, [0.45, 0.5, 0.25]);
    } else if (id === "pantry" || id === "rack" || id === "cabinet" || id === "books") {
        const color = { pantry: [0.6, 0.42, 0.2], rack: [0.28, 0.3, 0.32], cabinet: [0.85, 0.85, 0.88], books: [0.5, 0.25, 0.2] }[id];
        for (let i = 0; i < 4; i += 1) box(0, i * 0.45, 0, 1.3, 0.08, 0.45, [0.3, 0.22, 0.15]);
        for (let i = 0; i < 9; i += 1) box(-0.45 + (i % 3) * 0.45, 0.08 + Math.floor(i / 3) * 0.45, 0, 0.22, 0.3, 0.25, color);
    } else if (id === "radio" || id === "cameras" || id === "lab") {
        box(0, 0.75, 0, 1.4, 0.1, 0.7, [0.3, 0.24, 0.17]);
        box(-0.6, 0, 0, 0.1, 0.75, 0.6, [0.2, 0.2, 0.2]);
        box(0.6, 0, 0, 0.1, 0.75, 0.6, [0.2, 0.2, 0.2]);
        box(-0.25, 0.85, 0, 0.55, 0.4, 0.25, paint([0.18, 0.22, 0.26]));
        mesh.box(x - 0.25, 0.92, z + 0.13, 0.45, 0.26, 0.02, bad ? [blink, 0.1, 0.1] : [0.25, 0.8, 0.65], 0, 1);
        box(0.35, 0.85, 0, 0.18, 0.45, 0.18, paint([0.55, 0.75, 0.85]));
    } else if (id === "medbay") {
        box(0, 0, 0, 1.8, 0.7, 0.8, paint([0.85, 0.87, 0.9]));
        box(0, 1.4, -0.3, 0.6, 0.18, 0.08, [0.85, 0.15, 0.2]);
        box(0, 1.19, -0.3, 0.18, 0.6, 0.08, [0.85, 0.15, 0.2]);
    } else if (id === "armory") {
        box(0, 0, 0, 1.4, 2, 0.45, paint([0.24, 0.3, 0.24]));
        box(0.4, 1, 0.26, 0.15, 0.15, 0.06, [0.8, 0.7, 0.25]);
    } else if (id === "stove") {
        box(0, 0, 0, 1.1, 0.9, 0.7, [0.75, 0.75, 0.78]);
        box(-0.25, 0.9, 0, 0.35, 0.3, 0.35, [0.5, 0.15, 0.1]);
    } else if (id === "chess") {
        box(0, 0, 0, 0.15, 0.7, 0.15, [0.25, 0.18, 0.1]);
        box(0, 0.7, 0, 0.8, 0.08, 0.8, [0.8, 0.72, 0.55]);
        for (let i = 0; i < 6; i += 1) box(-0.25 + (i % 3) * 0.25, 0.78, i < 3 ? -0.2 : 0.2, 0.08, 0.18, 0.08, i < 3 ? [0.95, 0.95, 0.9] : [0.1, 0.1, 0.1]);
    } else if (id === "gym") {
        box(0, 0, 0, 1.1, 0.35, 0.5, [0.2, 0.2, 0.22]);
        box(0, 0.9, 0, 1.5, 0.07, 0.07, [0.7, 0.7, 0.72]);
        box(-0.75, 0.73, 0, 0.12, 0.42, 0.42, [0.1, 0.1, 0.1]);
        box(0.75, 0.73, 0, 0.12, 0.42, 0.42, [0.1, 0.1, 0.1]);
    } else if (id === "tap" || id === "tools") {
        box(0, 0, 0, 1.2, 0.85, 0.6, [0.4, 0.3, 0.2]);
        box(0, 0.85, -0.15, 0.1, 0.4, 0.1, [0.75, 0.75, 0.78]);
        box(0.3, 0.85, 0.05, 0.3, 0.18, 0.2, id === "tap" ? [0.25, 0.55, 0.75] : [0.7, 0.3, 0.2]);
    } else if (id === "mirror") {
        box(0, 0.6, 0, 0.8, 1.4, 0.1, [0.6, 0.75, 0.85]);
    } else if (id === "hatch") {
        box(0, 0, 0, 1.8, 0.3, 1.8, [0.45, 0.47, 0.5]);
        box(0, 0.3, 0, 0.9, 0.12, 0.9, [0.75, 0.65, 0.2]);
    } else if (id === "wreck") {
        box(0, 0.35, 0, 2.6, 0.9, 1.3, [0.5, 0.22, 0.15]);
        box(1.1, 1.25, 0, 0.9, 0.8, 1.3, [0.4, 0.18, 0.12]);
        for (const dx of [-0.9, 0.9]) box(dx, 0, 0, 0.5, 0.5, 1.5, [0.08, 0.08, 0.08]);
    } else if (id === "tower") {
        for (const [dx, dz] of [[-0.6, -0.6], [0.6, -0.6], [-0.6, 0.6], [0.6, 0.6]]) box(dx, 0, dz, 0.15, 2.6, 0.15, [0.35, 0.3, 0.25]);
        box(0, 2.6, 0, 1.8, 1.4, 1.8, [0.3, 0.45, 0.55]);
    } else if (id === "farm") {
        box(0, 0, 0, 2.4, 0.2, 1.8, [0.3, 0.2, 0.1]);
        for (let i = 0; i < 12; i += 1) box(-0.9 + (i % 4) * 0.6, 0.2, -0.6 + Math.floor(i / 4) * 0.6, 0.1, 0.9, 0.1, [0.75, 0.68, 0.25]);
    } else {
        // Магазин, аптека, склад: полуразрушенный домик с вывеской.
        const roof = { shop: [0.7, 0.45, 0.2], pharmacy: [0.3, 0.6, 0.4], depot: [0.4, 0.45, 0.55] }[id] || [0.5, 0.5, 0.5];
        box(0, 0, -0.8, 3, 2.2, 0.2, [0.55, 0.5, 0.45]);
        box(-1.4, 0, 0, 0.2, 1.6, 1.6, [0.5, 0.45, 0.4]);
        box(0, 2.2, -0.5, 3.2, 0.25, 0.9, roof);
        box(0.6, 0, 0, 0.7, 0.6, 0.7, [0.45, 0.35, 0.2]);
    }
}

/** Человек: ноги качаются при ходьбе, в костюме — жёлтый и в противогазе. */
export function buildPerson(mesh, x, z, yaw, color, { gear = false, out = false, walk = 0, lift = 0 } = {}) {
    const cloth = gear ? [0.85, 0.75, 0.15] : hex(color);
    const angle = yaw - Math.PI / 2;
    const side = [Math.cos(angle), Math.sin(angle)];
    const ahead = [Math.cos(yaw), Math.sin(yaw)];
    const at = (s, f) => [x + side[0] * s + ahead[0] * f, z + side[1] * s + ahead[1] * f];
    const part = (s, y, f, w, h, d, paint) => {
        const [px, pz] = at(s, f);
        mesh.box(px, y + lift, pz, w, h, d, paint, angle);
    };
    const swing = Math.sin(walk) * 0.18;

    part(-0.13, 0, swing, 0.17, 0.75, 0.2, [0.16, 0.17, 0.24]);
    part(0.13, 0, -swing, 0.17, 0.75, 0.2, [0.16, 0.17, 0.24]);
    part(0, 0.75, 0, 0.5, 0.65, 0.3, cloth);
    part(-0.33, 0.78, -swing, 0.13, 0.6, 0.16, cloth);
    part(0.33, 0.78, swing, 0.13, 0.6, 0.16, cloth);
    part(0, 1.42, 0, 0.32, 0.32, 0.3, gear ? [0.2, 0.22, 0.2] : [0.92, 0.74, 0.6]);
    part(0, 1.72, -0.02, 0.34, 0.09, 0.33, out && !gear ? [0.45, 0.1, 0.1] : [0.22, 0.14, 0.08]);
    part(-0.07, 1.55, 0.16, 0.05, 0.05, 0.02, [0.05, 0.05, 0.05]);
    part(0.07, 1.55, 0.16, 0.05, 0.05, 0.02, [0.05, 0.05, 0.05]);
}

function perspective(fov, aspect, near, far) {
    const f = 1 / Math.tan(fov / 2);

    return [f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) / (near - far), -1,
        0, 0, 2 * far * near / (near - far), 0];
}

function multiply(a, b) {
    const out = new Array(16).fill(0);

    for (let c = 0; c < 4; c += 1) {
        for (let r = 0; r < 4; r += 1) {
            for (let k = 0; k < 4; k += 1) out[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k];
        }
    }

    return out;
}

/** Матрица взгляда из точки eye: yaw — поворот по карте, pitch — вверх и вниз. */
export function viewMatrix(eye, yaw, pitch, aspect) {
    const forward = [Math.cos(yaw) * Math.cos(pitch), Math.sin(pitch), Math.sin(yaw) * Math.cos(pitch)];
    const right = [-Math.sin(yaw), 0, Math.cos(yaw)];
    const up = [right[1] * forward[2] - right[2] * forward[1],
        right[2] * forward[0] - right[0] * forward[2],
        right[0] * forward[1] - right[1] * forward[0]];
    const dot = (a) => a[0] * eye[0] + a[1] * eye[1] + a[2] * eye[2];
    const look = [right[0], up[0], -forward[0], 0, right[1], up[1], -forward[1], 0,
        right[2], up[2], -forward[2], 0, -dot(right), -dot(up), dot(forward), 1];
    // Узкий экран телефона: угол обзора шире по вертикали.
    const fov = aspect < 1 ? 1.5 : 1.15;

    return multiply(perspective(fov, aspect, 0.08, 140), look);
}

/** Точка мира на экране или null, если она за спиной. */
export function project(matrix, point, width, height) {
    const v = [0, 1, 2, 3].map((r) => matrix[r] * point[0] + matrix[4 + r] * point[1] +
        matrix[8 + r] * point[2] + matrix[12 + r]);
    if (v[3] <= 0.1) return null;

    return [(v[0] / v[3] + 1) / 2 * width, (1 - v[1] / v[3]) / 2 * height];
}

/** Возвращает null, если устройство не умеет WebGL. */
export function createScene(canvas) {
    const gl = canvas.getContext("webgl", { antialias: true });
    if (!gl) return null;

    const program = gl.createProgram();

    for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
        const shader = gl.createShader(type);
        gl.shaderSource(shader, source);
        gl.compileShader(shader);
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) return null;
        gl.attachShader(program, shader);
    }

    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
    gl.useProgram(program);
    gl.enable(gl.DEPTH_TEST);

    const attributes = [["position", 3, 0], ["color", 3, 12], ["glow", 1, 24]].map(([name, size, offset]) => {
        const place = gl.getAttribLocation(program, name);
        gl.enableVertexAttribArray(place);
        return [place, size, offset];
    });
    const uniform = (name) => gl.getUniformLocation(program, name);
    const places = { view: uniform("view"), light: uniform("light"), fog: uniform("fog"), depth: uniform("depth") };
    const buffers = new Map();

    function draw(mesh, key) {
        let entry = buffers.get(key);

        if (!entry) {
            entry = { buffer: gl.createBuffer(), mesh: null };
            buffers.set(key, entry);
        }

        gl.bindBuffer(gl.ARRAY_BUFFER, entry.buffer);

        // Неподвижная геометрия загружается один раз.
        if (entry.mesh !== mesh) {
            gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(mesh.data), gl.DYNAMIC_DRAW);
            entry.mesh = mesh;
        }

        for (const [place, size, offset] of attributes) {
            gl.vertexAttribPointer(place, size, gl.FLOAT, false, 28, offset);
        }

        gl.drawArrays(gl.TRIANGLES, 0, mesh.data.length / 7);
    }

    return {
        render(matrix, { light, fog, depth }, meshes) {
            const ratio = Math.min(window.devicePixelRatio || 1, 2);
            const width = Math.round(canvas.clientWidth * ratio);
            const height = Math.round(canvas.clientHeight * ratio);

            if (canvas.width !== width || canvas.height !== height) {
                canvas.width = width;
                canvas.height = height;
            }

            gl.viewport(0, 0, width, height);
            gl.clearColor(fog[0], fog[1], fog[2], 1);
            gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
            gl.uniformMatrix4fv(places.view, false, new Float32Array(matrix));
            gl.uniform1f(places.light, light);
            gl.uniform3fv(places.fog, fog);
            gl.uniform1f(places.depth, depth);

            for (const [key, mesh] of meshes) draw(mesh, key);
        }
    };
}
