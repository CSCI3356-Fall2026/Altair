(() => {
    const search = document.getElementById("club-interest-search");
    const container = document.getElementById("club-interest-options");
    const options = [...container.querySelectorAll(".club-interest-choice")];
    const status = document.getElementById("club-interest-status");
    const limit = 5;

    function filterInterests() {
        const query = search.value.trim().toLowerCase();
        let matches = 0;

        options.forEach((option) => {
            const checkbox = option.querySelector('input[type="checkbox"]');
            const label = option.querySelector("span").textContent.toLowerCase();
            const matchesQuery = label.includes(query);

            // Selected tags remain available even outside the search results.
            if (checkbox.checked) {
                option.hidden = false;
                return;
            }

            option.hidden = !matchesQuery || matches >= limit;

            if (matchesQuery) {
                matches += 1;
            }
        });

        if (options.length === 0) {
            status.textContent = "";
        } else if (matches > limit) {
            status.textContent = "Search to narrow down more interests.";
        } else if (matches === 0 && query) {
            status.textContent = "No additional matching interests.";
        } else {
            status.textContent = "";
        }
    }

    search.addEventListener("input", filterInterests);
    container.addEventListener("change", filterInterests);
    filterInterests();
})();
