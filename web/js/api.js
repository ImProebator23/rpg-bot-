"use strict";

import {
    CONFIG,
    createRequestId,
    getApiOrigin,
    isPreviewMode
} from "./config.js";

import {
    getInitData
} from "./telegram.js";

import {
    getWebToken,
    setWebToken
} from "./webtoken.js";

const activeOperations = new Map();

const RETRYABLE_STATUSES = new Set([
    408,
    502,
    503,
    504
]);

const ERROR_MESSAGES = Object.freeze({
    PREVIEW_MODE:
        "Сейчас используется режим предпросмотра.",

    TELEGRAM_REQUIRED:
        "Открой игру через Telegram.",

    NETWORK_ERROR:
        "Не удалось подключиться к игровому серверу.",

    OFFLINE:
        "Нет подключения к интернету.",

    TIMEOUT:
        "Сервер не успел ответить. Проверь состояние операции.",

    ABORTED:
        "Запрос отменён.",

    INVALID_RESPONSE:
        "Сервер вернул некорректный ответ.",

    INVALID_ENDPOINT:
        "Некорректный адрес запроса.",

    REQUEST_IN_PROGRESS:
        "Эта операция уже выполняется.",

    RATE_LIMITED:
        "Слишком много запросов. Подожди немного.",

    ACCESS_DENIED:
        "Недостаточно прав доступа.",

    ACCESS_REQUIRED:
        "Необходимо активировать приглашение.",

    USER_BLOCKED:
        "Доступ к игре ограничен.",

    MAINTENANCE:
        "Сейчас проводятся технические работы.",

    MAINTENANCE_MODE:
        "Сейчас проводятся технические работы.",

    STATE_CONFLICT:
        "История уже изменилась. Необходимо обновить данные.",

    STORY_NOT_FOUND:
        "История не найдена.",

    STORY_LIMIT:
        "Достигнут лимит историй.",

    TURN_IN_PROGRESS:
        "Предыдущий ход ещё обрабатывается.",

    TURN_EXPIRED:
        "Время обработки хода истекло.",

    AI_DISABLED:
        "Генерация ответов временно отключена.",

    AI_MODEL_NOT_CONFIGURED:
        "Игровая модель пока не настроена.",

    INTERNAL_ERROR:
        "Внутренняя ошибка сервера. Попробуй позже."
});

export class APIError extends Error {
    constructor(
        code,
        message,
        status = 0,
        requestId = null,
        retryable = false
    ) {
        super(message);

        this.name = "APIError";
        this.code = code;
        this.status = status;
        this.requestId = requestId;
        this.retryable = retryable;
    }
}

export function getErrorMessage(error) {
    if (error instanceof APIError) {
        return error.message;
    }

    return "Не удалось выполнить операцию. Попробуй ещё раз.";
}

function localError(code, retryable = false) {
    return new APIError(
        code,
        ERROR_MESSAGES[code] ?? "Ошибка запроса.",
        0,
        null,
        retryable
    );
}

function buildUrl(path, query = null) {
    if (
        typeof path !== "string" ||
        !path.startsWith("/api/") ||
        path.includes("\\") ||
        path.includes("?") ||
        path.includes("#") ||
        path.includes("..") ||
        /[\u0000-\u0020]/.test(path)
    ) {
        throw localError("INVALID_ENDPOINT");
    }

    const origin = getApiOrigin();
    const url = new URL(path, origin);

    if (
        url.origin !== origin ||
        !url.pathname.startsWith("/api/")
    ) {
        throw localError("INVALID_ENDPOINT");
    }

    if (query) {
        for (const [key, value] of Object.entries(query)) {
            if (value === undefined || value === null) {
                continue;
            }

            if (!["string", "number", "boolean"].includes(typeof value)) {
                throw localError("INVALID_ENDPOINT");
            }

            url.searchParams.set(key, String(value));
        }
    }

    return url;
}

