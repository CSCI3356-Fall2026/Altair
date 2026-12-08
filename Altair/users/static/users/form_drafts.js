// Saves what's typed in <form data-draft-key="..."> so a closed tab or expired login doesn't lose it.
(() => {
    const PREFIX = "altair-draft:";
    const MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000;

    function read(key) {
        try {
            return JSON.parse(localStorage.getItem(key));
        } catch (error) {
            return null;
        }
    }

    function write(key, value) {
        try {
            localStorage.setItem(key, JSON.stringify(value));
        } catch (error) {
            // Private browsing or full storage: the form still works, just without drafts
        }
    }

    function remove(key) {
        try {
            localStorage.removeItem(key);
        } catch (error) {}
    }

    // Pages shown after a successful save mark which draft is finished
    document.querySelectorAll("[data-clear-draft]").forEach((el) => {
        remove(PREFIX + el.dataset.clearDraft);
    });

    document.querySelectorAll("form[data-draft-key]").forEach((form) => {
        const key = PREFIX + form.dataset.draftKey;

        function fields() {
            return [...form.elements].filter((el) =>
                el.name && !el.closest("[data-image-field]") && el.name !== "csrfmiddlewaretoken" && !["file", "submit", "button"].includes(el.type)
            );
        }

        function save() {
            const data = {};
            fields().forEach((el) => {
                if (el.type === "checkbox" || el.type === "radio") {
                    data[el.name] = data[el.name] || [];
                    if (el.checked) data[el.name].push(el.value);
                } else {
                    data[el.name] = el.value;
                }
            });
            write(key, { savedAt: Date.now(), data });
        }

        function restore(data) {
            fields().forEach((el) => {
                if (!(el.name in data)) return;
                if (el.type === "checkbox" || el.type === "radio") {
                    el.checked = data[el.name].includes(el.value);
                } else {
                    el.value = data[el.name];
                }
                el.dispatchEvent(new Event("change", { bubbles: true }));
            });
        }

        function showNotice(savedAt) {
            const notice = document.createElement("div");
            notice.className = "notice draft-notice";
            notice.setAttribute("role", "status");
            notice.textContent = "We restored your unsaved draft from " +
                new Date(savedAt).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) + ". ";
            // Browsers never let a page refill a file box, so say so instead of silently dropping it
            if (form.querySelector('input[type="file"]')) {
                notice.textContent += "Photos can't be saved in a draft, so add yours again. ";
            }

            const startOver = document.createElement("button");
            startOver.type = "button";
            startOver.className = "btn-outline btn-sm";
            startOver.textContent = "Start over";
            startOver.addEventListener("click", () => {
                remove(key);
                window.location.reload();
            });

            notice.appendChild(startOver);
            form.before(notice);
        }

        const saved = read(key);
        if (saved && Date.now() - saved.savedAt > MAX_AGE_MS) {
            remove(key);
        } else if (saved && !form.hasAttribute("data-has-errors")) {
            restore(saved.data);
            showNotice(saved.savedAt);
        }

        form.addEventListener("input", save);
        form.addEventListener("change", save);
    });
})();
