/**
 * Путь: Бесконечная RPG 4.0
 * Клиентский HTTP API транспорт с поддержкой подписи Telegram, повторов и блокировок
 */

import { CONFIG, getApiUrl } from './config.js';
import { tg } from './telegram.js';

export class ApiError extends Error {
    constructor(message, status = 0, code = 'API_ERROR', details = null) {
        super(message);
        this.name = 'ApiError';
        this.status = status;
        this.code = code;
        this.details = details;
    }
}

export class ApiClient {
    constructor() {
        this.exclusiveLocks = new Set();
    }

    /**
     * Основной метод выполнения HTTP-запроса
     */
    async request(endpoint, options = {}) {
        const url = getApiUrl(endpoint);
        const method = (options.method || 'GET').toUpperCase();
        const timeoutMs = options.timeout || CONFIG.requestTimeoutMs;
        const maxRetries = method === 'GET' ? (options.retries ?? CONFIG.maxRetries) : 0;

        const headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'X-Request-ID': this.generateRequestId(),
            ...(options.headers || {})
        };

        const initData = tg.getInitData();
        if (initData) {
            headers['X-Telegram-Init-Data'] = initData;
        }

        let attempt = 0;
        let lastError = null;

        while (attempt <= maxRetries) {
            const controller = new AbortController();
            const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

            try {
                const response = await fetch(url, {
                    method,
                    headers,
                    body: options.body ? (typeof options.body === 'string' ? options.body : JSON.stringify(options.body)) : undefined,
                    signal: controller.signal,
                    cache: "no-store"
                });

                clearTimeout(timeoutId);

                let data = null;
                const contentType = response.headers.get('content-type') || '';
                if (contentType.includes('application/json')) {
                    data = await response.json();
                } else {
                    const text = await response.text();
                    data = text ? { raw: text } : {};
                }

                if (!response.ok) {
                    const errorMsg = data?.error?.message || data?.message || `Ошибка сервера (${response.status})`;
                    const errorCode = data?.error?.code || `HTTP_${response.status}`;
                    throw new ApiError(errorMsg, response.status, errorCode, data?.error?.details || null);
                }

                return data;
            } catch (err) {
                clearTimeout(timeoutId);

                if (err.name === 'AbortError') {
                    lastError = new ApiError('Превышено время ожидания ответа сервера', 408, 'TIMEOUT');
                } else if (err instanceof ApiError) {
                    lastError = err;
                    if (err.status >= 400 && err.status < 500) {
                        break;
                    }
                } else {
                    lastError = new ApiError(err.message || 'Ошибка сети', 0, 'NETWORK_ERROR');
                }

                attempt += 1;
                if (attempt <= maxRetries) {
                    await new Promise((resolve) => setTimeout(resolve, attempt * 600));
                }
            }
        }

        throw lastError;
    }

    async get(endpoint, options = {}) {
        return this.request(endpoint, { ...options, method: 'GET' });
    }

    async post(endpoint, body, options = {}) {
        return this.request(endpoint, { ...options, method: 'POST', body });
    }

    async put(endpoint, body, options = {}) {
        return this.request(endpoint, { ...options, method: 'PUT', body });
    }

    async patch(endpoint, body, options = {}) {
        return this.request(endpoint, { ...options, method: 'PATCH', body });
    }

    async delete(endpoint, options = {}) {
        return this.request(endpoint, { ...options, method: 'DELETE' });
    }

    /**
     * Предотвращает дублирование параллельных одинаковых действий
     */
    async runExclusive(lockKey, action) {
        if (this.exclusiveLocks.has(lockKey)) {
            console.warn(`[Api] Action locked: ${lockKey}`);
            return null;
        }

        this.exclusiveLocks.add(lockKey);
        try {
            return await action();
        } finally {
            this.exclusiveLocks.delete(lockKey);
        }
    }

    generateRequestId() {
        return `req_${Date.now().toString(36)}_${Math.random().toString(36).substring(2, 7)}`;
    }
}

export const api = new ApiClient();
