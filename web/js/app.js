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

        const appElement = document.getElementById('app');
        if (appElement) {
            appElement.removeAttribute('hidden');
        }

        tg.init();

        this.applySavedTheme();
        this.applySavedFont();

        this.bindEvents();

        try {
            await auth.init();
        } catch (err) {
            console.warn('[App] Auth init warning:', err);
        }

        this.updatePreviewBadge();

        storiesController.init();
        storyCreationController.init();

        this.handleRoute();
    }

    bindEvents() {
        window.addEventListener('hashchange', () => this.handleRoute());

        document.addEventListener('click', (event) => {
            const target = event.target.closest('[data-nav]');
            if (!target) return;

            const page = target.getAttribute('data-nav');
            if (page) {
                event.preventDefault();
                this.navigateTo(page);
            }
        });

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

        const navItems = document.querySelectorAll('.bottom-nav__item');
        navItems.forEach((item) => {
            if (item.getAttribute('data-nav') === this.currentPage) {
                item.classList.add('bottom-nav__item--active');
            } else {
                item.classList.remove('bottom-nav__item--active');
            }
        });

        if (this.currentPage === 'home') {
            storiesController.loadRecentStories();
        } else if (this.currentPage === 'stories') {
            storiesController.loadStories();
        } else if (this.currentPage === 'create') {
            storyCreationController.resetForm();
        }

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

        const iconSvg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        iconSvg.setAttribute('class', 'icon toast__icon');
        const iconUse = document.createElementNS('http://www.w3.org/2000/svg', 'use');
        const iconName = type === 'success' ? 'check' : type === 'error' ? 'alert-circle' : 'info';
        iconUse.setAttribute('href', `#icon-${iconName}`);
        iconSvg.appendChild(iconUse);

        const msgSpan = document.createElement('span');
        msgSpan.className = 'toast__message';
        msgSpan.textContent = message || '';

        toast.appendChild(iconSvg);
        toast.appendChild(msgSpan);

        container.appendChild(toast);
        requestAnimationFrame(() => toast.classList.add('toast--visible'));

        setTimeout(() => {
            toast.classList.remove('toast--visible');
            setTimeout(() => toast.remove(), 300);
        }, duration);
    }
}

export const app = new AppController();

if (typeof window !== 'undefined') {
    window.app = app;
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => app.init());
} else {
    app.init();
}
