/**
 * Путь: Бесконечная RPG 4.0
 * Модуль генерации безопасных карточек историй.
 */

import { getGenreTitle } from "./config.js";

function formatRelativeTime(isoString) {
    if (!isoString) return "";
    try {
        const date = new Date(isoString);
        const now = new Date();
        const diffMs = now.getTime() - date.getTime();
        const diffMinutes = Math.floor(diffMs / 60000);

        if (diffMinutes < 1) return "Только что";
        if (diffMinutes < 60) return `${diffMinutes} мин. назад`;

        const diffHours = Math.floor(diffMinutes / 60);
        if (diffHours < 24) return `${diffHours} ч. назад`;

        const diffDays = Math.floor(diffHours / 24);
        if (diffDays === 1) return "Вчера";
        if (diffDays < 7) return `${diffDays} дн. назад`;

        return date.toLocaleDateString("ru-RU", { day: "numeric", month: "short" });
    } catch {
        return "";
    }
}

export function createStoryCard(story, handlers = {}) {
    const card = document.createElement("article");
    card.className = "story-card";
    card.dataset.storyId = story.id;

    // ВЕРХ КАРТОЧКИ: Название и Избранное
    const top = document.createElement("div");
    top.className = "story-card-top";

    const titleLink = document.createElement("a");
    titleLink.className = "story-card-title";
    titleLink.href = "#chat";
    titleLink.textContent = story.title || "Без названия";
    titleLink.addEventListener("click", (e) => {
        e.preventDefault();
        if (handlers.onOpen) handlers.onOpen(story);
    });

    top.append(titleLink);

    // БЕЙДЖИ
    const badges = document.createElement("div");
    badges.className = "story-badges";

    const genreBadge = document.createElement("span");
    genreBadge.className = "badge badge-genre";
    genreBadge.textContent = getGenreTitle(story.genre);
    badges.append(genreBadge);

    const turnsBadge = document.createElement("span");
    turnsBadge.className = "badge";
    turnsBadge.textContent = `${story.total_turns || 0} ходов`;
    badges.append(turnsBadge);

    if (story.is_branch) {
        const branchBadge = document.createElement("span");
        branchBadge.className = "badge badge-branch";
        branchBadge.textContent = "Ветвь";
        badges.append(branchBadge);
    }

    if (story.is_favorite) {
        const favBadge = document.createElement("span");
        favBadge.className = "badge badge-favorite";
        favBadge.textContent = "★";
        badges.append(favBadge);
    }

    // МЕТАДАННЫЕ: Место, игровое время, последнее обновление
    const meta = document.createElement("div");
    meta.className = "story-card-meta";

    if (story.current_location) {
        const loc = document.createElement("div");
        loc.className = "story-meta-row";
        loc.textContent = `📍 ${story.current_location}`;
        meta.append(loc);
    }

    if (story.game_time) {
        const time = document.createElement("div");
        time.className = "story-meta-row";
        time.textContent = `⏳ ${story.game_time}`;
        meta.append(time);
    }

    const updated = document.createElement("div");
    updated.className = "story-meta-row";
    updated.textContent = `Обновлено: ${formatRelativeTime(story.updated_at)}`;
    meta.append(updated);

    // ОПИСАНИЕ (если есть)
    let desc = null;
    if (story.description) {
        desc = document.createElement("p");
        desc.className = "story-card-desc";
        desc.textContent = story.description;
    }

    // НИЖНИЕ ДЕЙСТВИЯ
    const actions = document.createElement("div");
    actions.className = "story-card-actions";

    if (!story.is_deleted) {
        const playBtn = document.createElement("button");
        playBtn.type = "button";
        playBtn.className = "button button-primary";
        playBtn.textContent = story.has_started ? "Продолжить" : "Начать";
        playBtn.addEventListener("click", () => {
            if (handlers.onOpen) handlers.onOpen(story);
        });
        actions.append(playBtn);
    } else {
        const restoreBtn = document.createElement("button");
        restoreBtn.type = "button";
        restoreBtn.className = "button button-secondary";
        restoreBtn.textContent = "Восстановить";
        restoreBtn.addEventListener("click", () => {
            if (handlers.onRestore) handlers.onRestore(story);
        });
        actions.append(restoreBtn);
    }

    // МЕНЮ ЕЩЁ (...)
    const menuWrap = document.createElement("div");
    menuWrap.className = "story-menu-wrap";

    const menuBtn = document.createElement("button");
    menuBtn.type = "button";
    menuBtn.className = "icon-button";
    menuBtn.setAttribute("aria-label", "Действия с историей");
    menuBtn.innerHTML = `<svg class="icon"><use href="#i-more"/></svg>`;

    const dropdown = document.createElement("div");
    dropdown.className = "dropdown-menu";
    dropdown.hidden = true;

    menuBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const willShow = dropdown.hidden;
        document.querySelectorAll(".dropdown-menu").forEach((d) => (d.hidden = true));
        dropdown.hidden = !willShow;
    });

    if (!story.is_deleted) {
        // Переименовать
        const renameItem = document.createElement("button");
        renameItem.type = "button";
        renameItem.className = "dropdown-item";
        renameItem.textContent = "Переименовать";
        renameItem.addEventListener("click", () => {
            dropdown.hidden = true;
            if (handlers.onRename) handlers.onRename(story);
        });
        dropdown.append(renameItem);

        // Избранное
        const favItem = document.createElement("button");
        favItem.type = "button";
        favItem.className = "dropdown-item";
        favItem.textContent = story.is_favorite ? "Убрать из избранного" : "В избранное";
        favItem.addEventListener("click", () => {
            dropdown.hidden = true;
            if (handlers.onToggleFavorite) handlers.onToggleFavorite(story);
        });
        dropdown.append(favItem);

        // Архив
        const archiveItem = document.createElement("button");
        archiveItem.type = "button";
        archiveItem.className = "dropdown-item";
        archiveItem.textContent = story.is_archived ? "Разархивировать" : "В архив";
        archiveItem.addEventListener("click", () => {
            dropdown.hidden = true;
            if (handlers.onToggleArchive) handlers.onToggleArchive(story);
        });
        dropdown.append(archiveItem);

        // Удалить в корзину
        const deleteItem = document.createElement("button");
        deleteItem.type = "button";
        deleteItem.className = "dropdown-item danger";
        deleteItem.textContent = "В корзину";
        deleteItem.addEventListener("click", () => {
            dropdown.hidden = true;
            if (handlers.onDelete) handlers.onDelete(story);
        });
        dropdown.append(deleteItem);
    } else {
        // Окончательно удалить
        const permDeleteItem = document.createElement("button");
        permDeleteItem.type = "button";
        permDeleteItem.className = "dropdown-item danger";
        permDeleteItem.textContent = "Удалить навсегда";
        permDeleteItem.addEventListener("click", () => {
            dropdown.hidden = true;
            if (handlers.onPermanentDelete) handlers.onPermanentDelete(story);
        });
        dropdown.append(permDeleteItem);
    }

    menuWrap.append(menuBtn, dropdown);
    actions.append(menuWrap);

    card.append(top, badges, meta);
    if (desc) card.append(desc);
    card.append(actions);

    return card;
}
