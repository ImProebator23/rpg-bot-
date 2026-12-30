"use strict";

/**
 * «Бункер» в 3D: своя небольшая отрисовка на WebGL, без сторонних библиотек.
 * Мир состоит из коробок: стены, полы, мебель и люди.
 */

const HEIGHT = 2.8;

/** Сколько ближайших ламп освещают сцену. */
export const LAMPS = 8;
/** Короткая сторона кадра в пиксельном стиле. */
const RETRO_SIDE = 270;

const VERTEX = `
attribute vec3 position;
attribute vec3 color;
attribute float glow;
attribute float material;
uniform mat4 view;
varying vec3 paint;
varying vec3 world;
varying float kind;
varying float shine;
varying float far;
void main() {
    gl_Position = view * vec4(position, 1.0);
    paint = color;
    world = position;
    kind = material;
    shine = glow;
    far = gl_Position.w;
}`;

// Текстуры считаются прямо здесь: картинки грузить не нужно.
const FRAGMENT = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec3 paint;
varying vec3 world;
varying float kind;
varying float shine;
varying float far;
uniform float light;
uniform float ambient;
uniform vec3 fog;
uniform float depth;
uniform vec3 lamps[${LAMPS}];
uniform float retro;
uniform float time;
uniform vec2 size;

float hash(vec3 p) {
    p = fract(mod(p, 97.0) * 0.1031);
    p += dot(p, p.yzx + 33.33);
    return fract((p.x + p.y) * p.z);
}

float bayer(vec2 p) {
    vec2 a = mod(floor(p), 2.0);
    vec2 b = mod(floor(p * 0.5), 2.0);
    return (mod(2.0 * a.x + 3.0 * a.y, 4.0) * 4.0 + mod(2.0 * b.x + 3.0 * b.y, 4.0)) / 16.0;
}

