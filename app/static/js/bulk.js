// List page: row selection, "select all matching", the bulk action bar and its confirm dialog.
(function () {
  const form = document.getElementById("bulk-form");
  const bar = document.getElementById("bulk-bar");
  if (!form || !bar) return;                       // read-only viewers have no bulk bar

  const $ = (sel) => form.querySelector(sel);
  const rows = [...form.querySelectorAll(".row-check")];
  const all = $("#select-all");
  const countEl = $("#bulk-count");
  const banner = $("#select-banner");
  const scope = $('[name="scope"]');
  const expected = $('[name="expected_count"]');
  const confirmValue = $('[name="confirm"]');
  const actionSel = $("#bulk-action");
  const problem = $("#bulk-problem");
  const total = parseInt(form.dataset.total, 10) || rows.length;
  const dialog = document.getElementById("bulk-confirm");
  let last = null;

  const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  const picked = () => rows.filter((r) => r.checked);
  const everything = () => scope.value === "filtered";
  const target = () => (everything() ? total : picked().length);

  function bannerButton(label, onClick) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "link-button"; b.textContent = label;
    b.addEventListener("click", onClick);
    return b;
  }

  function update() {
    const n = picked().length;
    if (everything() && n !== rows.length) { scope.value = "ids"; expected.value = ""; }   // unticked a row
    all.checked = n === rows.length && n > 0;
    all.indeterminate = n > 0 && n < rows.length;
    rows.forEach((r) => r.closest("tr").classList.toggle("is-selected", r.checked));

    bar.hidden = target() === 0;
    countEl.textContent = everything() ? `All ${plural(total, "item")} selected` : `${n} selected`;
    problem.hidden = true;

    banner.replaceChildren();
    if (everything()) {
      banner.append(`All ${plural(total, "item")} matching these filters are selected. `,
        bannerButton("Select only this page", () => { scope.value = "ids"; expected.value = ""; update(); }));
      banner.hidden = false;
    } else if (n === rows.length && total > rows.length) {
      banner.append(`All ${plural(n, "item")} on this page are selected. `,
        bannerButton(`Select all ${total} items matching these filters`, () => { scope.value = "filtered"; expected.value = String(total); update(); }));
      banner.hidden = false;
    } else {
      banner.hidden = true;
    }
  }

  all.addEventListener("change", () => { rows.forEach((r) => { r.checked = all.checked; }); scope.value = "ids"; update(); });
  rows.forEach((r) => r.addEventListener("click", (e) => {
    if (e.shiftKey && last && last !== r) {                       // shift-click selects a range
      const [a, b] = [rows.indexOf(last), rows.indexOf(r)].sort((x, y) => x - y);
      rows.slice(a, b + 1).forEach((x) => { x.checked = r.checked; });
    }
    last = r;
    update();
  }));
  $("#bulk-clear").addEventListener("click", () => { rows.forEach((r) => { r.checked = false; }); scope.value = "ids"; expected.value = ""; update(); });

  // ---- show only the value field that belongs to the chosen action ----
  const fields = [...bar.querySelectorAll(".bulk-field")];
  const syncFields = () => fields.forEach((f) => { f.hidden = !f.dataset.for.split(" ").includes(actionSel.value); });
  actionSel.addEventListener("change", () => { syncFields(); problem.hidden = true; });
  syncFields();

  // ---- place search (offline, the same endpoint as the item form) ----
  const search = $("#place-search"), results = $("#place-results"), locIn = $("#bulk-location");
  const latIn = $("#bulk-lat"), lonIn = $("#bulk-lon"), note = $("#place-note");
  let timer = null, controller = null, found = [], lastAuto = "";

  const closeResults = () => { results.hidden = true; };
  function choose(r) {
    latIn.value = r.lat; lonIn.value = r.lon;
    if (locIn.value.trim() === "" || locIn.value === lastAuto) { locIn.value = r.label; lastAuto = r.label; }
    note.textContent = `Pin: ${r.label} (${r.lat}, ${r.lon})`;
    note.hidden = false;
    search.value = "";
    closeResults();
  }
  search.addEventListener("input", () => {
    clearTimeout(timer);
    const q = search.value.trim();
    if (q.length < 2) { found = []; closeResults(); return; }
    timer = setTimeout(async () => {
      if (controller) controller.abort();
      controller = new AbortController();
      try {
        const res = await fetch(`${form.dataset.searchUrl}?q=${encodeURIComponent(q)}`, { signal: controller.signal });
        found = res.ok ? await res.json() : [];
      } catch (e) { return; }
      results.replaceChildren(...found.map((r) => {
        const li = document.createElement("li");
        li.setAttribute("role", "option"); li.textContent = r.label;
        li.addEventListener("mousedown", (e) => { e.preventDefault(); choose(r); });
        return li;
      }));
      results.hidden = found.length === 0;
    }, 150);
  });
  search.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); if (found.length) choose(found[0]); }
    else if (e.key === "Escape") closeResults();
  });
  search.addEventListener("blur", () => setTimeout(closeResults, 100));

  // ---- check the value, then describe the change and ask for confirmation ----
  const val = (name) => (form.elements[name] ? form.elements[name].value.trim() : "");

  function check() {
    switch (actionSel.value) {
      case "set_trip": return val("trip_id") ? "" : "Choose a trip.";
      case "add_tags": case "remove_tags": return val("tags") ? "" : "Enter at least one tag, separated by commas.";
      case "set_date": return val("date_acquired") ? "" : "Choose a date.";
      case "set_place": return val("location_acquired") || val("latitude") ? "" : "Enter a location, search for a place to pin, or both.";
      case "set_cost": return /^[\s$€£¥]*\d[\d,]*(\.\d+)?\s*$/.test(val("cost")) ? "" : "Enter a cost, like 24.99.";
      default: return "";
    }
  }

  function describe() {
    const tags = val("tags").split(",").map((t) => t.trim()).filter(Boolean).join(", ");
    switch (actionSel.value) {
      case "set_trip": return `Move to the trip “${form.elements.trip_id.selectedOptions[0].textContent}”.`;
      case "add_tags": return `Add the tags: ${tags}.`;
      case "remove_tags": return `Remove the tags: ${tags}.`;
      case "set_date": return `Set the date acquired to ${val("date_acquired")}.`;
      case "clear_date": return "Clear the date acquired.";
      case "set_place": return [val("location_acquired") && `Set the location to “${val("location_acquired")}”.`,
                                val("latitude") && `Place the map pin at ${val("latitude")}, ${val("longitude")}.`].filter(Boolean).join(" ");
      case "clear_pin": return "Remove the map pin. The location text is kept.";
      case "set_cost": return `Set the cost to ${val("cost")}.`;
      case "clear_cost": return "Clear the cost.";
      case "delete": return "Permanently delete these items and their photos. This can't be undone.";
      default: return "";
    }
  }

  const applyBtn = document.getElementById("confirm-apply");
  const delBox = document.getElementById("confirm-delete");
  const delInput = document.getElementById("confirm-delete-input");
  const syncApply = () => { applyBtn.disabled = actionSel.value === "delete" && delInput.value.trim().toUpperCase() !== "DELETE"; };
  delInput.addEventListener("input", syncApply);

  form.addEventListener("submit", (e) => {
    if (form.dataset.confirmed === "1") return;
    e.preventDefault();
    if (target() === 0) return;
    const message = check();
    if (message) { problem.textContent = message; problem.hidden = false; return; }
    problem.hidden = true;

    const isDelete = actionSel.value === "delete";
    document.getElementById("confirm-count").textContent = plural(target(), "item");
    document.getElementById("confirm-text").textContent = describe();
    const scopeNote = document.getElementById("confirm-scope");
    scopeNote.hidden = !everything();
    scopeNote.textContent = everything() ? "This includes every item matching your filters, also on other pages." : "";
    delBox.hidden = !isDelete; delInput.value = "";
    applyBtn.classList.toggle("btn-danger", isDelete);
    applyBtn.textContent = isDelete ? "Delete" : "Apply";
    syncApply();
    dialog.showModal();
  });

  applyBtn.addEventListener("click", () => {
    confirmValue.value = actionSel.value === "delete" ? delInput.value.trim() : "";
    applyBtn.disabled = true;
    form.dataset.confirmed = "1";
    form.submit();
  });

  update();
})();
