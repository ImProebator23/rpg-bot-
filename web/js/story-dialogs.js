/**
 * Путь: Бесконечная RPG 4.0
 * Модуль модальных окон для управления историями.
 */

let activeDialogElement = null;

export function closeActiveDialog() {
    if (activeDialogElement) {
        activeDialogElement.remove();
        activeDialogElement = null;
        document.removeEventListener("keydown", handleKeydown);
    }
}

function handleKeydown(event) {
    if (event.key === "Escape") {
        closeActiveDialog();
    }
}

function createBackdrop() {
    closeActiveDialog();

    const backdrop = document.createElement("div");
    backdrop.className = "modal-backdrop";
    backdrop.addEventListener("click", (event) => {
        if (event.target === backdrop) {
            closeActiveDialog();
        }
    });

    document.addEventListener("keydown", handleKeydown);
    activeDialogElement = backdrop;
    return backdrop;
}

/**
 * Диалог переименования истории
 */
export function openRenameDialog(story, onConfirm) {
    const backdrop = createBackdrop();

    const card = document.createElement("div");
    card.className = "modal-card";

    const header = document.createElement("div");
    header.className = "modal-header";
    const title = document.createElement("h3");
    title.textContent = "Переименовать историю";
    header.append(title);

    const body = document.createElement("div");
    body.className = "modal-body field";

    const label = document.createElement("label");
    label.htmlFor = "modal-rename-input";
    label.textContent = "Новое название истории";

    const input = document.createElement("input");
    input.type = "text";
    input.id = "modal-rename-input";
    input.maxLength = 100;
    input.value = story.title || "";
    input.autocomplete = "off";

    body.append(label, input);

    const footer = document.createElement("div");
    footer.className = "modal-footer";

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "button button-secondary";
    cancelBtn.textContent = "Отмена";
    cancelBtn.addEventListener("click", closeActiveDialog);

    const saveBtn = document.createElement("button");
    saveBtn.type = "button";
    saveBtn.className = "button button-primary";
    saveBtn.textContent = "Сохранить";

    const updateSaveState = () => {
        const trimmed = input.value.trim();
        saveBtn.disabled = !trimmed || trimmed === story.title;
    };

    input.addEventListener("input", updateSaveState);
    updateSaveState();

    saveBtn.addEventListener("click", async () => {
        const newTitle = input.value.trim();
        if (newTitle && newTitle !== story.title) {
            saveBtn.disabled = true;
            cancelBtn.disabled = true;
            input.disabled = true;
            try {
                await onConfirm(newTitle);
                closeActiveDialog();
            } catch {
                saveBtn.disabled = false;
                cancelBtn.disabled = false;
                input.disabled = false;
            }
        }
    });

    input.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !saveBtn.disabled) {
            saveBtn.click();
        }
    });

    footer.append(cancelBtn, saveBtn);
    card.append(header, body, footer);
    backdrop.append(card);
    document.body.append(backdrop);

    requestAnimationFrame(() => {
        input.focus();
        input.select();
    });
}

/**
 * Диалог удаления истории в корзину
 */
export function openDeleteDialog(story, onConfirm) {
    const backdrop = createBackdrop();

    const card = document.createElement("div");
    card.className = "modal-card";

    const header = document.createElement("div");
    header.className = "modal-header";
    const title = document.createElement("h3");
    title.textContent = "Переместить в корзину?";
    header.append(title);

    const body = document.createElement("div");
    body.className = "modal-body";
    const text = document.createElement("p");
    text.textContent = `История «${story.title}» будет перемещена в корзину. Вы сможете восстановить её в течение 7 дней.`;
    body.append(text);

    const footer = document.createElement("div");
    footer.className = "modal-footer";

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "button button-secondary";
    cancelBtn.textContent = "Отмена";
    cancelBtn.addEventListener("click", closeActiveDialog);

    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.className = "button button-danger";
    deleteBtn.textContent = "Удалить";

    deleteBtn.addEventListener("click", async () => {
        deleteBtn.disabled = true;
        cancelBtn.disabled = true;
        try {
            await onConfirm();
            closeActiveDialog();
        } catch {
            deleteBtn.disabled = false;
            cancelBtn.disabled = false;
        }
    });

    footer.append(cancelBtn, deleteBtn);
    card.append(header, body, footer);
    backdrop.append(card);
    document.body.append(backdrop);
}

/**
 * Диалог окончательного удаления из корзины
 */
export function openPermanentDeleteDialog(story, onConfirm) {
    const backdrop = createBackdrop();

    const card = document.createElement("div");
    card.className = "modal-card";

    const header = document.createElement("div");
    header.className = "modal-header";
    const title = document.createElement("h3");
    title.textContent = "Удалить навсегда?";
    header.append(title);

    const body = document.createElement("div");
    body.className = "modal-body";
    const text = document.createElement("p");
    text.textContent = `История «${story.title}», все ходы, персонажи и сохранения будут удалены безвозвратно. Восстановление невозможно.`;
    body.append(text);

    const footer = document.createElement("div");
    footer.className = "modal-footer";

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "button button-secondary";
    cancelBtn.textContent = "Отмена";
    cancelBtn.addEventListener("click", closeActiveDialog);

    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.className = "button button-danger";
    deleteBtn.textContent = "Удалить навсегда";

    deleteBtn.addEventListener("click", async () => {
        deleteBtn.disabled = true;
        cancelBtn.disabled = true;
        try {
            await onConfirm();
            closeActiveDialog();
        } catch {
            deleteBtn.disabled = false;
            cancelBtn.disabled = false;
        }
    });

    footer.append(cancelBtn, deleteBtn);
    card.append(header, body, footer);
    backdrop.append(card);
    document.body.append(backdrop);
}
