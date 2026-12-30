/** Chart drawing. Each function takes plain data and an element to draw into. */
const MAX_SCORE = 25;

// --- TOOLTIP ---
const tooltip = document.getElementById("tooltip");

/** Show a bold value with supporting lines, centred above the point (x, y). */
function showTooltip(x, y, value, lines) {
    const strong = document.createElement("strong");
    strong.textContent = value;
    tooltip.replaceChildren(strong, ...lines.map(line => {
        const row = document.createElement("div");
        row.textContent = line;
        return row;
    }));
    const { width, height } = tooltip.getBoundingClientRect();
    const left = Math.min(Math.max(x - width / 2, 8), innerWidth - width - 8);
    const top = y - height - 12 < 8 ? y + 16 : y - height - 12;
    tooltip.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px)`;
    tooltip.classList.add("visible");
}

function hideTooltip() {
    tooltip.classList.remove("visible");
}

// --- SPARKLINE ---
/** Smooth path through the points that never rises above or dips below its neighbours. */
function smoothPath(points) {
    return points.slice(1).reduce((path, [x, y], i) => {
        const [previousX, previousY] = points[i];
        const middle = (previousX + x) / 2;
        return `${path} C ${middle} ${previousY}, ${middle} ${y}, ${x} ${y}`;
    }, `M ${points[0].join(" ")}`);
}

/** Draw how many items hold each risk score, lowest score on the left. */
function drawSparkline(node, scores, label) {
    const possible = [1, 2, 3, 4, 5, 6, 8, 9, 10, 12, 15, 16, 20, 25];
    const counts = possible.map(score => scores.filter(s => s === score).length);
    const highest = Math.max(...counts, 1);
    const points = counts.map((count, i) => [(i / (counts.length - 1)) * 100, 46 - (count / highest) * 40]);
    const line = smoothPath(points);
    const gradient = `${node.id}-fill`;

    node.title = label;
    node.innerHTML = `
        <svg viewBox="0 0 100 50" preserveAspectRatio="none" role="img" aria-label="${label}">
            <linearGradient id="${gradient}" x1="0" y1="0" x2="0" y2="1">
                <stop stop-color="currentColor" stop-opacity="0.35"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/>
            </linearGradient>
            <path d="${line} L 100 50 L 0 50 Z" fill="url(#${gradient})"/>
            <path d="${line}" fill="none" stroke="currentColor" stroke-width="1.5"/>
        </svg>`;
}

// --- INHERENT TO RESIDUAL RANGE CHART ---
/**
 * One bar per control, from its residual score up to its inherent score.
 * items: [{ id, title, status, isGap, inherent, residual }]
 */
function drawRangeChart(node, items, { threshold, onSelect, animate }) {
    if (items.length === 0) {
        node.innerHTML = `<p class="empty">No controls to show.</p>`;
        return;
    }

    const percent = score => (score / MAX_SCORE) * 100;
    const at = i => ((i + 0.5) / items.length) * 100;
    const lines = [5, 10, 15, 20, 25].map(score =>
        `<div class="chart-line" style="bottom: ${percent(score)}%"><span>${score}</span></div>`);
    const tickEvery = Math.ceil(items.length / (node.clientWidth < 500 ? 5 : 9));
    const ticks = items.map((item, i) => i % tickEvery ? "" :
        `<span class="chart-tick" style="left: ${at(i)}%">${escapeHtml(item.id)}</span>`);
    const bars = items.map((item, i) => `
        <span class="candle${item.isGap ? " is-gap" : ""}" style="--at: ${i / items.length}; left: ${at(i)}%;
            width: clamp(2px, ${45 / items.length}%, 8px); bottom: ${percent(item.residual)}%;
            height: ${percent(item.inherent - item.residual)}%"></span>`);

    node.innerHTML = `
        ${lines.join("")}
        <div class="chart-line threshold" style="bottom: ${percent(threshold)}%"><span>${threshold}</span></div>
        ${ticks.join("")}
        <div class="chart-bars${animate ? " entering" : ""}" tabindex="0" role="application" data-focus-key="risk-chart"
            aria-label="Risk range of ${items.length} controls. Use the left and right arrows to read each one and Enter to open it."></div>`;

    const plot = node.querySelector(".chart-bars");
    plot.innerHTML = bars.join("");
    let current = -1;

    const highlight = index => {
        if (index === current) return;
        plot.children[current]?.classList.remove("is-hovered");
        current = index;
        plot.classList.toggle("hovering", index >= 0);
        if (index < 0) return hideTooltip();

        const item = items[index];
        const bar = plot.children[index];
        bar.classList.add("is-hovered");
        const box = bar.getBoundingClientRect();
        showTooltip(box.left + box.width / 2, box.top, `${item.inherent} to ${item.residual}`, [`${item.id} ${item.title}`, item.status]);
    };
    const indexAt = event => {
        const box = plot.getBoundingClientRect();
        const index = Math.floor(((event.clientX - box.left) / box.width) * items.length);
        return Math.min(Math.max(index, 0), items.length - 1);
    };

    plot.addEventListener("pointermove", event => highlight(indexAt(event)));
    plot.addEventListener("pointerleave", () => highlight(-1));
    plot.addEventListener("blur", () => highlight(-1));
    plot.addEventListener("click", event => {
        hideTooltip();
        onSelect(items[indexAt(event)].id);
    });
    plot.addEventListener("keydown", event => {
        const move = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
        if (move) {
            event.preventDefault();
            highlight((Math.max(current, move > 0 ? -1 : 0) + move + items.length) % items.length);
        } else if (event.key === "Enter" && current >= 0) {
            hideTooltip();
            onSelect(items[current].id);
        }
    });
}

// --- HISTOGRAM ---
/** Bars stay in place between runs, so new results move them instead of redrawing. */
function drawHistogram(node, bins) {
    if (node.children.length !== bins.length) {
        node.replaceChildren(...bins.map(() => {
            const bar = document.createElement("div");
            bar.className = "histogram-bar";
            bar.tabIndex = 0;
            bar.setAttribute("role", "img");
            const show = () => {
                const box = bar.getBoundingClientRect();
                const top = box.bottom - box.height * Number(bar.dataset.share);
                showTooltip(box.left + box.width / 2, top, bar.dataset.count, [bar.dataset.range]);
            };
            bar.addEventListener("pointerenter", show);
            bar.addEventListener("focus", show);
            bar.addEventListener("pointerleave", hideTooltip);
            bar.addEventListener("blur", hideTooltip);
            return bar;
        }));
        node.getBoundingClientRect(); // Start the first run from empty bars
    }

    const highest = Math.max(...bins.map(bin => bin.count), 1);
    bins.forEach((bin, i) => {
        const bar = node.children[i];
        const share = bin.count ? Math.max(bin.count / highest, 0.02) : 0;
        bar.dataset.share = share;
        bar.dataset.count = `${bin.count.toLocaleString()} years`;
        bar.dataset.range = `$${Math.round(bin.min).toLocaleString()} to $${Math.round(bin.max).toLocaleString()}`;
        bar.setAttribute("aria-label", `${bar.dataset.range}: ${bar.dataset.count}`);
        bar.style.setProperty("--empty", `${(1 - share) * 100}%`);
    });
}