function serverError(response, payload) {
    const status = response.status;

    const serverCode = payload?.error?.code;

    const code = (
        typeof serverCode === "string" &&
        /^[A-Z0-9_]{1,80}$/.test(serverCode)
    )
        ? serverCode
        : `HTTP_${status}`;

    const requestId = typeof payload?.request_id === "string"
        ? payload.request_id
        : null;

    let message = ERROR_MESSAGES[code];

    if (!message && status === 401) {
        message = "Сессия истекла. Открой игру заново через Telegram.";
    }

    if (!message && status === 429) {
        message = "Достигнут лимит запросов. Подожди немного.";
    }

    if (!message && status >= 500) {
        message = "Игровой сервер временно недоступен.";
    }

    const serverMessage = payload?.error?.message;

    // Ключ входа из браузера устарел: забываем его и предлагаем войти.
    if (code === "WEB_SESSION_EXPIRED") {
        setWebToken("");
        message = "Вход устарел. Обнови страницу и войди заново.";
    }

    // Ошибки ИИ сервер объясняет сам, в том числе при статусах 5xx.
    if (
        (!message || code.startsWith("AI_")) &&
        status >= 400 &&
        (status < 500 || code.startsWith("AI_")) &&
        typeof serverMessage === "string" &&
        serverMessage.length > 0 &&
        serverMessage.length <= 400 &&
        !/[<>{}]/.test(serverMessage)
    ) {
        message = serverMessage;
    }

    if (!message) {
        message = "Не удалось выполнить запрос.";
    }

    // Код помогает понять причину по одному снимку экрана.
    if (code.startsWith("AI_") || status >= 500) {
        message = `${message} [${code}]`;
    }

    return new APIError(
        code,
        message,
        status,
        requestId,
        RETRYABLE_STATUSES.has(status)
    );
}

function wait(milliseconds, signal) {
    return new Promise((resolve, reject) => {
        if (signal?.aborted) {
            reject(localError("ABORTED"));
            return;
        }

        const timer = setTimeout(() => {
            signal?.removeEventListener("abort", cancel);
            resolve();
        }, milliseconds);

        function cancel() {
            clearTimeout(timer);
            reject(localError("ABORTED"));
        }

        signal?.addEventListener("abort", cancel, {
            once: true
        });
    });
}

async function performRequest(path, options) {
    if (isPreviewMode()) {
        throw localError("PREVIEW_MODE");
    }

    if (navigator.onLine === false) {
        throw localError("OFFLINE");
    }

    const {
        method,
        query,
        body,
        timeout,
        signal,
        requestId,
        download
    } = options;

    const initData = getInitData();

    const webToken = initData ? "" : getWebToken();

    if (!initData && !webToken) {
        throw localError("TELEGRAM_REQUIRED");
    }

    if (signal?.aborted) {
        throw localError("ABORTED");
    }

    const url = buildUrl(path, query);
    const controller = new AbortController();

    let timedOut = false;

    const headers = new Headers({
        "Accept": download
            ? "application/json, text/plain"
            : "application/json",

        ...(initData
            ? { "X-Telegram-Init-Data": initData }
            : { "Authorization": `Bearer ${webToken}` }),
        "X-Request-ID": requestId
    });

    const requestOptions = {
        method,
        headers,
        credentials: "omit",
        cache: "no-store",
        redirect: "error",
        referrerPolicy: "no-referrer",
        signal: controller.signal
    };

    if (body !== undefined) {
        headers.set("Content-Type", "application/json");
        requestOptions.body = JSON.stringify(body);
    }

    const cancel = () => controller.abort();

    signal?.addEventListener("abort", cancel, {
        once: true
    });

    const timer = setTimeout(() => {
        timedOut = true;
        controller.abort();
    }, timeout);

    try {
        const response = await fetch(url, requestOptions);

        if (download && response.ok) {
            const type = response.headers.get("content-type") ?? "";

            if (
                !type.includes("application/json") &&
                !type.includes("text/plain")
            ) {
                throw localError("INVALID_RESPONSE");
            }

            return await response.blob();
        }

        let payload = null;

        const contentType = response.headers.get("content-type") ?? "";

        if (contentType.includes("application/json")) {
            try {
                payload = await response.json();
            } catch (error) {
                if (controller.signal.aborted) {
                    throw error;
                }

                if (response.ok) {
                    throw localError("INVALID_RESPONSE");
                }
            }
        }

        if (!response.ok) {
            throw serverError(response, payload);
        }

        if (
            !payload ||
            payload.success !== true ||
            !Object.prototype.hasOwnProperty.call(payload, "data")
        ) {
            throw localError("INVALID_RESPONSE");
        }

        return payload.data;

    } catch (error) {
        if (error instanceof APIError) {
            throw error;
        }

        if (timedOut) {
            throw localError("TIMEOUT", true);
        }

        if (signal?.aborted || controller.signal.aborted) {
            throw localError("ABORTED");
        }

        if (navigator.onLine === false) {
            throw localError("OFFLINE");
        }

        throw localError("NETWORK_ERROR", true);

    } finally {
        clearTimeout(timer);
        signal?.removeEventListener("abort", cancel);
    }
}

