/**
 * Путь: Бесконечная RPG 4.0
 * Главный контроллер списка историй, папок, поиска и действий.
 */

import { api } from "./api.js";
import { canPlay } from "./auth.js";
import { isPreviewMode } from "./config.js";
import { showToast, navigate, getCurrentFolder } from "./app.js";
import { createStoryCard } from "./story-cards.js";
import {
    openRenameDialog,
    openDeleteDialog,
    openPermanentDeleteDialog
} from "./story-dialogs.js";

let storiesState = {
    folder: "active",
    search: "",
    items: [],
    total: 0,
    offset: 0,
    limit: 30,
    hasMore: false,
    loading: false
};

let searchDebounceTimer = null;

function getEmptyMessage(folder) {
    switch (folder) {
        case "favorites":
            return "В избранном пока ничего нет. Добавляйте сюда важные истории.";
        case "archive":
            return "В архиве пока пусто. Здесь хранятся завершённые приключения.";
        case "trash":
            return "Корзина пуста. Удалённые истории хранятся 7 дней.";
        default:
            return "Здесь появятся ваши активные истории.";
    }
}

function renderEmptyState(container, titleText, descText) {
    container.textContent = "";
    const panel = document.createElement("div");
    panel.className = "panel empty-state";

    panel.innerHTML = `<svg class="icon"><use href="#i-book"/></svg>`;

    const h3 = document.createElement("h3");
    h3.textContent = titleText;

    const p = document.createElement("p");
    p.textContent = descText;

    panel.append(h3, p);

    if (storiesState.folder === "active") {
        const createBtn = document.createElement("a");
        createBtn.className = "button button-secondary";
        createBtn.href = "#create";
        createBtn.textContent = "Создать историю";
        panel.append(createBtn);
    }

    container.append(panel);
}

function renderStories(append = false) {
    const list = document.getElementById("stories-list");
    const loadMoreBtn = document.getElementById("stories-load-more");

    if (!list) return;

    if (!append) {
        list.textContent = "";
    }

    if (storiesState.items.length === 0) {
        renderEmptyState(list, "Историй пока нет", getEmptyMessage(storiesState.folder));
        if (loadMoreBtn) loadMoreBtn.hidden = true;
        return;
    }

    const handlers = {
        onOpen: (story) => {
            document.documentElement.dataset.activeStory = story.id;
            navigate("chat");
        },
        onToggleFavorite: async (story) => {
            try {
                const res = await api.patch(`/api/stories/${story.id}/favorite`, {
                    enabled: !story.is_favorite
                });
                story.is_favorite = res.story?.is_favorite ?? !story.is_favorite;
                showToast(story.is_favorite ? "Добавлено в избранное" : "Удалено из избранного", "info");
                loadStories({ reset: true });
            } catch (err) {
                showToast(err.message || "Ошибка обновления", "error");
            }
        },
        onToggleArchive: async (story) => {
            try {
                const res = await api.patch(`/api/stories/${story.id}/archive`, {
                    enabled: !story.is_archived
                });
                story.is_archived = res.story?.is_archived ?? !story.is_archived;
                showToast(story.is_archived ? "История архивирована" : "История разархивирована", "info");
                loadStories({ reset: true });
            } catch (err) {
                showToast(err.message || "Ошибка обновления", "error");
            }
        },
        onRename: (story) => {
            openRenameDialog(story, async (newTitle) => {
                await api.patch(`/api/stories/${story.id}/title`, { title: newTitle });
                showToast("Название обновлено", "success");
                loadStories({ reset: true });
            });
        },
        onDelete: (story) => {
            openDeleteDialog(story, async () => {
                await api.delete(`/api/stories/${story.id}`);
                showToast("История перемещена в корзину", "info");
                loadStories({ reset: true });
            });
        },
        onRestore: async (story) => {
            try {
                await api.post(`/api/stories/${story.id}/restore`, {});
                showToast("История восстановлена", "success");
                loadStories({ reset: true });
            } catch (err) {
                showToast(err.message || "Ошибка восстановления", "error");
            }
        },
        onPermanentDelete: (story) => {
            openPermanentDeleteDialog(story, async () => {
                await api.delete(`/api/stories/${story.id}/permanent`, { confirmed: true });
                showToast("История окончательно удалена", "info");
                loadStories({ reset: true });
            });
        }
    };

    storiesState.items.forEach((story) => {
        list.append(createStoryCard(story, handlers));
    });

    if (loadMoreBtn) {
        loadMoreBtn.hidden = !storiesState.hasMore;
    }
}

async function loadRecentStories() {
    const container = document.getElementById("recent-stories");
    if (!container || isPreviewMode() || !canPlay()) return;

    try {
        const data = await api.get("/api/stories", { folder: "active", limit: 3 });
        const items = data?.items || [];
        if (items.length === 0) return;

        container.className = "story-list";
        container.replaceChildren(
            ...items.slice(0, 3).map((story) =>
                createStoryCard(story, {
                    onOpen: (selected) => {
                        document.documentElement.dataset.activeStory = selected.id;
                        navigate("chat");
                    }
                })
            )
        );
    } catch (error) {
        showToast(error.message || "Не удалось загрузить истории", "error");
    }
}

export async function loadStories({ reset = false } = {}) {
    if (storiesState.loading) return;

    if (reset) {
        storiesState.offset = 0;
        storiesState.items = [];
    }

    if (isPreviewMode()) {
        renderStories();
        return;
    }

    storiesState.loading = true;

    try {
        const query = {
            folder: storiesState.folder,
            limit: storiesState.limit,
            offset: storiesState.offset
        };

        if (storiesState.search) {
            query.search = storiesState.search;
        }

        const data = await api.get("/api/stories", query);
        const newItems = data?.items || [];

        if (reset) {
            storiesState.items = newItems;
        } else {
            storiesState.items = [...storiesState.items, ...newItems];
        }

        storiesState.total = data?.total || 0;
        storiesState.hasMore = Boolean(data?.has_more);
        storiesState.offset = storiesState.items.length;

        renderStories();
    } catch (error) {
        showToast("Не удалось загрузить список историй", "error");
    } finally {
        storiesState.loading = false;
    }
}

export function initializeStories() {
    const searchInput = document.getElementById("stories-search");
    const loadMoreBtn = document.getElementById("stories-load-more");

    if (searchInput) {
        searchInput.addEventListener("input", (e) => {
            clearTimeout(searchDebounceTimer);
            searchDebounceTimer = setTimeout(() => {
                storiesState.search = e.target.value.trim();
                loadStories({ reset: true });
            }, 300);
        });
    }

    if (loadMoreBtn) {
        loadMoreBtn.addEventListener("click", () => {
            loadStories({ reset: false });
        });
    }

    // Закрытие всех выпадающих меню при клике вне карточки
    document.addEventListener("click", () => {
        document.querySelectorAll(".dropdown-menu").forEach((m) => (m.hidden = true));
    });

    document.addEventListener("rpg:folder", (e) => {
        storiesState.folder = e.detail?.folder || "active";
        loadStories({ reset: true });
    });

    document.addEventListener("rpg:page", (e) => {
        const page = e.detail?.page;
        if (page === "stories") {
            storiesState.folder = getCurrentFolder();
            loadStories({ reset: true });
        } else if (page === "home") {
            loadRecentStories();
        }
    });

    document.addEventListener("rpg:authenticated", () => {
        if (searchInput) searchInput.disabled = false;
    });
}
