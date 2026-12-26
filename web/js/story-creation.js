/**
 * Путь: Бесконечная RPG 4.0
 * Модуль создания новой истории.
 */

import { api } from "./api.js";
import { canPlay } from "./auth.js";
import { isPreviewMode } from "./config.js";
import { showToast, navigate } from "./app.js";

const pendingActions = new Map();

export function getPendingStoryAction(storyId) {
    const action = pendingActions.get(storyId);
    pendingActions.delete(storyId);
    return action || null;
}

export function initializeStoryCreation() {
    const titleInput = document.getElementById("story-title");
    const actionInput = document.getElementById("story-action");
    const actionCount = document.getElementById("story-action-count");
    const genreSelect = document.getElementById("story-genre");
    const diffSelect = document.getElementById("story-difficulty");
    const descInput = document.getElementById("story-description");
    const styleSelect = document.getElementById("story-style");
    const perspSelect = document.getElementById("story-perspective");
    const lengthSelect = document.getElementById("story-length");
    const createBtn = document.getElementById("create-story-button");
    const notice = document.getElementById("creation-notice");

    if (!createBtn) return;

    const genreSearch = document.getElementById("story-genre-search");
    const allGenres = genreSelect ? [...genreSelect.options] : [];

    genreSearch?.addEventListener("input", () => {
        const word = genreSearch.value.trim().toLowerCase();
        const found = allGenres.filter((item) => item.textContent.toLowerCase().includes(word));
        if (!found.length) return;

        const before = genreSelect.value;
        genreSelect.replaceChildren(...found);
        genreSelect.value = found.some((item) => item.value === before) ? before : found[0].value;
        genreSelect.dispatchEvent(new Event("change", { bubbles: true }));
    });

    const updateCounter = () => {
        if (actionInput && actionCount) {
            actionCount.textContent = `${actionInput.value.length} / 2000`;
        }
    };

    if (actionInput) {
        actionInput.addEventListener("input", updateCounter);
    }

    const updateControlsState = () => {
        const playable = canPlay();
        const preview = isPreviewMode();

        if (preview) {
            createBtn.disabled = true;
            if (notice) notice.textContent = "В режиме предпросмотра создание историй отключено.";
        } else if (!playable) {
            createBtn.disabled = true;
            if (notice) notice.textContent = "Требуется авторизация и доступ к игре.";
        } else {
            createBtn.disabled = false;
            if (notice) notice.textContent = "Настройки готовы. Нажмите кнопку для начала.";
        }
    };

    createBtn.addEventListener("click", async () => {
        if (!canPlay() || isPreviewMode()) return;

        const title = (titleInput?.value || "").trim() || "Новая история";
        const action = (actionInput?.value || "").trim();
        const genre = genreSelect?.value || "custom";
        const difficulty = diffSelect?.value || "normal";
        const description = (descInput?.value || "").trim();
        const style = styleSelect?.value || "balanced";
        const perspective = perspSelect?.value || "second";
        const response_length = lengthSelect?.value || "medium";

        createBtn.disabled = true;
        if (notice) notice.textContent = "Создание истории на сервере...";

        try {
            const result = await api.post("/api/stories", {
                title,
                description,
                genre,
                difficulty,
                style,
                perspective,
                response_length
            });

            const story = result?.story;
            if (!story || !story.id) {
                throw new Error("Неверный ответ сервера при создании истории.");
            }

            if (action) {
                pendingActions.set(story.id, action);
            }

            showToast("История успешно создана!", "success");

            // Очищаем форму
            if (titleInput) titleInput.value = "";
            if (actionInput) actionInput.value = "";
            if (descInput) descInput.value = "";
            updateCounter();

            // Переходим в чат
            document.documentElement.dataset.activeStory = story.id;
            navigate("chat");
        } catch (error) {
            showToast(error.message || "Не удалось создать историю.", "error");
            if (notice) notice.textContent = "Ошибка при создании истории. Попробуйте снова.";
        } finally {
            updateControlsState();
        }
    });

    document.addEventListener("rpg:authenticated", updateControlsState);
    document.addEventListener("rpg:ready", updateControlsState);
    document.addEventListener("rpg:page", (event) => {
        if (event.detail?.page === "create") {
            updateControlsState();
        }
    });

    updateControlsState();
}
