// PDP gallery: thumbnails swap the main image; a colour swatch shows that variant's first image (no reload).
const main = document.getElementById("pdp-main-image");
const thumbs = [...document.querySelectorAll(".pdp-thumb")];

function show(src) {
  if (main && src) main.src = src;
}

thumbs.forEach((thumb) => thumb.addEventListener("click", () => show(thumb.dataset.src)));
document.querySelectorAll(".pdp-swatch").forEach((swatch) => {
  swatch.addEventListener("click", () => {
    document.querySelectorAll(".pdp-swatch").forEach((other) => other.setAttribute("aria-pressed", "false"));
    swatch.setAttribute("aria-pressed", "true");
    const match = thumbs.find((thumb) => thumb.dataset.variant === swatch.dataset.variant);
    if (match) show(match.dataset.src);
  });
});

// The picked thumbnail is marked (the CSS ring), so the shopper sees which picture is shown.
thumbs.forEach((thumb) => thumb.addEventListener("click", () => {
  thumbs.forEach((other) => other.classList.toggle("is-active", other === thumb));
}));
