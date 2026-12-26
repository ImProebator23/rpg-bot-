"use strict";

// Версия без интернета: страницы игры лежат внутри программы.
const { app, BrowserWindow, Menu, protocol, net, shell } = require("electron");
const path = require("path");
const { pathToFileURL } = require("url");

const ROOT = path.join(__dirname, "web");
const START = "app://game/offline";
const PAGES = { "/": "offline.html", "/offline": "offline.html", "/library": "library.html",
    "/studio": "studio.html", "/world": "world.html" };

protocol.registerSchemesAsPrivileged([
    { scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true } }
]);

function serve(request) {
    const { pathname } = new URL(request.url);
    const file = path.normalize(path.join(ROOT, PAGES[pathname] || decodeURIComponent(pathname)));

    if (!file.startsWith(ROOT + path.sep)) return new Response("Not found", { status: 404 });

    return net.fetch(pathToFileURL(file).toString());
}

function createWindow() {
    const window = new BrowserWindow({
        width: 1280,
        height: 800,
        minWidth: 360,
        minHeight: 560,
        fullscreen: true,
        backgroundColor: "#0b0c14",
        icon: path.join(__dirname, "icon.png"),
        webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true }
    });
    const contents = window.webContents;

    contents.setWindowOpenHandler(({ url }) => {
        if (url.startsWith("https://")) shell.openExternal(url);
        return { action: "deny" };
    });
    contents.on("will-navigate", (event, url) => {
        if (url.startsWith("app://game/")) return;
        event.preventDefault();
        if (url.startsWith("https://")) shell.openExternal(url);
    });
    contents.on("before-input-event", (event, input) => {
        if (input.type === "keyDown" && input.key === "F11") {
            window.setFullScreen(!window.isFullScreen());
            event.preventDefault();
        }
    });
    window.loadURL(START);
}

app.whenReady().then(() => {
    Menu.setApplicationMenu(null);
    protocol.handle("app", serve);
    createWindow();
});
app.on("window-all-closed", () => app.quit());
