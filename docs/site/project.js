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

function openChapter() {
  const chapter = document.getElementById(location.hash.slice(1));
  if (chapter?.matches(".chapters details")) chapter.open = true;
}
window.addEventListener("hashchange", openChapter);
openChapter();
