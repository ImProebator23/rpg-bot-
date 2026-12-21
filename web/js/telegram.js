"use strict";

let initialized = false;
let hapticEnabled = true;
let backHandler = null;
let closingConfirmationEnabled = false;

const cleanupHandlers = [];

export function getTelegram() {
    return globalThis.Telegram?.WebApp ?? null;
}

export function getInitData() {
    const value = getTelegram()?.initData;

    if (
        typeof value !== "string" ||
        !value ||
        value.length > 16384
    ) {
        return "";
    }

    return value;
}

export function isTelegramApp() {
    return Boolean(getTelegram() && getInitData());
}

export function supportsVersion(version) {
    const telegram = getTelegram();

    if (!telegram?.isVersionAtLeast) {
        return false;
    }

    try {
        return telegram.isVersionAtLeast(version);
    } catch {
        return false;
    }
}

function safely(callback) {
    try {
        return callback();
    } catch {
        return undefined;
    }
}

function setPixels(name, value) {
    if (
        typeof value !== "number" ||
        !Number.isFinite(value) ||
        value < 0
    ) {
        return;
    }

    document.documentElement.style.setProperty(
        name,
        `${Math.round(value)}px`
    );
}

function updateInsets(prefix, insets) {
    if (!insets) {
        return;
    }

    for (const side of ["top", "bottom", "left", "right"]) {
        setPixels(`${prefix}-${side}`, insets[side]);
    }
}

export function updateViewport() {
    const telegram = getTelegram();

    if (!isTelegramApp()) {
        return;
    }

    if (
        Number.isFinite(telegram.viewportHeight) &&
        telegram.viewportHeight > 0
    ) {
        setPixels(
            "--tg-viewport-height",
            telegram.viewportHeight
        );
    }

    if (
        Number.isFinite(telegram.viewportStableHeight) &&
        telegram.viewportStableHeight > 0
    ) {
        setPixels(
            "--tg-viewport-stable-height",
            telegram.viewportStableHeight
        );
    }

    updateInsets(
        "--tg-safe-area-inset",
        telegram.safeAreaInset
    );

    updateInsets(
        "--tg-content-safe-area-inset",
        telegram.contentSafeAreaInset
    );
}

function subscribe(eventName, callback) {
    const telegram = getTelegram();

    if (!telegram?.onEvent) {
        return;
    }

    safely(() => {
        telegram.onEvent(eventName, callback);

        cleanupHandlers.push(() => {
            telegram.offEvent(eventName, callback);
        });
    });
}

function handleBackButton() {
    if (typeof backHandler === "function") {
        backHandler();
    }
}

export function setBackHandler(handler) {
    backHandler = typeof handler === "function"
        ? handler
        : null;

    const telegram = getTelegram();

    if (!isTelegramApp() || !supportsVersion("6.1")) {
        return;
    }

    safely(() => {
        if (backHandler) {
            telegram.BackButton.show();
        } else {
            telegram.BackButton.hide();
        }
    });
}

export function setClosingConfirmation(enabled) {
    const telegram = getTelegram();

    if (!isTelegramApp() || !supportsVersion("6.2")) {
        return;
    }

    const next = enabled === true;

    if (closingConfirmationEnabled === next) {
        return;
    }

    safely(() => {
        if (next) {
            telegram.enableClosingConfirmation();
        } else {
            telegram.disableClosingConfirmation();
        }

        closingConfirmationEnabled = next;
    });
}

export function setHapticEnabled(enabled) {
    hapticEnabled = enabled === true;
}

export function haptic(type = "light") {
    if (
        !hapticEnabled ||
        !isTelegramApp() ||
        !supportsVersion("6.1")
    ) {
        return;
    }

    const feedback = getTelegram()?.HapticFeedback;

    if (!feedback) {
        return;
    }

    safely(() => {
        if (["success", "warning", "error"].includes(type)) {
            feedback.notificationOccurred(type);
            return;
        }

        if (type === "selection") {
            feedback.selectionChanged();
            return;
        }

        const styles = [
            "light",
            "medium",
            "heavy",
            "rigid",
            "soft"
        ];

        feedback.impactOccurred(
            styles.includes(type) ? type : "light"
        );
    });
}

function validColor(color) {
    return typeof color === "string" &&
        /^#[0-9a-f]{6}$/i.test(color);
}

export function syncTelegramColors() {
    if (!isTelegramApp()) {
        return;
    }

    const telegram = getTelegram();
    const styles = getComputedStyle(document.documentElement);

    const background = styles.getPropertyValue("--bg").trim();
    const header = styles.getPropertyValue("--sidebar").trim();

    if (supportsVersion("6.1") && validColor(background)) {
        safely(() => telegram.setBackgroundColor(background));
    }

    if (supportsVersion("6.9") && validColor(header)) {
        safely(() => telegram.setHeaderColor(header));
    }

    if (supportsVersion("7.10") && validColor(header)) {
        safely(() => telegram.setBottomBarColor(header));
    }
}

export function expandTelegram() {
    if (!isTelegramApp()) {
        return;
    }

    safely(() => getTelegram().expand());
}

export function closeTelegram() {
    if (!isTelegramApp()) {
        return false;
    }

    safely(() => getTelegram().close());

    return true;
}

export function notifyTelegramReady() {
    if (isTelegramApp()) {
        safely(() => getTelegram().ready());
    }
}

export function initializeTelegram() {
    if (initialized) {
        return isTelegramApp();
    }

    const telegram = getTelegram();

    if (!telegram || !isTelegramApp()) {
        document.documentElement.dataset.platform = "browser";
        return false;
    }

    initialized = true;

    document.documentElement.dataset.platform = "telegram";

    expandTelegram();
    updateViewport();
    syncTelegramColors();

    subscribe("viewportChanged", updateViewport);
    subscribe("safeAreaChanged", updateViewport);
    subscribe("contentSafeAreaChanged", updateViewport);

    subscribe("themeChanged", () => {
        syncTelegramColors();
    });

    if (supportsVersion("6.1")) {
        safely(() => {
            telegram.BackButton.onClick(handleBackButton);

            cleanupHandlers.push(() => {
                telegram.BackButton.offClick(handleBackButton);
            });
        });
    }

    window.addEventListener("resize", updateViewport);

    cleanupHandlers.push(() => {
        window.removeEventListener("resize", updateViewport);
    });

    notifyTelegramReady();

    return true;
}

export function destroyTelegram() {
    setBackHandler(null);
    setClosingConfirmation(false);

    while (cleanupHandlers.length) {
        const cleanup = cleanupHandlers.pop();
        safely(cleanup);
    }

    initialized = false;
    backHandler = null;
}
