/**
 * Motion and focus helpers shared by the dashboard.
 * Everything here finishes at once when the user prefers reduced motion.
 */
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const EASE = "cubic-bezier(0.22, 1, 0.36, 1)";

/** Run `callback` once every animation inside `node` has finished. */
function afterMotion(node, callback) {
    const running = node.getAnimations({ subtree: true }).map(animation => animation.finished);
    Promise.allSettled(running).then(callback);
}

const counters = new WeakMap();

/** Count a figure up or down from what it shows now. A new target replaces the one in progress. */
function animateCounter(node, target, format = String) {
    const counter = counters.get(node) || { value: 0 };
    counters.set(node, counter);
    cancelAnimationFrame(counter.frame);

    const from = counter.value;
    const startedAt = performance.now();
    const show = value => {
        counter.value = value;
        node.textContent = format(Math.round(value));
    };
    // Frames stop in a hidden tab, so show the final figure straight away there.
    if (reducedMotion.matches || document.hidden || from === target) return show(target);

    const step = now => {
        const progress = Math.min(Math.max(now - startedAt, 0) / 700, 1);
        show(from + (target - from) * (1 - (1 - progress) ** 3));
        if (progress < 1) counter.frame = requestAnimationFrame(step);
    };
    counter.frame = requestAnimationFrame(step);
}

/**
 * Change the layout once, then slide `node` from its old position to the new one.
 * This avoids laying out the whole page again on every frame.
 */
function slideAfterLayout(node, changeLayout) {
    const before = node.getBoundingClientRect().left;
    changeLayout();
    const shift = before - node.getBoundingClientRect().left;
    if (shift && !reducedMotion.matches) {
        node.animate([{ transform: `translateX(${shift}px)` }, { transform: "none" }], { duration: 420, easing: EASE });
    }
}

let isRendering = false;

/** Redraw without taking focus or half-typed text away from the user. */
function keepFocus(render) {
    const active = document.activeElement;
    const key = active?.dataset.focusKey;
    const { value, selectionStart, selectionEnd } = active || {};

    isRendering = true;
    try {
        render();
        if (!key || active.isConnected) return;
        const replacement = document.querySelector(`[data-focus-key="${CSS.escape(key)}"]`);
        if (!replacement) return;
        replacement.focus({ preventScroll: true });
        if (replacement.matches("input, textarea")) {
            replacement.value = value;
            replacement.setSelectionRange(selectionStart, selectionEnd);
        }
    } finally {
        isRendering = false;
    }
}
