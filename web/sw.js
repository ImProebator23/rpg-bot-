"use strict";

/*
 * Сначала всегда сеть, чтобы обновления приходили сразу.
 * Сохранённая копия нужна только без интернета. Ответы API не сохраняются.
 */

const CACHE = "path-rpg-offline-v10";
const FILES = [
    "./offline", "./library", "./library.json", "./css/pages.css",
    "./js/offline.js", "./js/offline-engine.js", "./js/library.js",
    "./js/ui.js", "./js/pwa.js", "./js/page.js", "./js/punctuate.js", "./icon.svg",
    "./studio", "./js/studio.js", "./world", "./world.json", "./js/world.js",
    "./js/globe.js", "./js/depth.js", "./icon-192.png", "./icon-512.png"
];

self.addEventListener("install", (event) => {
    event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(FILES)));
    self.skipWaiting();
});

self.addEventListener("activate", (event) => {
    event.waitUntil(caches.keys()
        .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
        .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
    const request = event.request;
    const url = new URL(request.url);

    if (request.method !== "GET" || url.origin !== self.location.origin) return;

    const saved = FILES.some((file) => new URL(file, self.location).pathname === url.pathname);

    if (saved) {
        event.respondWith(fetch(request).then((response) => {
            if (response.ok) {
                const copy = response.clone();
                caches.open(CACHE).then((cache) => cache.put(url.pathname, copy));
            }
            return response;
        }).catch(() => caches.match(url.pathname)));
    } else if (request.mode === "navigate") {
        // Игра не открылась без сети — показываем офлайн-режим.
        event.respondWith(fetch(request).catch(() =>
            Response.redirect(new URL("./offline", self.location).href)));
    }
});
