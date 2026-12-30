(function () {
    var sidebar = document.getElementById("cts-sidebar");
    var backdrop = document.getElementById("cts-sidebar-backdrop");
    var openBtn = document.getElementById("cts-menu-toggle");
    var closeBtn = document.getElementById("cts-sidebar-close");

    function setOpen(val) {
        if (!sidebar || !backdrop) {
            return;
        }
        sidebar.classList.toggle("open", val);
        backdrop.classList.toggle("open", val);
    }

    if (openBtn) {
        openBtn.addEventListener("click", function () {
            setOpen(true);
        });
    }
    if (closeBtn) {
        closeBtn.addEventListener("click", function () {
            setOpen(false);
        });
    }
    if (backdrop) {
        backdrop.addEventListener("click", function () {
            setOpen(false);
        });
    }
})();
