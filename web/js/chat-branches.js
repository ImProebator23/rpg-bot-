"use strict";

/**
 * Точки сохранения, откат и альтернативные ветки сюжета.
 */

import { api } from "./api.js";
import { showToast, navigate } from "./app.js";
import { getChatState, reloadChat } from "./chat.js";
import { byId, el, button, formatDate, openModal } from "./ui.js";

let modal = null;

const path = (storyId, tail) => `/api/stories/${storyId}/${tail}`;

function row(title, subtitle, actions) {
    const node = el("div", "list-row");
    const info = el("div");
    info.append(el("strong", "", title), el("div", "muted", subtitle));

    const controls = el("div", "row-actions");
    controls.append(...actions);
    node.append(info, controls);

    return node;
}

async function perform(control, task) {
    const { busy, game } = getChatState();

    if (busy || !game) {
        showToast("Дождитесь окончания хода.", "warning");
        return;
    }

    control.disabled = true;

    try {
        await task(game.revision);
    } catch (error) {
        showToast(error.message, "error");
    } finally {
        control.disabled = false;
    }
}

function openStory(storyId) {
    modal?.close();
    document.documentElement.dataset.activeStory = storyId;

    // Хеш уже "#chat", поэтому navigate повторно отрисует страницу.
    navigate("chat");
}

async function createBranch(storyId, revision, savepointId) {
    const title = `${getChatState().game.title} — ветка`.slice(0, 100);
    const body = { title, expected_revision: revision };

    if (savepointId) body.savepoint_id = savepointId;

    const result = await api.post(path(storyId, "branches"), body);
    const created = result?.story || result?.branch;

    showToast("Ветка создана. Оригинал сохранён.", "success");

    if (created?.id) {
        openStory(created.id);
    } else {
        await render(storyId);
    }
}

async function render(storyId) {
    if (!modal) return;

    modal.body.replaceChildren(el("p", "muted", "Загрузка…"));

    const [saves, family, recovery] = await Promise.allSettled([
        api.get(path(storyId, "savepoints")),
        api.get(path(storyId, "branches/family")),
        api.get(path(storyId, "recovery"))
    ]);

    const nodes = [];
    const actions = el("div", "row-actions");

    const save = button("Сохранить этот момент", () =>
        perform(save, async (revision) => {
            const turn = getChatState().game.turn_number;
            await api.post(path(storyId, "savepoints"), {
                title: `Ход ${turn}`,
                expected_revision: revision
            });
            showToast("Точка сохранения создана", "success");
            await render(storyId);
        }), "primary");

    const fork = button("Ветка с этого момента", () =>
        perform(fork, (revision) => createBranch(storyId, revision)));

    actions.append(save, fork);
    nodes.push(actions, el("h4", "", "Сохранения"));

    const list = el("div", "list-stack");

    if (saves.status === "rejected") {
        list.append(el("p", "muted", saves.reason.message));
    } else if (!saves.value.items.length) {
        list.append(el("p", "muted", "Пока нет. Откатиться можно только к сохранённому моменту."));
    } else {
        for (const item of saves.value.items) {
            const restore = button("Откатиться", () => {
                if (!window.confirm(`Вернуть историю к «${item.title}»? Текущий прогресс заменится.`)) return;

                perform(restore, async (revision) => {
                    await api.post(
                        path(storyId, `savepoints/${item.id}/restore`),
                        { expected_revision: revision, confirmed: true }
                    );
                    showToast("История восстановлена", "success");
                    modal.close();
                    await reloadChat();
                });
            });

            const branch = button("Ветка отсюда", () =>
                perform(branch, (revision) => createBranch(storyId, revision, item.id)));

            list.append(row(
                item.title,
                `Ход ${item.turn_number} · ${formatDate(item.created_at)}`,
                [restore, branch]
            ));
        }
    }

    nodes.push(list);

    if (recovery.status === "fulfilled" && recovery.value.available) {
        const undo = button("Отменить последний откат", () =>
            perform(undo, async (revision) => {
                await api.post(path(storyId, "recovery/undo"), {
                    recovery_id: recovery.value.recovery.id,
                    expected_revision: revision,
                    confirmed: true
                });
                showToast("Откат отменён", "success");
                modal.close();
                await reloadChat();
            }));
        nodes.push(undo);
    }

    if (family.status === "fulfilled") {
        const { ancestors = [], siblings = [], children = [] } = family.value;
        const related = [
            ...ancestors.map((story) => [story, "Исходная линия"]),
            ...siblings.map((story) => [story, "Соседняя ветка"]),
            ...children.map((story) => [story, "Дочерняя ветка"])
        ];

        if (related.length) {
            const branches = el("div", "list-stack");

            for (const [story, kind] of related) {
                branches.append(row(
                    story.title,
                    `${kind} · ход ${story.total_turns}`,
                    [button("Открыть", () => openStory(story.id))]
                ));
            }

            nodes.push(el("h4", "", "Связанные ветки"), branches);
        }
    }

    modal.body.replaceChildren(...nodes);
}

export function initializeChatBranches() {
    byId("chat-branches")?.addEventListener("click", () => {
        const { storyId, game } = getChatState();

        if (!storyId || !game) return;

        modal = openModal("Сохранения и ветки");
        render(storyId);
    });
}
