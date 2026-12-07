// Keep links in chronological DOM order for keyboard and screen-reader navigation.
function packEvents(list) {
    const cards = Array.from(list.querySelectorAll(":scope > a"));
    if (!cards.length) return;

    function layout() {
        const style = getComputedStyle(list);
        const columns = Number(style.getPropertyValue("--event-columns"));
        const gap = parseFloat(style.rowGap);
        const nextTop = Array(columns).fill(0);
        const heights = cards.map(card => card.getBoundingClientRect().height);

        cards.forEach((card, index) => {
            const top = Math.min(...nextTop);
            const column = nextTop.indexOf(top);
            card.style.gridColumn = String(column + 1) + " / span 1";
            card.style.top = top + "px";
            nextTop[column] += heights[index] + gap;
        });
        list.style.height = Math.max(...nextTop) - gap + "px";
    }

    // Measure at the final column width, including on the first layout.
    cards.forEach(card => { card.style.gridColumn = "1 / span 1"; });
    list.classList.add("events-packed");
    layout();
    const observer = new ResizeObserver(layout);
    observer.observe(list);
    cards.forEach(card => observer.observe(card, { box: "border-box" }));
}

document.querySelectorAll(".event-list, .live-list").forEach(packEvents);
