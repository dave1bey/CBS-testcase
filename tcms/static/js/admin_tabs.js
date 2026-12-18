(function () {
    "use strict";

    function updateCounter() {
        var checkboxes = document.querySelectorAll(".cts-tab-toggle-input");
        var checked = 0;
        checkboxes.forEach(function (cb) {
            if (cb.checked) {
                checked += 1;
            }
            var card = cb.closest(".cts-tab-toggle-card");
            if (card) {
                card.classList.toggle("is-active", cb.checked);
            }
        });
        var counterEl = document.getElementById("cts-selected-tabs-count");
        if (counterEl) {
            counterEl.textContent = String(checked) + " / " + String(checkboxes.length);
        }
    }

    function syncModeVisibility() {
        var selectedMode = document.querySelector('input[name="access_mode"]:checked');
        var grid = document.getElementById("cts-tabs-matrix-wrap");
        if (!selectedMode || !grid) {
            return;
        }
        grid.classList.toggle("is-all-mode", selectedMode.value === "all");
    }

    document.addEventListener("DOMContentLoaded", function () {
        document.querySelectorAll(".cts-tab-toggle-input").forEach(function (cb) {
            cb.addEventListener("change", function () {
                var restrictedRadio = document.getElementById("cts-mode-restricted");
                if (restrictedRadio) {
                    restrictedRadio.checked = true;
                    syncModeVisibility();
                }
                updateCounter();
            });
        });

        document.querySelectorAll('input[name="access_mode"]').forEach(function (radio) {
            radio.addEventListener("change", syncModeVisibility);
        });

        document.querySelectorAll("[data-group-toggle]").forEach(function (btn) {
            btn.addEventListener("click", function () {
                var groupId = btn.getAttribute("data-group-target");
                var mode = btn.getAttribute("data-group-toggle");
                var container = document.getElementById(groupId);
                if (!container) {
                    return;
                }
                container.querySelectorAll(".cts-tab-toggle-input").forEach(function (cb) {
                    cb.checked = mode === "all";
                });
                var restrictedRadio = document.getElementById("cts-mode-restricted");
                if (restrictedRadio) {
                    restrictedRadio.checked = true;
                    syncModeVisibility();
                }
                updateCounter();
            });
        });

        document.querySelectorAll("[data-global-toggle]").forEach(function (btn) {
            btn.addEventListener("click", function () {
                var mode = btn.getAttribute("data-global-toggle");
                document.querySelectorAll(".cts-tab-toggle-input").forEach(function (cb) {
                    cb.checked = mode === "all";
                });
                var restrictedRadio = document.getElementById("cts-mode-restricted");
                if (restrictedRadio) {
                    restrictedRadio.checked = true;
                    syncModeVisibility();
                }
                updateCounter();
            });
        });

        updateCounter();
        syncModeVisibility();
    });
})();
