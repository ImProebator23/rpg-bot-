"use strict";

// Окно для игры: грузит сайт, поэтому обновления приходят без пересборки.
const { app, BrowserWindow, Menu, shell } = require("electron");
const path = require("path");

const SITE = "https://rpg-bot-iq7g.onrender.com";
const START = `${SITE}/?app=desktop`;
const RETRY_MS = 5000;

let window = null;
let retry = null;

const isGame = (url) => {
    try {
        return new URL(url).origin === SITE;
    } catch {
        return false;
    }
};

const openOutside = (url) => {
    if (url.startsWith("https://")) shell.openExternal(url);
};

// Бесплатный сервер засыпает: показываем заставку и пробуем снова.
function waitAndRetry() {
    clearTimeout(retry);
    window.loadFile("loading.html");
    retry = setTimeout(() => window.loadURL(START).catch(() => {}), RETRY_MS);
}

function createWindow() {
    window = new BrowserWindow({
        width: 1280,
        height: 800,
        minWidth: 360,
        minHeight: 560,
        fullscreen: true,
        backgroundColor: "#090a10",
        icon: path.join(__dirname, "icon.png"),
        webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true }
    });

    const contents = window.webContents;

    contents.setWindowOpenHandler(({ url }) => {
        openOutside(url);
        return { action: "deny" };
    });
    contents.on("will-navigate", (event, url) => {
        if (isGame(url)) return;
        event.preventDefault();
        openOutside(url);
    });
    contents.on("did-fail-load", (event, code, text, url, isMainFrame) => {
        if (isMainFrame && code !== -3) waitAndRetry();
    });
    contents.on("did-navigate", (event, url, status) => {
        if (isGame(url) && status >= 500) waitAndRetry();
    });
    contents.on("before-input-event", (event, input) => {
        if (input.type === "keyDown" && input.key === "F11") {
            window.setFullScreen(!window.isFullScreen());
            event.preventDefault();
        }
    });
    window.on("closed", () => {
        clearTimeout(retry);
        window = null;
    });

    window.loadFile("loading.html").then(() => window.loadURL(START)).catch(() => {});
}

if (!app.requestSingleInstanceLock()) {
    app.quit();
} else {
    app.on("second-instance", () => window?.focus());
    app.whenReady().then(() => {
        Menu.setApplicationMenu(null);
        createWindow();
    });
    app.on("window-all-closed", () => app.quit());
}
