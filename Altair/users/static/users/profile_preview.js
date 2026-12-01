
document.addEventListener("DOMContentLoaded", () => {
    const form = document.querySelector(".profile-form");
    if (!form) return;

    const field = (name) =>
        form.querySelector(`[name="${name}"]`);

    const preview = (id) =>
        document.getElementById(id);

    // 1. Update academic details and biography
    function updateText() {
        const year = field("class_year")?.value;
        const major1 = field("major_1")?.value.trim();
        const major2 = field("major_2")?.value.trim();
        const bio = field("bio")?.value.trim();

        const majors = [major1, major2]
            .filter(Boolean)
            .join(" & ");

        const details = [
            year ? `Class of ${year}` : "",
            majors
        ].filter(Boolean).join(" · ");

        preview("preview-academics").textContent =
            details || "Your academic details will appear here";

        preview("preview-bio").textContent =
            bio || "Tell your classmates a little about yourself.";
    }

    // 2. Update interests and organizations
    function updateSelections(name, targetId, emptyMessage) {
        const container = preview(targetId);
        container.replaceChildren();

        const selected = form.querySelectorAll(
            `input[name="${name}"]:checked`
        );

        if (!selected.length) {
            container.textContent = emptyMessage;
            return;
        }

        selected.forEach((input) => {
            // Find the text associated with this checkbox.
            const label = input.closest("label") ||
                form.querySelector(`label[for="${input.id}"]`);

            const text = label?.textContent.trim();

            if (!text) return;

            const tag = document.createElement("span");
            tag.className = "preview-tag";
            tag.textContent = text;

            container.appendChild(tag);
        });
    }

    // Images are managed by image_editor.js.
    // 4. Refresh preview when form changes
    function updatePreview() {
        updateText();

        updateSelections(
            "interests",
            "preview-interests",
            "No interests selected yet."
        );
        updateSelections(
            "profile_clubs",
            "preview-organizations",
            "No clubs selected for your profile."
        );

    }

    form.addEventListener("input", updatePreview);
    form.addEventListener("change", updatePreview);




    // Initialize preview using existing form values
    updatePreview();
});
