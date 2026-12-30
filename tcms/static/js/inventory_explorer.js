(function () {
    var selectAll = document.getElementById("cts-select-all");
    if (!selectAll) {
        return;
    }
    selectAll.addEventListener("change", function () {
        var boxes = document.querySelectorAll(".cts-case-checkbox");
        for (var i = 0; i < boxes.length; i++) {
            boxes[i].checked = selectAll.checked;
        }
    });
})();
