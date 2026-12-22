/**
 * Путь: Бесконечная RPG 4.0
 * Главный контроллер SPA приложения, роутер и синхронизация тем
 */

import { CONFIG } from './config.js';
import { tg } from './telegram.js';
import { auth, isPreviewMode } from './auth.js';
import { storiesController } from './stories.js';
import { storyCreationController } from './story-creation.js';

export class AppController {
    constructor() {
        this.currentPage = null;
        this.toastTimeout = null;
        this.initialized = false;
    }

    /**
     * Точка входа в приложение
     */
    async init() {
        if (this.initialized) return;
        this.initialized = true;

        // Немедленно открываем DOM интерфейс, снимая hidden
        const appElement = document.getElementById('app');
        if (appElement) {
            appElement.removeAttribute('hidden');
        }

        // Инициализация Telegram SDK
        tg.init();

        // Восстановление настроек оформления
        this.applySavedTheme();
        this.applySavedFont();

        // Привязка глобальных слушателей
        this.bindEvents();

        // Запуск авторизации асинхронно
        try {
            await auth.init();
        } catch (err) {
            console.warn('[App] Auth init warning:', err);
        }

        // Настройка бейджа превью
        this.updatePreviewBadge();

        // Инициализация подсистем
        storiesController.init();
        storyCreationController.init();

        // Обработка начального роута
        this.handleRoute();
    }

    bindEvents() {
        // Хеш-роутинг
        window.addEventListener('hashchange', () => this.handleRoute());

        // Глобальный перехват ссылок навигации
        document.addEventListener('click', (event) => {
            const target = event.target.closest('[data-nav]');
            if (!target) return;

            const page = target.getAttribute('data-nav');
            if (page) {
                event.preventDefault();
                this.navigateTo(page);
            }
        });

        // Слушатель изменения состояния авторизации
        auth.subscribe(() => {
            this.updatePreviewBadge();
        });
    }

    handleRoute() {
        const hash = window.location.hash.replace(/^#\/?/, '').trim();
        const validPages = ['home', 'create', 'stories', 'chat', 'profile', 'achievements', 'settings', 'admin'];

        let targetPage = 'home';
        let routeParam = null;

        if (hash) {
            const parts = hash.split('/');
            if (validPages.includes(parts[0])) {
                targetPage = parts[0];
                routeParam = parts[1] || null;
            }
        }

        this.showPage(targetPage, routeParam);
    }

    navigateTo(page, param = null) {
        if (param) {
            window.location.hash = `#${page}/${param}`;
        } else {
            window.location.hash = `#${page}`;
        }
    }

    showPage(pageId, param = null) {
        const pages = document.querySelectorAll('.page');
        pages.forEach((page) => {
            page.classList.remove('page--active');
        });

        const targetPage = document.getElementById(`page-${pageId}`);
        if (targetPage) {
            targetPage.classList.add('page--active');
            this.currentPage = pageId;
            window.scrollTo({ top: 0, behavior: 'instant' });
        } else {
            const homePage = document.getElementById('page-home');
            if (homePage) {
                homePage.classList.add('page--active');
                this.currentPage = 'home';
            }
        }

        // Обновление состояния нижней навигации
        const navItems = document.querySelectorAll('.bottom-nav__item');
        navItems.forEach((item) => {
            if (item.getAttribute('data-nav') === this.currentPage) {
                item.classList.add('bottom-nav__item--active');
            } else {
                item.classList.remove('bottom-nav__item--active');
            }
        });

        // Триггеры для страниц
        if (this.currentPage === 'home') {
            storiesController.loadRecentStories();
        } else if (this.currentPage === 'stories') {
            storiesController.loadStories();
        } else if (this.currentPage === 'create') {
            storyCreationController.resetForm();
        }

        // Кнопка назад в Telegram WebApp
        if (this.currentPage !== 'home') {
            tg.showBackButton(() => this.navigateTo('home'));
        } else {
            tg.hideBackButton();
        }
    }

    updatePreviewBadge() {
        const badge = document.getElementById('preview-badge');
        if (!badge) return;

        if (isPreviewMode()) {
            badge.removeAttribute('hidden');
        } else {
            badge.setAttribute('hidden', '');
        }
    }

    applySavedTheme() {
        try {
            const savedTheme = localStorage.getItem('rpg_theme') || 'midnight';
            document.documentElement.setAttribute('data-theme', savedTheme);
        } catch (_) {}
    }

    applySavedFont() {
        try {
            const savedFont = localStorage.getItem('rpg_font') || 'default';
            document.documentElement.setAttribute('data-font', savedFont);
        } catch (_) {}
    }

    showToast(message, type = 'info', duration = 3000) {
        const container = document.getElementById('toast-container');
        if (!container) return;

        const toast = document.createElement('div');
        toast.className = `toast toast--${type}`;

        const iconName = type === 'success' ? 'check' : type === 'error' ? 'alert-circle' : 'info';
        toast.innerHTML = `
            <svg class="icon toast__icon"><use href="#icon-${iconName}"></use></svg>
            <span class="toast__message">${this.escapeHtml(message)}</span>
        `;

        container.appendChild(toast);
        requestAnimationFrame(() => toast.classList.add('toast--visible'));

        setTimeout(() => {
            toast.classList.remove('toast--visible');
            setTimeout(() => toast.remove(), 300);
        }, duration);
    }

    escapeHtml(str) {
        if (!str) return '';
        const div = document.createElement('div');
        div.textContent = str;
        return div.innerHTML;
    }
}

export const app = new AppController();

if (typeof window !== 'undefined') {
    window.app = app;
}

// Автоматический старт при готовности DOM
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => app.init());
} else {
    app.init();
}
