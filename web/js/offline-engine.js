"use strict";

/**
 * Рассказчик без интернета: разбирает действие по словам, бросает d20
 * и собирает ответ из заготовок выбранного мира. Это не ИИ.
 */

const KINDS = [
    ["attack", /атак|удар|бью|бить|сраж|стреля|напад|убить|драк|руб/],
    ["talk", /говор|спрос|поговор|убед|договор|перегов|крича|скаж|приказ/],
    ["stealth", /крад|тихо|прокра|спрят|скрыт|незамет|подслуш|шпион/],
    ["rest", /отдых|спать|сплю|лечь|привал|лечит|перевяз|восстанов/],
    ["trade", /купи|прода|торг|нанять|заплат|обмен/],
    ["flee", /бежать|бегу|убег|отступ|уйти|сбеж/],
    ["magic", /маг|заклин|колд|чар|силу|прибор|взлом/],
    ["explore", /осмотр|искать|ищу|исслед|иду|идти|открыт|читать|проверить|посмотр/]
];

const WHO = ["незнакомец в плаще", "старый знакомый", "гонец", "стражник", "торговка", "раненый разведчик"];
const TWIST = [
    "Вдалеке слышен сигнал тревоги.",
    "Ты замечаешь свежие следы.",
    "Кто-то явно наблюдает за тобой.",
    "Погода резко меняется.",
    "До тебя доходит тревожный слух.",
    "Под ногами обнаруживается потайной знак."
];
const FINDS = ["карта с пометками", "запечатанное письмо", "ключ без замка", "фляга", "старая монета", "пропуск"];

const OUTCOMES = {
    attack: [
        "Удар уходит в пустоту, и противник отвечает.",
        "Схватка тяжёлая: ты держишься, но платишь за это.",
        "Ты берёшь верх и заставляешь врага отступить.",
        "Блестящий натиск: противник разбит, и об этом заговорят."
    ],
    talk: [
        "Разговор идёт скверно: тебя поняли совсем не так.",
        "Тебя выслушали, но ждут доказательств.",
        "Слова попали в цель: тебе готовы помочь.",
        "Ты говоришь так, что у тебя появляется верный союзник."
    ],
    stealth: [
        "Тебя замечают в самый неподходящий миг.",
        "Ты проходишь, но оставляешь след.",
        "Никто тебя не видит, и ты узнаёшь нужное.",
        "Ты растворяешься в тени и подслушиваешь тайну целиком."
    ],
    rest: [
        "Отдых прерван: кто-то рядом.",
        "Короткая передышка возвращает немного сил.",
        "Ты хорошо отдыхаешь и приходишь в себя.",
        "Редкий спокойный час: силы вернулись полностью."
    ],
    trade: [
        "Тебя пытаются обмануть, и часть денег пропадает.",
        "Сделка так себе: дорого, но честно.",
        "Ты выторговываешь хорошую цену.",
        "Удачнейшая сделка: выгода и новый полезный знакомый."
    ],
    flee: [
        "Путь отхода перекрыт, приходится пробиваться.",
        "Ты уходишь, потеряв часть снаряжения.",
        "Ты отрываешься от погони.",
        "Ты исчезаешь так ловко, что погоня идёт по ложному следу."
    ],
    magic: [
        "Сила выходит из-под контроля и бьёт по тебе.",
        "Получается лишь наполовину.",
        "Всё срабатывает, как задумано.",
        "Результат превосходит ожидания."
    ],
    explore: [
        "Поиски приводят в ловушку.",
        "Кое-что проясняется, но не всё.",
        "Ты находишь важную зацепку.",
        "Ты открываешь то, что скрывали годами."
    ],
    other: [
        "Затея оборачивается против тебя.",
        "Получается, но с осложнениями.",
        "Всё идёт по твоему плану.",
        "Успех, о котором ты и не мечтал."
    ]
};

export const CHOICES = ["Осмотреться вокруг", "Заговорить с местными", "Напасть первым", "Сделать привал"];

export function kindOf(action) {
    const value = action.toLowerCase();

    return KINDS.find(([, pattern]) => pattern.test(value))?.[0] || "other";
}

function pick(list, random) {
    return list[Math.floor(random() * list.length) % list.length];
}

export function begin(genre, hero, random = Math.random) {
    const state = {
        genre: genre.code, hero: hero || "Странник", turn: 0, hp: 10, gold: 20, fame: 0,
        items: [], place: pick(genre.places, random),
        faction: pick(genre.factions, random), log: []
    };

    state.log.push({
        mine: false,
        text: `Мир: ${genre.title}. Ты — ${state.hero}. Место: ${state.place}.\n` +
            `Здесь всем заправляют ${state.faction}, и тебе это скоро придётся учесть. ` +
            `К тебе подходит ${pick(WHO, random)}. Что будешь делать?`
    });

    return state;
}

export function play(state, genre, action, random = Math.random) {
    const clean = action.trim().slice(0, 300);
    if (!clean || state.hp <= 0) return state;

    const kind = kindOf(clean);
    const roll = 1 + Math.floor(random() * 20);
    const total = roll + Math.min(3, Math.floor(state.fame / 5));
    const tier = total <= 5 ? 0 : total <= 10 ? 1 : total <= 17 ? 2 : 3;
    const lines = [`🎲 ${roll}. ${OUTCOMES[kind][tier]}`];

    state.turn += 1;
    state.log.push({ mine: true, text: clean });

    if (tier === 0) {
        const harm = kind === "rest" ? 1 : 3;
        state.hp -= harm;
        if (kind === "trade") state.gold = Math.max(0, state.gold - 5);
        lines.push(`Здоровье −${harm}.`);
    } else if (kind === "rest") {
        state.hp = tier === 3 ? 10 : Math.min(10, state.hp + tier * 2);
    } else if (tier === 1 && kind === "attack") {
        state.hp -= 1;
        lines.push("Здоровье −1.");
    } else if (tier >= 2) {
        state.fame += tier - 1;

        if (kind === "explore") {
            const found = pick(FINDS, random);
            if (!state.items.includes(found)) state.items.push(found);
            lines.push(`Находка: ${found}.`);
        } else if (kind === "talk") {
            lines.push(`На твоей стороне теперь ${pick(genre.allies, random).toLowerCase()}.`);
        } else {
            const gain = tier * 4;
            state.gold += gain;
            lines.push(`${genre.money}: +${gain}.`);
        }
    }

    if (kind === "flee" || kind === "explore") {
        state.place = pick(genre.places, random);
        lines.push(`Теперь ты здесь: ${state.place}.`);
    }

    if (state.hp <= 0) {
        lines.push("Силы оставили тебя. Это конец приключения — можно начать новое.");
    } else {
        lines.push(`${pick(TWIST, random)} Рядом ${pick(WHO, random)}.`);
    }

    state.log.push({ mine: false, text: lines.join(" ") });
    state.log = state.log.slice(-60);

    return state;
}

export function advise(state, genre) {
    return [
        state.hp <= 4
            ? "Лекарь: ты ранен, сделай привал."
            : "Лекарь: силы есть, можно рисковать.",
        state.gold < 10
            ? "Казначей: денег мало, ищи выгодную сделку."
            : `Казначей: в кошеле ${state.gold}.`,
        state.fame < 5
            ? "Советник: поговори с людьми, тебя пока никто не знает."
            : "Советник: о тебе говорят, это даёт бонус к кубику.",
        `Разведчик: в этих краях сильны ${genre.factions[0]}.`
    ].join("\n");
}
