"use strict";

/**
 * Шрифт чтения, озвучка, фоновый звук и автоиллюстрации.
 * Всё хранится на устройстве и не требует ключей.
 */

import { byId, el } from "./ui.js";
import { showToast } from "./app.js";

const KEY = "path_rpg_v4_extras";

const FONTS = { sans: "Обычный", serif: "Книжный", mono: "Машинописный" };

function read() {
    try {
        return JSON.parse(localStorage.getItem(KEY)) || {};
    } catch {
        return {};
    }
}

const prefs = { font: "sans", sound: false, autoImage: false, ...read() };

function save() {
    try {
        localStorage.setItem(KEY, JSON.stringify(prefs));
    } catch {
        // Хранилище может быть недоступно.
    }
}

export function autoImageEnabled() {
    return prefs.autoImage === true;
}

/* Озвучка голосом браузера. */

let speakingButton = null;

function stopSpeech() {
    globalThis.speechSynthesis?.cancel();
    if (speakingButton) speakingButton.textContent = "🔊 Озвучить";
    speakingButton = null;
}

export function speechButton(text) {
    const node = el("button", "text-link", "🔊 Озвучить");
    node.type = "button";

    node.addEventListener("click", () => {
        const synth = globalThis.speechSynthesis;

        if (!synth || !globalThis.SpeechSynthesisUtterance) {
            showToast("На этом устройстве озвучка недоступна.", "warning");
            return;
        }

        const wasThis = speakingButton === node;
        stopSpeech();
        if (wasThis) return;

        speakingButton = node;
        node.textContent = "⏹ Стоп";

        // Длинный текст браузеры обрывают, поэтому читаем по частям.
        const parts = String(text).match(/[^.!?…\n]+[.!?…]*/g) || [];
        const voice = synth.getVoices().find((v) => v.lang.startsWith("ru"));

        parts.forEach((part, index) => {
            const speech = new SpeechSynthesisUtterance(part);
            speech.lang = "ru-RU";
            if (voice) speech.voice = voice;

            if (index === parts.length - 1) {
                speech.onend = () => {
                    if (speakingButton === node) stopSpeech();
                };
            }

            synth.speak(speech);
        });
    });

    return node;
}

/* Фоновый звук синтезируется на лету: без файлов и чужих прав. */

// Основной тон, срез шума, громкость шума.
const MOODS = {
    fantasy: [110, 900, 0.05],
    horror: [55, 300, 0.09],
    space: [65, 500, 0.04],
    science_fiction: [82, 700, 0.04],
    cyberpunk: [73, 1400, 0.05],
    military: [49, 250, 0.1],
    survival: [98, 600, 0.11],
    post_apocalypse: [62, 450, 0.11],
    detective: [87, 1100, 0.06],
    default: [98, 700, 0.05]
};

let audio = null;
let genre = "default";

function stopSound() {
    audio?.close();
    audio = null;
}

function startSound() {
    const Context = globalThis.AudioContext || globalThis.webkitAudioContext;
    if (audio || !Context || !prefs.sound) return;
    if (document.documentElement.dataset.page !== "chat") return;

    const [tone, cutoff, level] = MOODS[genre] || MOODS.default;
    audio = new Context();

    const master = audio.createGain();
    master.gain.value = 0.5;
    master.connect(audio.destination);

    for (const [ratio, gain] of [[1, 0.06], [1.5, 0.03], [2.01, 0.015]]) {
        const osc = audio.createOscillator();
        const volume = audio.createGain();
        osc.frequency.value = tone * ratio;
        volume.gain.value = gain;
        osc.connect(volume).connect(master);
        osc.start();
    }

    const buffer = audio.createBuffer(1, audio.sampleRate * 4, audio.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < data.length; i += 1) data[i] = Math.random() * 2 - 1;

    const noise = audio.createBufferSource();
    const filter = audio.createBiquadFilter();
    const volume = audio.createGain();
    noise.buffer = buffer;
    noise.loop = true;
    filter.type = "lowpass";
    filter.frequency.value = cutoff;
    volume.gain.value = level;
    noise.connect(filter).connect(volume).connect(master);
    noise.start();
}

/* Настройки. */

function applyFont() {
    document.documentElement.dataset.font = prefs.font;
}

function toggleRow(label, key, onChange) {
    const row = el("div", "setting-row");
    const caption = el("label", "", label);
    const input = el("input", "toggle");
    input.type = "checkbox";
    input.id = `extra-${key}`;
    caption.htmlFor = input.id;
    input.checked = prefs[key] === true;
    input.addEventListener("change", () => {
        prefs[key] = input.checked;
        save();
        onChange?.();
    });
    row.append(caption, input);
    return row;
}

function buildSettings() {
    const page = byId("page-settings");
    if (!page) return;

    const panel = el("div", "panel settings-panel");
    panel.append(el("h3", "", "Атмосфера"));

    const field = el("div", "field");
    const label = el("label", "", "Шрифт истории");
    const select = el("select");
    select.id = "extra-font";
    label.htmlFor = select.id;

    for (const [value, title] of Object.entries(FONTS)) {
        const option = el("option", "", title);
        option.value = value;
        select.append(option);
    }

    select.value = prefs.font in FONTS ? prefs.font : "sans";
    select.addEventListener("change", () => {
        prefs.font = select.value;
        save();
        applyFont();
    });
    field.append(label, select);

    panel.append(
        field,
        toggleRow("Фоновый звук в игре", "sound", () =>
            prefs.sound ? startSound() : stopSound()
        ),
        toggleRow("Рисовать каждую сцену", "autoImage")
    );
    page.append(panel);
}

export function initializeExtras() {
    applyFont();
    buildSettings();

    document.addEventListener("rpg:chat-state", (event) => {
        const next = event.detail?.genre;

        if (next && next !== genre) {
            genre = next;
            stopSound();
        }
    });

    // Браузер разрешает звук только после касания.
    document.addEventListener("pointerdown", () => {
        startSound();
        audio?.resume();
    });

    document.addEventListener("rpg:page", (event) => {
        if (event.detail?.page !== "chat") {
            stopSound();
            stopSpeech();
        }
    });

    document.addEventListener("visibilitychange", () => {
        if (document.hidden) {
            stopSound();
            stopSpeech();
        }
    });
}