export async function request(path, options = {}) {
    const method = String(options.method ?? "GET").toUpperCase();

    if (!["GET", "POST", "PATCH", "DELETE"].includes(method)) {
        throw localError("INVALID_ENDPOINT");
    }

    if (method === "GET" && options.body !== undefined) {
        throw localError("INVALID_ENDPOINT");
    }

    const requestId = createRequestId();

    const timeout = Number.isFinite(options.timeout)
        ? Math.max(1000, options.timeout)
        : CONFIG.network.requestTimeout;

    const desiredAttempts = Number.isInteger(options.attempts)
        ? options.attempts
        : CONFIG.network.readAttempts;

    const attempts = method === "GET"
        ? Math.min(3, Math.max(1, desiredAttempts))
        : 1;

    let lastError = null;

    for (let attempt = 1; attempt <= attempts; attempt++) {
        try {
            return await performRequest(path, {
                method,
                query: options.query,
                body: options.body,
                signal: options.signal,
                timeout,
                requestId,
                download: options.download === true
            });

        } catch (error) {
            lastError = error;

            const canRetry = (
                error instanceof APIError &&
                error.retryable &&
                attempt < attempts &&
                !options.signal?.aborted
            );

            if (!canRetry) {
                throw error;
            }

            const delay = Math.min(
                CONFIG.network.maximumRetryDelay,
                CONFIG.network.retryDelay * (2 ** (attempt - 1))
            );

            if (typeof options.onRetry === "function") {
                options.onRetry({
                    attempt,
                    nextAttempt: attempt + 1,
                    maximumAttempts: attempts,
                    delay
                });
            }

            await wait(delay, options.signal);
        }
    }

    throw lastError ?? localError("NETWORK_ERROR");
}

export function isOperationActive(key) {
    return activeOperations.has(key);
}

export function runExclusive(key, operation) {
    if (activeOperations.has(key)) {
        return Promise.reject(
            localError("REQUEST_IN_PROGRESS")
        );
    }

    const task = Promise.resolve()
        .then(operation)
        .finally(() => {
            if (activeOperations.get(key) === task) {
                activeOperations.delete(key);
            }
        });

    activeOperations.set(key, task);

    return task;
}

export const api = Object.freeze({
    get(path, query = null, options = {}) {
        return request(path, {
            ...options,
            method: "GET",
            query
        });
    },

    post(path, body = {}, options = {}) {
        return request(path, {
            ...options,
            method: "POST",
            body
        });
    },

    patch(path, body, options = {}) {
        return request(path, {
            ...options,
            method: "PATCH",
            body
        });
    },

    delete(path, body = undefined, options = {}) {
        return request(path, {
            ...options,
            method: "DELETE",
            body
        });
    },

    download(path, query = null, options = {}) {
        return request(path, {
            ...options,
            method: "GET",
            query,
            download: true,
            attempts: 1,
            timeout: CONFIG.network.downloadTimeout
        });
    }
});
