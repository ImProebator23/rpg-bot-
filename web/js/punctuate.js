"use strict";

/**
 * Ставит точку в конце фраз интерфейса (от двух слов).
 * Тексты игроков и ИИ не трогает.
 */

const TARGETS = "button, h1, h2, h3, h4, p, summary, legend, label, li, th, dt, dd, a, span, strong, small";
const INLINE = "a, span, strong, small";
const SKIP = "[data-no-dot], .message, .chat-messages, .story-card, .entry, textarea, input, " +
    "select, option, script, style, svg, .war-stats, .invite-code, #referral-link, .profile-name, #header-name, #page-heading, .chat-header, .sheet-item";
const ENDS_OPEN = /[\p{L}\p{N})»"]$/u;
const WORD = /\p{L}{2,}/gu;

function lastText(element) {
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    let found = null;

    while (walker.nextNode()) {
        if (walker.currentNode.nodeValue.trim()) found = walker.currentNode;
    }

    return found;
}

function fix(element) {
    if (element.closest(SKIP)) return;

    // Часть предложения внутри строки точку не получает.
    if (element.matches(INLINE) && [...(element.parentNode?.childNodes || [])].some(
        (other) => other.nodeType === Node.TEXT_NODE && other.nodeValue.trim())) return;

    const node = lastText(element);
    if (!node || node.parentElement.closest(SKIP)) return;

    const value = node.nodeValue.trimEnd();
    const whole = element.textContent.trim();
    const words = whole.match(WORD);

    // Ссылки и коды копируют как есть: точка их испортит.
    if (!/\s/.test(whole) || whole.includes("://") || whole.includes("t.me/")) return;

    if (words && words.length > 1 && ENDS_OPEN.test(value)) {
        node.nodeValue = `${value}.${node.nodeValue.slice(value.length)}`;
    }
}

function scan(root) {
    if (root.matches?.(TARGETS)) fix(root);
    root.querySelectorAll?.(TARGETS).forEach(fix);
}

export function punctuate(root) {
    scan(root);

    new MutationObserver((changes) => {
        for (const change of changes) {
            const owner = change.target.nodeType === Node.TEXT_NODE ? change.target.parentElement : change.target;
            const target = owner?.closest(TARGETS);
            if (target) fix(target);

            for (const node of change.addedNodes) {
                if (node.nodeType === Node.ELEMENT_NODE) scan(node);
            }
        }
    }).observe(root, { childList: true, characterData: true, subtree: true });
}
