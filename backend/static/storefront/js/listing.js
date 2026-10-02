// "Load more" (P4-T03): fetch the next cursor page as an HTML fragment and append it; without JS the link
// still works as a normal page. Skeleton cards show while it loads.
const listing = document.querySelector("[data-listing]");

function skeletons(count) {
  return Array.from({ length: count }, () => {
    const cell = document.createElement("div");
    cell.className = "col-6 col-xl-3 col-lg-4 col-md-4 m-b30";
    cell.innerHTML = '<div class="card-skeleton" aria-hidden="true"></div>';
    return cell;
  });
}

listing?.addEventListener("click", async (event) => {
  const link = event.target.closest("[data-load-more]");
  if (!link) return;
  event.preventDefault();
  const holder = link.closest(".listing-more");
  const placeholders = skeletons(4);
  holder.replaceWith(...placeholders);
  listing.setAttribute("aria-busy", "true");
  try {
    const response = await fetch(link.href, { headers: { "X-Fragment": "listing" } });
    if (!response.ok) throw new Error(String(response.status));
    const template = document.createElement("template");
    template.innerHTML = await response.text();
    placeholders.forEach((cell) => cell.remove());
    listing.append(...template.content.children);
  } catch {
    window.location.href = link.href; // fall back to the plain page
  } finally {
    listing.removeAttribute("aria-busy");
  }
});
