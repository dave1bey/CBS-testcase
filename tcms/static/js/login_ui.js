(function () {
    "use strict";

    document.addEventListener("DOMContentLoaded", function () {
        var loginForm = document.querySelector(".cts-vault-form");
        if (loginForm) {
            loginForm.addEventListener("submit", function (evt) {
                if (loginForm.dataset.submitted === "1") {
                    evt.preventDefault();
                    return;
                }
                loginForm.dataset.submitted = "1";
                var submitBtn = loginForm.querySelector(".cts-vault-submit");
                if (submitBtn) {
                    submitBtn.disabled = true;
                }
            });
        }

        var toggleBtn = document.getElementById("cts-toggle-password");
        var pwdInput = document.getElementById("inputPassword");
        if (!toggleBtn || !pwdInput) {
            return;
        }

        toggleBtn.addEventListener("click", function () {
            var isHidden = pwdInput.type === "password";
            pwdInput.type = isHidden ? "text" : "password";
            var icon = toggleBtn.querySelector(".fa");
            if (icon) {
                icon.className = isHidden ? "fa fa-eye-slash" : "fa fa-eye";
            }
            toggleBtn.setAttribute(
                "aria-label",
                isHidden ? "Hide password" : "Show password"
            );
        });
    });
})();
