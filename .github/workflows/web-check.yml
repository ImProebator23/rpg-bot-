/**
 * Путь: Бесконечная RPG 4.0
 * Главный модуль SPA приложения (роутинг, переключение страниц, инициализация).
 */

import { CONFIG } from './config.js';
import { tg } from './telegram.js';
import { auth } from './auth.js';
import { initializeStoryCreation } from './story-creation.js';
import { initializeStories } from './stories.js';

class AppController {
    constructor() {
        this.currentPage = 'home';
        this.toasts = [];
        this.routes = [
            'home',
            'create',
            'stories',
            'chat',
            'profile',
            'achievements',
            'settings',
            'admin'
        ];
    }

    /**
     * Инициализация веб-приложения.
     */
    async init() {
        try {
            this.setupNavigation();
            this.setupTheme();
            this.setupGlobalEvents();

            // Проверяем авторизацию
            const isAuth = await auth.init();
            this.updateAccountStatusUI(isAuth);

            // Инициализация модулей создания и списков историй
            initializeStoryCreation();
            initializeStories();

            // Обработка начального роута из хеша
            const initialHash = window.location.hash.replace('#', '') || 'home';
            this.navigate(initialHash, false);

            console.log('RPG 4.0 Web Client successfully initialized.');
        } catch (error) {
            console.error('App init error:', error);
            this.showToast('Ошибка инициализации приложения', 'error');
        }
    }

    /**
     * Переход на указанную страницу.
     */
    navigate(pageId, updateHash = true) {
        if (!this.routes.includes(pageId)) {
            pageId = 'home';
        }

        // Защита админки
        if (pageId === 'admin' && !auth.isAdmin()) {
            this.showToast('Доступ к панели администратора запрещён', 'error');
            pageId = 'home';
        }

        this.currentPage = pageId;

        // Переключение контейнеров
        document.querySelectorAll('.page-view').forEach((page) => {
            page.classList.remove('active');
        });

        const activePage = document.getElementById(`page-${pageId}`);
        if (activePage) {
            activePage.classList.add('active');
        }

        // Обновление ссылок меню (десктоп и мобильное)
        document.querySelectorAll('[data-page]').forEach((link) => {
            const target = link.getAttribute('data-page');
            link.classList.toggle('active', target === pageId);
        });

        // Заголовок в Topbar
        const titles = {
            home: 'Главная',
            create: 'Новая история',
            stories: 'Мои истории',
            chat: 'Хроники',
            profile: 'Профиль игрока',
            achievements: 'Достижения',
            settings: 'Настройки',
            admin: 'Управление системой'
        };
        const topbarTitle = document.getElementById('topbar-title');
        if (topbarTitle) {
            topbarTitle.textContent = titles[pageId] || 'Путь: RPG 4.0';
        }

        if (updateHash) {
            window.location.hash = pageId;
        }

        // Обновление Telegram BackButton
        if (pageId === 'home') {
            tg.hideBackButton();
        } else {
            tg.showBackButton(() => this.navigate('home'));
        }

        // Оповещение модулей
        window.dispatchEvent(new CustomEvent('page-changed', { detail: { page: pageId } }));
    }

    /**
     * Настройка навигации по ссылкам data-page.
     */
    setupNavigation() {
        document.addEventListener('click', (e) => {
            const pageLink = e.target.closest('[data-page]');
            if (pageLink) {
                e.preventDefault();
                const pageId = pageLink.getAttribute('data-page');
                this.navigate(pageId);
            }
        });

        window.addEventListener('hashchange', () => {
            const hash = window.location.hash.replace('#', '') || 'home';
            if (hash !== this.currentPage) {
                this.navigate(hash, false);
            }
        });
    }

    /**
     * Установка сохраненной темы.
     */
    setupTheme() {
        const savedTheme = localStorage.getItem('rpg_theme') || CONFIG.defaultTheme;
        this.setTheme(savedTheme);
    }

    setTheme(themeId) {
        document.documentElement.setAttribute('data-theme', themeId);
        localStorage.setItem('rpg_theme', themeId);

        // Обновление Telegram Header Color
        if (themeId === 'light') {
            tg.setHeaderColor('#ffffff');
            tg.setBackgroundColor('#f8f9fa');
        } else {
            tg.setHeaderColor('#0b0e14');
            tg.setBackgroundColor('#0b0e14');
        }
    }

    /**
     * Обновление статуса аккаунта в шапке/сайдбаре.
     */
    updateAccountStatusUI(isAuth) {
        const user = auth.getUser();
        const profileLink = document.getElementById('nav-profile');
        const adminLinks = document.querySelectorAll('.nav-admin-only');

        if (profileLink && user) {
            const nameEl = profileLink.querySelector('.nav-label');
            if (nameEl) nameEl.textContent = user.username || user.first_name || 'Профиль';
        }

        // Отображение админ-панели
        const isAdmin = auth.isAdmin();
        adminLinks.forEach((el) => {
            el.style.display = isAdmin ? 'flex' : 'none';
        });
    }

    /**
     * Система всплывающих уведомлений (Toast).
     */
    showToast(message, type = 'info', duration = 3500) {
        const container = document.getElementById('toast-container');
        if (!container) return;

        const toast = document.createElement('div');
        toast.className = `toast toast-${type}`;
        toast.setAttribute('role', 'alert');
        toast.textContent = message;

        container.appendChild(toast);

        // Вибрация в Telegram
        if (type === 'error') {
            tg.hapticNotification('error');
        } else if (type === 'success') {
            tg.hapticNotification('success');
        }

        setTimeout(() => {
            toast.classList.add('fade-out');
            setTimeout(() => toast.remove(), 300);
        }, duration);
    }

    setupGlobalEvents() {
        // Поддержка системного изменения цветовой темы
        window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => {
            if (!localStorage.getItem('rpg_theme')) {
                this.setTheme(e.matches ? 'midnight' : 'light');
            }
        });
    }
}

export const app = new AppController();

// Старт приложения при готовности DOM
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => app.init());
} else {
    app.init();
}
