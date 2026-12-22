/**
 * Путь: Бесконечная RPG 4.0
 * Главный модуль SPA приложения (роутинг, переключение страниц, темы, настройки, инициализация).
 */

import { CONFIG } from './config.js';
import { tg } from './telegram.js';
import { auth } from './auth.js';
import { initializeStoryCreation } from './story-creation.js';
import { initializeStories } from './stories.js';

class AppController {
    constructor() {
        this.currentPage = 'home';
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
            this.setupSettingsHandlers();
            this.setupGlobalEvents();
            this.setupPreviewStatus();

            // Проверяем авторизацию
            const isAuth = await auth.init();
            this.updateAccountStatusUI(isAuth);

            // Инициализация модулей создания и списков историй
            initializeStoryCreation();
            initializeStories();

            // Отображаем основной интерфейс и скрываем экран загрузки
            const splash = document.getElementById('splash');
            const appEl = document.getElementById('app');
            if (splash) splash.setAttribute('hidden', '');
            if (appEl) appEl.removeAttribute('hidden');

            // Обработка начального роута из хеша
            const initialHash = window.location.hash.replace('#', '') || 'home';
            this.navigate(initialHash, false);

            console.log('RPG 4.0 Web Client successfully initialized.');
        } catch (error) {
            console.error('App init error:', error);
            const splash = document.getElementById('splash');
            const appEl = document.getElementById('app');
            if (splash) splash.setAttribute('hidden', '');
            if (appEl) appEl.removeAttribute('hidden');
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
     * Настройка навигации по ссылкам data-page и кликам на жанры на главной.
     */
    setupNavigation() {
        document.addEventListener('click', (e) => {
            const pageLink = e.target.closest('[data-page]');
            if (pageLink) {
                e.preventDefault();
                const pageId = pageLink.getAttribute('data-page');
                this.navigate(pageId);
                return;
            }

            // Клик по жанру на главной странице ведет в создание с выбранным жанром
            const genreCard = e.target.closest('#home-genres [data-genre], .hero [data-genre]');
            if (genreCard) {
                e.preventDefault();
                const genre = genreCard.getAttribute('data-genre');
                const genreSelect = document.getElementById('story-genre');
                if (genreSelect && genre) {
                    genreSelect.value = genre;
                    genreSelect.dispatchEvent(new Event('change'));
                }
                this.navigate('create');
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

        // Обновление активной карточки темы в настройках
        document.querySelectorAll('.theme-card[data-theme]').forEach((card) => {
            const isMatch = card.getAttribute('data-theme') === themeId;
            card.classList.toggle('active', isMatch);
            card.setAttribute('aria-checked', isMatch ? 'true' : 'false');
        });

        const themeColors = {
            midnight: '#0b0e14',
            telegram: '#17212b',
            obsidian: '#0f0f12',
            royal: '#130d24',
            forest: '#0b1612',
            ocean: '#0b1622',
            crimson: '#180a0e',
            light: '#ffffff'
        };

        const metaThemeColor = document.querySelector('meta[name="theme-color"]');
        if (metaThemeColor && themeColors[themeId]) {
            metaThemeColor.setAttribute('content', themeColors[themeId]);
        }

        if (themeId === 'light') {
            tg.setHeaderColor('#ffffff');
            tg.setBackgroundColor('#f8f9fa');
        } else {
            tg.setHeaderColor(themeColors[themeId] || '#0b0e14');
            tg.setBackgroundColor(themeColors[themeId] || '#0b0e14');
        }
    }

    /**
     * Обработчики страницы настроек (темы, размер шрифта, анимации).
     */
    setupSettingsHandlers() {
        // Выбор темы
        document.addEventListener('click', (e) => {
            const themeCard = e.target.closest('.theme-card[data-theme]');
            if (themeCard) {
                const theme = themeCard.getAttribute('data-theme');
                if (theme) this.setTheme(theme);
            }

            // Переключение размера шрифта
            const fontBtn = e.target.closest('[data-font-size]');
            if (fontBtn) {
                const size = fontBtn.getAttribute('data-font-size');
                this.setFontSize(size);
            }
        });

        // Переключатель анимаций
        const animToggle = document.getElementById('toggle-animations');
        if (animToggle) {
            const savedAnim = localStorage.getItem('rpg_animations') !== 'false';
            animToggle.checked = savedAnim;
            animToggle.addEventListener('change', (e) => {
                document.documentElement.setAttribute('data-animations', e.target.checked ? 'true' : 'false');
                localStorage.setItem('rpg_animations', e.target.checked ? 'true' : 'false');
            });
        }

        // Загрузка сохраненного размера шрифта
        const savedFontSize = localStorage.getItem('rpg_font_size') || 'medium';
        this.setFontSize(savedFontSize);
    }

    setFontSize(size) {
        const sizeMap = {
            small: '14px',
            medium: '16px',
            large: '18px',
            xlarge: '20px'
        };
        const val = sizeMap[size] || '16px';
        document.documentElement.style.setProperty('--game-font-size', val);
        localStorage.setItem('rpg_font_size', size);

        document.querySelectorAll('[data-font-size]').forEach((btn) => {
            btn.classList.toggle('active', btn.getAttribute('data-font-size') === size);
        });
    }

    setupPreviewStatus() {
        const previewEl = document.getElementById('preview-badge');
        if (previewEl) {
            previewEl.hidden = !CONFIG.previewMode;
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
     * Система всплывающих уведомлений (Toast) с ограничением очереди.
     */
    showToast(message, type = 'info', duration = 3500) {
        const container = document.getElementById('toast-container');
        if (!container) return;

        // Ограничиваем количество одновременных сообщений
        while (container.children.length >= 3) {
            container.firstElementChild.remove();
        }

        const toast = document.createElement('div');
        toast.className = `toast toast-${type}`;
        toast.setAttribute('role', 'alert');
        toast.textContent = String(message);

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
