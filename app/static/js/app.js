/* Small progressive enhancements. No dependencies. */

// Open / close confirmation dialogs.
document.querySelectorAll("[data-open-dialog]").forEach((btn) => {
  btn.addEventListener("click", () =>
    document.getElementById(btn.dataset.openDialog)?.showModal());
});
document.querySelectorAll("[data-close-dialog]").forEach((btn) => {
  btn.addEventListener("click", () => btn.closest("dialog").close());
});

// Submit the sort form as soon as the selection changes.
document.querySelectorAll("[data-autosubmit]").forEach((el) => {
  el.addEventListener("change", () => el.form.submit());
});

// Collection switcher: navigate when a collection is chosen.
document.querySelectorAll("[data-nav]").forEach((el) => {
  el.addEventListener("change", () => { window.location.href = el.value; });
});

// Live preview of the chosen image on the item form.
const fileInput = document.getElementById("image");
if (fileInput) {
  fileInput.addEventListener("change", () => {
    const file = fileInput.files[0];
    if (!file) return;
    const img = document.getElementById("preview-img");
    img.src = URL.createObjectURL(file);
    img.hidden = false;
    document.getElementById("preview-empty")?.remove();
  });
}

// Clicking an existing tag on the item form appends it to the tags field.
const tagsInput = document.getElementById("tags");
document.querySelectorAll("[data-add-tag]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const tags = tagsInput.value.split(",").map((t) => t.trim()).filter(Boolean);
    const tag = btn.dataset.addTag;
    if (!tags.some((t) => t.toLowerCase() === tag.toLowerCase())) tags.push(tag);
    tagsInput.value = tags.join(", ");
    tagsInput.focus();
  });
});

// "Take photo": open the phone camera, then hand the shot to the real upload field.
const cameraBtn = document.getElementById("camera-btn");
const cameraInput = document.getElementById("camera");
if (cameraBtn && cameraInput && fileInput) {
  cameraBtn.addEventListener("click", () => cameraInput.click());
  cameraInput.addEventListener("change", () => {
    if (!cameraInput.files.length) return;
    fileInput.files = cameraInput.files;
    fileInput.dispatchEvent(new Event("change"));
  });
}

// Gallery view: thumbnail size slider + show/hide details (remembered per browser).
const sizeInput = document.getElementById("tile-size");
const detailsMenu = document.getElementById("details-menu");
const remember = (key, value) => { try { localStorage.setItem(key, value); } catch (e) {} };
const recall = (key) => { try { return localStorage.getItem(key); } catch (e) { return null; } };
if (sizeInput) {
  sizeInput.value = recall("collection.tileSize") || sizeInput.value;
  sizeInput.addEventListener("input", () => {
    document.documentElement.style.setProperty("--tile-min", `${sizeInput.value}px`);
    remember("collection.tileSize", sizeInput.value);
  });
}
if (detailsMenu) {
  // Which details show under each image. Name/date/location/pin are hidden with CSS; cost is only
  // sent by the server when the URL has ?show=cost, so changing it reloads the page.
  const FIELDS = ["name", "date", "location", "cost", "pin"];
  const DEFAULTS = { name: 1, date: 1, location: 1, cost: 0, pin: 0 };
  let state;
  try { state = JSON.parse(recall("collection.details") || "null"); } catch (e) { state = null; }
  if (!state) {
    state = recall("collection.showDetails") === "0" ? { name: 0, date: 0, location: 0, cost: 0, pin: 0 } : { ...DEFAULTS };
  }
  const root = document.documentElement;
  const boxes = Object.fromEntries(FIELDS.map((f) => [f, detailsMenu.querySelector(`[data-detail="${f}"]`)]));
  const apply = () => {
    FIELDS.forEach((f) => root.classList.toggle(`hide-${f}`, !state[f]));
    root.classList.toggle("hide-details", FIELDS.every((f) => !state[f]));
  };
  FIELDS.forEach((f) => {
    boxes[f].checked = !!state[f];
    boxes[f].addEventListener("change", () => {
      state[f] = boxes[f].checked ? 1 : 0;
      remember("collection.details", JSON.stringify(state));
      apply();
      if (f === "cost") {
        const url = new URL(location.href);
        if (state.cost) url.searchParams.set("show", "cost"); else url.searchParams.delete("show");
        location.assign(url.toString());
      }
    });
  });
  apply();
  document.addEventListener("click", (e) => { if (!detailsMenu.contains(e.target)) detailsMenu.open = false; });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") detailsMenu.open = false; });
}

// Item form: choosing a trip fills in the date acquired with the trip's start date.
// A date typed by the user is never overwritten; only an empty field or a previous auto-fill.
const tripSelect = document.getElementById("trip_id");
const dateInput = document.getElementById("date_acquired");
if (tripSelect && dateInput) {
  const hint = document.getElementById("trip-hint");
  let lastAuto = "";
  const showHint = () => {
    const opt = tripSelect.selectedOptions[0];
    hint.textContent = opt && opt.dataset.dates ? `Trip dates: ${opt.dataset.dates}.` : "";
  };
  tripSelect.addEventListener("change", () => {
    showHint();
    const start = tripSelect.selectedOptions[0]?.dataset.start || "";
    if (dateInput.value === "" || dateInput.value === lastAuto) {
      dateInput.value = start;
      lastAuto = start;
    }
  });
  showHint();
}

// Background removal takes a few seconds: show progress and prevent double submits.
const bgBox = document.getElementById("remove_background");
if (bgBox && bgBox.form) {
  bgBox.form.addEventListener("submit", () => {
    const btn = bgBox.form.querySelector('button[type="submit"]');
    if (bgBox.checked && btn) {
      btn.textContent = "Removing background…";
      setTimeout(() => { btn.disabled = true; }, 0);
    }
  });
}