void main() {
    vec3 c = paint;

    if (shine < 0.5) {
        vec3 texel = floor(world * 16.0 + 0.01);
        float grain = hash(texel);

        if (kind < 0.5) {
            c *= 0.92 + 0.16 * grain;
        } else if (kind < 1.5) {
            float blot = hash(floor(world * 2.5 + 0.01));
            float streak = hash(vec3(texel.x, 3.0, texel.z));
            c *= 0.8 + 0.24 * grain + 0.14 * blot - 0.1 * step(0.8, streak);
            c *= mix(0.55, 1.0, clamp(world.y * 1.4, 0.0, 1.0));
        } else if (kind < 2.5) {
            vec2 seam = fract(world.xz);
            c *= 0.82 + 0.3 * grain;
            c *= (seam.x < 0.063 || seam.y < 0.063) ? 0.45 : 1.0;
            c *= 1.0 - 0.3 * step(0.83, hash(floor(world * 3.0 + 0.01)));
        } else if (kind < 3.5) {
            float rust = step(0.76, hash(floor(world * 6.0 + 0.01)));
            c *= 0.86 + 0.22 * grain;
            c = mix(c, vec3(0.36, 0.17, 0.07), rust * 0.55);
            c *= fract(world.y * 2.0) < 0.1 ? 0.6 : 1.0;
        } else {
            float board = hash(vec3(floor(world.y * 9.0), floor(world.z * 5.0), 1.0));
            c *= 0.75 + 0.3 * board + 0.12 * grain;
        }

        float lit = ambient;
        for (int i = 0; i < ${LAMPS}; i++) {
            vec3 ray = lamps[i] - world;
            lit += 0.95 / (1.0 + 0.42 * dot(ray, ray));
        }
        c *= min(lit, 1.35) * light * vec3(1.05, 0.98, 0.86);
        c = mix(c, fog, clamp(far / depth, 0.0, 0.93));
    }

    if (retro > 0.5) {
        vec2 uv = gl_FragCoord.xy / size - 0.5;
        c *= 1.0 - dot(uv, uv) * 0.85;
        c += (hash(vec3(gl_FragCoord.xy, floor(time * 12.0))) - 0.5) * 0.07;
        c = floor(max(c, 0.0) * 20.0 + bayer(gl_FragCoord.xy)) / 20.0;
    }

    gl_FragColor = vec4(c, 1.0);
}`;

export function hex(value) {
    return [1, 3, 5].map((at) => parseInt(value.slice(at, at + 2), 16) / 255);
}

/** Набор вершин: каждая — место, цвет и свечение. */
export class Mesh {
    constructor() {
        this.data = [];
        // 0 — гладкое, 1 — бетон, 2 — плитка, 3 — ржавый металл, 4 — дерево.
        this.material = 0;
    }

    quad(a, b, c, d, color, shade = 1, glow = 0) {
        for (const point of [a, b, c, a, c, d]) {
            this.data.push(...point, color[0] * shade, color[1] * shade, color[2] * shade, glow, this.material);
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
        inside.material = 2;
        inside.floor(room.x, 0, room.w, room.h, color);
        inside.material = 1;
        inside.floor(room.x, 0, room.w, room.h, [0.2, 0.2, 0.21], HEIGHT);
        inside.box(room.x + room.w / 2, HEIGHT - 0.08, room.h / 2, 1.2, 0.06, 0.4, [1, 0.95, 0.75], 0, 1);

        // Полоса цвета комнаты и ящики по углам.
        inside.box(room.x + room.w / 2, 1.9, 0.02, room.w - 0.5, 0.18, 0.05, color.map((c) => c * 1.7));
        inside.material = 4;
        inside.box(room.x + 0.5, 0, 5.3, 0.6, 0.6, 0.6, [0.4, 0.33, 0.2]);
        inside.box(room.x + 0.5, 0.6, 5.3, 0.45, 0.4, 0.45, [0.46, 0.38, 0.23]);

        // Бочки, трубы под потолком, свисающий провод, пятна на полу и плакат.
        inside.material = 3;
        inside.box(room.x + 5.45, 0, 5.3, 0.5, 0.85, 0.5, [0.3, 0.34, 0.24]);
        inside.box(room.x + 5.45, 0, 5.3, 0.36, 0.85, 0.66, [0.28, 0.32, 0.22]);
        inside.box(room.x + room.w / 2, 2.55, 0.35, room.w - 0.4, 0.12, 0.12, [0.45, 0.32, 0.22]);
        inside.box(room.x + 0.2, 0, 0.35, 0.14, HEIGHT, 0.14, [0.4, 0.3, 0.22]);
        inside.material = 0;
        inside.box(room.x + 1.8, 2.15, 3, 0.03, 0.65, 0.03, [0.05, 0.05, 0.05]);
        inside.floor(room.x + 2.2 + (room.x % 5) * 0.3, 2.6, 1.1, 0.7, color.map((c) => c * 0.45), 0.006);
        inside.box(room.x + 3, 1.15, 0.04, 0.8, 0.6, 0.04, [0.62, 0.55, 0.32]);
        inside.box(room.x + 3, 1.25, 0.065, 0.55, 0.12, 0.02, [0.45, 0.1, 0.08]);
    }

    inside.material = 2;

    for (let x = 0; x < map.width; x += 3) {
        inside.floor(x, top, 3, bottom - top, x % 6 ? [0.22, 0.23, 0.27] : [0.26, 0.27, 0.31]);
    }

    inside.material = 1;
    inside.floor(0, top, map.width, bottom - top, [0.18, 0.18, 0.19], HEIGHT);
    inside.material = 0;

    for (let x = 3; x < map.width; x += 6) {
        inside.box(x, HEIGHT - 0.08, (top + bottom) / 2, 0.8, 0.06, 0.3, [1, 0.95, 0.75], 0, 1);
    }

    inside.material = 3;
    inside.box(map.width / 2, 2.4, bottom - 0.15, map.width, 0.14, 0.14, [0.55, 0.3, 0.18]);
    inside.box(map.width / 2, 2.15, bottom - 0.15, map.width, 0.1, 0.1, [0.25, 0.4, 0.55]);

    inside.material = 1;

    for (const [x, y, w, d] of map.walls) {
        inside.box(x + w / 2, 0, y + d / 2, w, HEIGHT, d, [0.46, 0.47, 0.52]);
    }

    const outside = new Mesh();
    const [start, end] = map.surface;
    outside.material = 1;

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
    mesh.material = ["beds", "greenhouse", "bed", "books", "pantry", "chess", "tools", "tap"].includes(id) ? 4 : 3;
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
export function buildPerson(mesh, x, z, yaw, color,
    { gear = false, out = false, walk = 0, lift = 0, female = false, pregnant = false } = {}) {
    mesh.material = 0;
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

    const legs = [0.16, 0.17, 0.24];
    const wide = female && !gear ? 0.42 : 0.54;

    part(-0.13, 0, swing, female ? 0.14 : 0.18, 0.75, 0.2, legs);
    part(0.13, 0, -swing, female ? 0.14 : 0.18, 0.75, 0.2, legs);
    if (female && !gear) part(0, 0.55, 0, 0.5, 0.32, 0.34, cloth.map((c) => c * 0.7));
    part(0, 0.75, 0, wide, 0.65, 0.3, cloth);
    if (pregnant && !gear) part(0, 0.82, 0.17, 0.34, 0.32, 0.18, cloth);
    part(-(wide / 2 + 0.07), 0.78, -swing, female ? 0.11 : 0.14, 0.6, 0.16, cloth);
    part(wide / 2 + 0.07, 0.78, swing, female ? 0.11 : 0.14, 0.6, 0.16, cloth);
    part(0, 1.42, 0, 0.32, 0.32, 0.3, gear ? [0.2, 0.22, 0.2] : [0.92, 0.74, 0.6]);
    part(0, 1.72, -0.02, 0.34, 0.09, 0.33, out && !gear ? [0.45, 0.1, 0.1] : [0.22, 0.14, 0.08]);
    // У женщин длинные волосы, у мужчин — щетина.
    if (female && !gear) {
        part(0, 1.28, -0.17, 0.34, 0.5, 0.08, [0.3, 0.17, 0.08]);
        part(-0.18, 1.36, 0, 0.06, 0.4, 0.26, [0.3, 0.17, 0.08]);
        part(0.18, 1.36, 0, 0.06, 0.4, 0.26, [0.3, 0.17, 0.08]);
    } else if (!gear) {
        part(0, 1.43, 0.15, 0.26, 0.1, 0.02, [0.45, 0.33, 0.27]);
    }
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
    const gl = canvas.getContext("webgl", { antialias: true, powerPreference: "high-performance" });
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

    const attributes = [["position", 3, 0], ["color", 3, 12], ["glow", 1, 24], ["material", 1, 28]]
        .map(([name, size, offset]) => {
            const place = gl.getAttribLocation(program, name);
            gl.enableVertexAttribArray(place);
            return [place, size, offset];
        });
    const places = Object.fromEntries(["view", "light", "ambient", "fog", "depth", "lamps", "retro", "time", "size"]
        .map((name) => [name, gl.getUniformLocation(program, name)]));
    const buffers = new Map();

    function draw(mesh, key) {
        let entry = buffers.get(key);

        if (!entry) {
            entry = { buffer: gl.createBuffer(), mesh: null, count: 0 };
            buffers.set(key, entry);
        }

        gl.bindBuffer(gl.ARRAY_BUFFER, entry.buffer);

        // Неподвижная геометрия загружается один раз.
        if (entry.mesh !== mesh) {
            gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(mesh.data), gl.DYNAMIC_DRAW);
            entry.mesh = mesh;
            entry.count = mesh.data.length / 8;
        }

        for (const [place, size, offset] of attributes) {
            gl.vertexAttribPointer(place, size, gl.FLOAT, false, 32, offset);
        }

        gl.drawArrays(gl.TRIANGLES, 0, entry.count);
    }

    return {
        render(matrix, { light, ambient, fog, depth, lamps, retro }, meshes) {
            const side = Math.max(1, Math.min(canvas.clientWidth, canvas.clientHeight));
            const ratio = retro ? Math.min(1, RETRO_SIDE / side) : Math.min(window.devicePixelRatio || 1, 2);
            const width = Math.round(canvas.clientWidth * ratio);
            const height = Math.round(canvas.clientHeight * ratio);

            if (canvas.width !== width || canvas.height !== height) {
                canvas.width = width;
                canvas.height = height;
            }

            const points = new Float32Array(LAMPS * 3).fill(1000);
            lamps.slice(0, LAMPS).forEach((lamp, i) => points.set(lamp, i * 3));
            gl.viewport(0, 0, width, height);
            gl.clearColor(fog[0], fog[1], fog[2], 1);
            gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
            gl.uniformMatrix4fv(places.view, false, new Float32Array(matrix));
            gl.uniform1f(places.light, light);
            gl.uniform1f(places.ambient, ambient);
            gl.uniform3fv(places.fog, fog);
            gl.uniform1f(places.depth, depth);
            gl.uniform3fv(places.lamps, points);
            gl.uniform1f(places.retro, retro ? 1 : 0);
            gl.uniform1f(places.time, (performance.now() / 1000) % 100);
            gl.uniform2f(places.size, width, height);

            for (const [key, mesh] of meshes) draw(mesh, key);
        }
    };
}
