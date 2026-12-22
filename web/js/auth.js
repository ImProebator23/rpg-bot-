/**
 * Путь: Бесконечная RPG 4.0
 * Управление сессией, авторизацией и профилем игрока
 */

import { CONFIG } from './config.js';
import { tg } from './telegram.js';
import { api } from './api.js';

export class AuthController {
    constructor() {
        this.state = {
            initialized: false,
            authenticated: false,
            isPreview: false,
            user: null,
            profile: null,
            settings: null,
            usage: null,
            error: null
        };
        this.listeners = new Set();
    }

    /**
     * Инициализация сессии
     */
    async init() {
        if (this.state.initialized) {
            return this.state;
        }

        const isTestEnv = typeof window !== 'undefined' && (
            Boolean(window.__PLAYWRIGHT_TEST__) ||
            window.location.search.includes('test=true')
        );

        const hasTgInitData = tg.hasInitData();
        const forcePreview = Boolean(CONFIG.previewMode) && !hasTgInitData;

        if (forcePreview || isTestEnv) {
            this.setPreviewState();
            this.state.initialized = true;
            this.notify();
            return this.state;
        }

        try {
            const initData = tg.getInitData();
            if (!initData) {
                this.setPreviewState();
                this.state.initialized = true;
                this.notify();
                return this.state;
            }

            const response = await api.post('/auth/session', { initData });
            if (response && response.user) {
                this.state.authenticated = true;
                this.state.isPreview = false;
                this.state.user = response.user;
                this.state.profile = response.profile || null;
                this.state.settings = response.settings || null;
                this.state.usage = response.usage || null;
            } else {
                this.setPreviewState();
            }
        } catch (err) {
            console.warn('[Auth] Session check failed, falling back to guest mode:', err.message);
            this.setPreviewState();
            this.state.error = err.message;
        } finally {
            this.state.initialized = true;
            this.notify();
        }

        return this.state;
    }

    setPreviewState() {
        const tgUser = tg.getUser();
        this.state.authenticated = true;
        this.state.isPreview = true;
        this.state.user = {
            id: tgUser?.id || 100001,
            username: tgUser?.username || 'traveler_preview',
            firstName: tgUser?.first_name || 'Странник',
            lastName: tgUser?.last_name || '',
            languageCode: tgUser?.language_code || 'ru',
            isPremium: Boolean(tgUser?.is_premium),
            role: 'user'
        };
        this.state.profile = {
            level: 1,
            experience: 0,
            storiesCount: 0,
            messagesCount: 0,
            achievementsCount: 0
        };
        this.state.settings = {
            theme: 'midnight',
            font: 'default',
            fontSize: 'normal',
            animations: true,
            hapticFeedback: true
        };
        this.state.usage = {
            dailyTokensUsed: 0,
            dailyTokensLimit: 100000,
            tokensRemaining: 100000,
            canGenerate: true
        };
    }

    isPreviewMode() {
        return Boolean(this.state.isPreview || CONFIG.previewMode);
    }

    getUser() {
        return this.state.user;
    }

    getProfile() {
        return this.state.profile;
    }

    getSettings() {
        return this.state.settings;
    }

    getUsage() {
        return this.state.usage;
    }

    canPlay() {
        if (this.isPreviewMode()) return true;
        return Boolean(this.state.authenticated && (this.state.usage?.canGenerate ?? true));
    }

    isAdmin() {
        return this.state.user?.role === 'admin';
    }

    async activateInviteCode(code) {
        if (!code || typeof code !== 'string') {
            throw new Error('Укажите корректный инвайт-код');
        }

        if (this.isPreviewMode()) {
            return {
                success: true,
                message: 'Инвайт-код успешно активирован (тестовый режим)',
                bonusTokens: 25000
            };
        }

        const result = await api.post('/auth/invite', { code: code.trim().toUpperCase() });
        await this.refreshProfile();
        return result;
    }

    async refreshProfile() {
        if (this.isPreviewMode()) return this.state.profile;
        try {
            const data = await api.get('/user/profile');
            if (data) {
                this.state.profile = data.profile || this.state.profile;
                this.state.usage = data.usage || this.state.usage;
                this.state.settings = data.settings || this.state.settings;
                this.notify();
            }
        } catch (err) {
            console.error('[Auth] Failed to refresh profile:', err);
        }
        return this.state.profile;
    }

    updateCachedSettings(newSettings) {
        if (!newSettings) return;
        this.state.settings = { ...this.state.settings, ...newSettings };
        this.notify();
    }

    subscribe(callback) {
        if (typeof callback === 'function') {
            this.listeners.add(callback);
        }
        return () => this.listeners.delete(callback);
    }

    notify() {
        for (const listener of this.listeners) {
            try {
                listener(this.state);
            } catch (err) {
                console.error('[Auth] Listener error:', err);
            }
        }
    }
}

export const auth = new AuthController();

export function isPreviewMode() {
    return auth.isPreviewMode();
}

export function getCurrentUser() {
    return auth.getUser();
}

export function isAuthenticated() {
    return auth.state.authenticated;
}
