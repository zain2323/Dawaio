/** @odoo-module **/

// Lightweight progressive enhancement for Dawaio's dynamic category filter dropdowns.
function initDawaioDropdowns() {
    const dropdowns = Array.from(document.querySelectorAll(".dw-cat-dd"));
    if (!dropdowns.length) {
        return;
    }

    const closeAll = (except) => {
        dropdowns.forEach((dd) => {
            if (dd !== except && dd.open) {
                dd.open = false;
            }
        });
    };

    dropdowns.forEach((dd) => {
        const input = dd.querySelector(".dw-cat-dd-filter");
        const items = Array.from(dd.querySelectorAll(".dw-cat-dd-item"));
        const noMatch = dd.querySelector(".dw-cat-dd-nomatch");

        dd.addEventListener("toggle", () => {
            if (dd.open) {
                closeAll(dd);
                if (input) {
                    input.value = "";
                    items.forEach((el) => {
                        el.hidden = false;
                    });
                    if (noMatch) {
                        noMatch.hidden = true;
                    }
                    window.requestAnimationFrame(() => input.focus());
                }
            }
        });

        if (input) {
            input.addEventListener("input", () => {
                const q = input.value.trim().toLowerCase();
                let visible = 0;
                items.forEach((el) => {
                    const name = el.dataset.name || el.textContent.toLowerCase();
                    const match = !q || name.includes(q);
                    el.hidden = !match;
                    if (match) {
                        visible += 1;
                    }
                });
                if (noMatch) {
                    noMatch.hidden = visible > 0;
                }
            });
        }
    });

    document.addEventListener("click", (ev) => {
        if (!ev.target.closest(".dw-cat-dd")) {
            closeAll(null);
        }
    });

    document.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape") {
            const openDd = dropdowns.find((dd) => dd.open);
            if (openDd) {
                openDd.open = false;
                const trigger = openDd.querySelector("summary");
                if (trigger) {
                    trigger.focus();
                }
            }
        }
    });
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initDawaioDropdowns);
} else {
    initDawaioDropdowns();
}
