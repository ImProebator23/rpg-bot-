/**
 * Путь: Бесконечная RPG 4.0
 * Конфигурация клиента, константы и справочники
 */

export const CONFIG = Object.freeze({
    appName: 'Путь: Бесконечная RPG 4.0',
    version: '4.0.0',
    apiBaseUrl: '/api',
    requestTimeoutMs: 20000,
    maxRetries: 2,
    previewMode: true,

    limits: Object.freeze({
        titleMinLength: 3,
        titleMaxLength: 100,
        customPromptMaxLength: 800,
        actionMaxLength: 500,
        pageSize: 15,
        maxMessageHistory: 50
    }),

    genres: Object.freeze({
        fantasy: { id: 'fantasy', title: 'Тёмное фэнтези', icon: 'sparkles', desc: 'Мечи, магия, древние проклятия и руины' },
        scifi: { id: 'scifi', title: 'Научная фантастика', icon: 'zap', desc: 'Космос, кибернетика и неизвестные сигналы' },
        postapoc: { id: 'postapoc', title: 'Постапокалипсис', icon: 'flame', desc: 'Пустоши, радиация, выживание любой ценой' },
        cyberpunk: { id: 'cyberpunk', title: 'Киберпанк', icon: 'cpu', desc: 'Неон, корпорации, хакеры и трущобы' },
        horror: { id: 'horror', title: 'Мистический хоррор', icon: 'skull', desc: 'Лавкрафтовский ужас, тени и безумие' },
        detective: { id: 'detective', title: 'Нуар-детектив', icon: 'search', desc: 'Дождь, сигаретный дым, тайны и предательства' },
        historical: { id: 'historical', title: 'Историческая драма', icon: 'landmark', desc: 'Эпоха открытий, дуэлей и дворцовых интриг' },
        custom: { id: 'custom', title: 'Свой сеттинг', icon: 'pen-tool', desc: 'Собственный мир по вашему описанию' }
    }),

    difficulties: Object.freeze({
        story: { id: 'story', title: 'Повествование', desc: 'Упор на сюжет и развитие персонажей, мягкие проверки' },
        classic: { id: 'classic', title: 'Классика D20', desc: 'Сбалансированные броски кубика, честные последствия' },
        hardcore: { id: 'hardcore', title: 'Хардкор', desc: 'Ошибки фатальны, враги безжалостны, ресурсы ограничены' }
    }),

    themes: Object.freeze([
        { id: 'midnight', name: 'Полночь (Основная)' },
        { id: 'telegram', name: 'Telegram Dark' },
        { id: 'obsidian', name: 'Обсидиан' },
        { id: 'royal', name: 'Королевский пурпур' },
        { id: 'forest', name: 'Изумрудный лес' },
        { id: 'ocean', name: 'Глубокий океан' },
        { id: 'crimson', name: 'Багровая луна' },
        { id: 'light', name: 'Светлый пергамент' }
    ]),

    fonts: Object.freeze([
        { id: 'default', name: 'Системный (Inter / San Francisco)' },
        { id: 'literary', name: 'Литературный с засечками (Lora / Merriweather)' },
        { id: 'mono', name: 'Моноширинный терминал (JetBrains Mono)' }
    ])
});

export function isPreviewMode() {
    return Boolean(CONFIG.previewMode);
}

export function getApiUrl(endpoint = '') {
    const cleanEndpoint = endpoint.startsWith('/') ? endpoint : `/${endpoint}`;
    return `${CONFIG.apiBaseUrl}${cleanEndpoint}`;
}
