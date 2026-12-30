"use strict";

/**
 * Звуки «Бункера». Всё синтезируется на месте через WebAudio:
 * файлов нет, интернет не тратится.
 */

const KEY = "path_bunker_volume";

function saved() {
    try {
        const value = Number(localStorage.getItem(KEY) ?? 0.7);
        return value >= 0 && value <= 1 ? value : 0.7;
    } catch {
        return 0.7;
    }
}

export function createSound() {
    let context = null;
    let master = null;
    let noise = null;
    let beds = null;
    let volume = saved();
    let place = null;
    let timer = null;

    /** Браузер разрешает звук только после нажатия — вызывается из него. */
    function wake() {
        const Audio = window.AudioContext || window.webkitAudioContext;
        if (!Audio) return;

        if (!context) {
            context = new Audio();
            master = context.createGain();
            master.gain.value = volume;
            master.connect(context.destination);
            noise = context.createBuffer(1, context.sampleRate * 2, context.sampleRate);
            const data = noise.getChannelData(0);
            for (let i = 0; i < data.length; i += 1) data[i] = Math.random() * 2 - 1;
        }

        if (context.state === "suspended") context.resume().catch(() => {});
    }

    function envelope(start, length, peak) {
        const gain = context.createGain();
        gain.gain.setValueAtTime(0.0001, start);
        gain.gain.exponentialRampToValueAtTime(Math.max(0.0002, peak), start + 0.008);
        gain.gain.exponentialRampToValueAtTime(0.0001, start + length);
        gain.connect(master);
        return gain;
    }

    function tone(frequency, length, { type = "sine", peak = 0.2, at = 0, to = frequency } = {}) {
        const start = context.currentTime + at;
        const source = context.createOscillator();
        source.type = type;
        source.frequency.setValueAtTime(frequency, start);
        source.frequency.exponentialRampToValueAtTime(Math.max(20, to), start + length);
        source.connect(envelope(start, length, peak));
        source.start(start);
        source.stop(start + length + 0.02);
    }

    function hiss(length, frequency, { peak = 0.2, at = 0, type = "lowpass", to = frequency } = {}) {
        const start = context.currentTime + at;
        const source = context.createBufferSource();
        const filter = context.createBiquadFilter();
        source.buffer = noise;
        filter.type = type;
        filter.frequency.setValueAtTime(frequency, start);
        filter.frequency.exponentialRampToValueAtTime(Math.max(30, to), start + length);
        source.connect(filter);
        filter.connect(envelope(start, length, peak));
        source.start(start, Math.random());
        source.stop(start + length + 0.02);
    }

    const clank = (at, peak = 0.16) => {
        tone(620, 0.18, { type: "square", peak: peak * 0.5, at, to: 540 });
        tone(1480, 0.25, { peak: peak * 0.6, at });
        hiss(0.07, 3200, { peak, at, type: "highpass" });
    };
    const notes = (list, step, type = "triangle", peak = 0.18) =>
        list.forEach((note, i) => tone(note, step * 1.6, { type, peak, at: i * step }));

    const SOUNDS = {
        // Шаги по металлу бункера и по щебню наверху.
        step: (gain) => {
            hiss(0.09, 420 + Math.random() * 180, { peak: 0.45 * gain });
            tone(90 + Math.random() * 25, 0.07, { peak: 0.14 * gain });
        },
        gravel: (gain) => hiss(0.16, 2100 + Math.random() * 900, { peak: 0.2 * gain, type: "bandpass" }),
        jump: () => hiss(0.16, 500, { peak: 0.2, to: 1500 }),
        land: () => {
            hiss(0.14, 300, { peak: 0.5 });
            tone(70, 0.14, { peak: 0.3 });
        },
        click: () => tone(720, 0.05, { type: "square", peak: 0.07 }),
        error: () => notes([220, 160], 0.11, "square", 0.09),
        repair: () => [0, 0.38, 0.76].forEach((at) => clank(at)),
        fixed: () => {
            clank(0, 0.2);
            notes([392, 523, 659], 0.09);
        },
        locker: () => {
            clank(0, 0.1);
            hiss(0.5, 1400, { peak: 0.12, at: 0.15, type: "bandpass", to: 500 });
        },
        airlock: () => {
            hiss(1.3, 3500, { peak: 0.3, type: "highpass", to: 700 });
            tone(58, 1.2, { type: "sawtooth", peak: 0.12, to: 40 });
            clank(1.1, 0.22);
        },
        loot: () => {
            [0, 0.12, 0.22, 0.36].forEach((at) => hiss(0.08, 1800, { peak: 0.22, at, type: "bandpass" }));
            notes([660, 880], 0.08, "triangle", 0.12);
        },
        water: () => {
            hiss(0.9, 900, { peak: 0.2, type: "bandpass", to: 2200 });
            [0.1, 0.3, 0.55].forEach((at) => tone(500, 0.12, { at, peak: 0.1, to: 900 }));
        },
        eat: () => [0, 0.22, 0.44].forEach((at) => hiss(0.1, 900, { peak: 0.3, at })),
        cook: () => hiss(1.1, 5200, { peak: 0.12, type: "highpass" }),
        sleep: () => notes([330, 277, 220], 0.35, "sine", 0.1),
        chess: () => [0, 0.3].forEach((at) => tone(260, 0.05, { at, type: "square", peak: 0.1 })),
        train: () => [0, 0.4, 0.8].forEach((at) => clank(at, 0.08)),
        page: () => hiss(0.3, 4200, { peak: 0.12, type: "highpass", to: 1800 }),
        camera: () => {
            hiss(0.7, 2600, { peak: 0.2, type: "bandpass" });
            notes([1200, 900], 0.06, "square", 0.05);
        },
        pills: () => [0, 0.07, 0.15, 0.21].forEach((at) => tone(1900, 0.03, { at, type: "square", peak: 0.05 })),
        garden: () => hiss(0.35, 1500, { peak: 0.2, type: "bandpass", to: 700 }),
        break: () => {
            hiss(0.8, 1200, { peak: 0.4, to: 120 });
            tone(110, 0.7, { type: "sawtooth", peak: 0.2, to: 35 });
        },
        stage: () => [0, 0.55].forEach((at) =>
            tone(520, 0.45, { at, type: "sawtooth", peak: 0.09, to: 780 })),
        alert: () => notes([880, 660, 880], 0.14, "square", 0.08),
        chime: () => notes([784, 988, 1175], 0.1, "sine", 0.15),
        message: () => notes([988, 1319], 0.07, "sine", 0.12),
        win: () => notes([392, 523, 659, 784, 1047], 0.16),
        lose: () => notes([330, 262, 220, 165], 0.3, "sawtooth", 0.09),
        drip: () => tone(900 + Math.random() * 500, 0.09, { peak: 0.05, to: 400 }),
        geiger: () => [0, 0.05, 0.17, 0.2].forEach((at) =>
            hiss(0.012, 4000, { at, peak: 0.12, type: "highpass" }))
    };

    function play(name, gain = 1) {
        if (!context || !volume || context.state !== "running") return;
        SOUNDS[name]?.(gain);
    }

    function silence() {
        for (const node of beds?.nodes || []) {
            try {
                node.stop?.();
                node.disconnect();
            } catch { /* Уже остановлен. */ }
        }
        beds = null;
        place = null;
    }

    /** Постоянный фон: "in" — гул генератора, "dark" — без него, "out" — ветер. */
    function ambient(where) {
        if (!context) return;
        if (where === place) return;
        silence();
        if (!where) return;
        place = where;

        const out = context.createGain();
        const filter = context.createBiquadFilter();
        out.connect(master);
        filter.connect(out);
        const nodes = [out, filter];

        if (where === "out") {
            const wind = context.createBufferSource();
            const sway = context.createOscillator();
            const depth = context.createGain();
            wind.buffer = noise;
            wind.loop = true;
            filter.type = "bandpass";
            filter.frequency.value = 420;
            sway.frequency.value = 0.13;
            depth.gain.value = 260;
            sway.connect(depth);
            depth.connect(filter.frequency);
            out.gain.value = 0.16;
            wind.connect(filter);
            wind.start();
            sway.start();
            nodes.push(wind, sway, depth);
        } else {
            filter.type = "lowpass";
            filter.frequency.value = where === "dark" ? 90 : 220;
            out.gain.value = where === "dark" ? 0.05 : 0.07;
            for (const frequency of where === "dark" ? [38] : [55, 55.6, 110.4]) {
                const hum = context.createOscillator();
                hum.type = "sawtooth";
                hum.frequency.value = frequency;
                hum.connect(filter);
                hum.start();
                nodes.push(hum);
            }
        }

        beds = { nodes };
    }

    return {
        wake,
        play,
        ambient,
        get volume() {
            return volume;
        },
        set volume(value) {
            volume = Math.max(0, Math.min(1, value));
            if (master) master.gain.value = volume;
            try {
                localStorage.setItem(KEY, String(volume));
            } catch { /* Настройка не сохранится — не страшно. */ }
        },
        /** Редкие звуки вокруг: капли внизу, счётчик радиации наверху. */
        start() {
            clearInterval(timer);
            timer = setInterval(() => {
                if (document.hidden || !place || Math.random() > 0.35) return;
                play(place === "out" ? "geiger" : "drip");
            }, 2200);
        },
        stop() {
            clearInterval(timer);
            silence();
        }
    };
}
