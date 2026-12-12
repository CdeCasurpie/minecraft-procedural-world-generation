"use strict";

const switches = [...document.querySelectorAll(".demo-switch button")];
for (const button of switches) {
  button.addEventListener("click", () => {
    for (const item of switches) {
      const active = item === button;
      const panel = document.getElementById(item.getAttribute("aria-controls"));
      item.setAttribute("aria-pressed", String(active));
      panel.hidden = !active;
      if (active && panel.dataset.src && !panel.hasAttribute("src")) panel.src = panel.dataset.src;
    }
  });
}

for (const select of document.querySelectorAll("[data-gallery]")) {
  const gallery = select.closest(".demo-gallery");
  select.addEventListener("change", () => {
    for (const figure of gallery.querySelectorAll("figure[data-view]")) {
      figure.hidden = figure.dataset.view !== select.value;
    }
  });
}
