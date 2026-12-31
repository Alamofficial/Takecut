"use strict";
const paths = {
  mark: "M3 10v4m4.5-8v12M12 2v20m4.5-15v10M21 9v6",
  wave: "M2 10v4M6 6v12M10 3v18M14 7v10M18 5v14m4-10v6",
  studio: "M3 4h7v7H3zM14 4h7v7h-7zM3 15h7v5H3zM14 15h7v5h-7z",
  clock: "M3 12a9 9 0 1 0 3-6L3 9m0-5v5h5m4-2v5l3 2",
  gear: "M10 2h4l.7 2.3 1.9.9 2.4-.9 2.1 3.6-1.7 1.9.2 2.2 1.9 1.9-2.1 3.8-2.4-.5-2 1.2-.9 3.1H10l-.9-3.1-2-1.2-2.4.5-2.1-3.8 1.9-1.9.2-2.2L3 7.9l2.1-3.6 2.4.9 1.9-.9Z M15.5 11.6a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0",
  layers: "m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5",
  doc: "M5 2h9l5 5v13a2 2 0 0 1-2 2H5a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1ZM14 2v6h5M8 12h7M8 16h5",
  info: "M22 12a10 10 0 1 0-20 0 10 10 0 1 0 20 0M12 11v5m0-9v.4",
  export: "M12 3v12m-5-5 5 5 5-5M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4",
  folder:
    "M2 7V5a1 1 0 0 1 1-1h6l3 3h9a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2zM2 10h20",
  check: "m5 12 4 4L19 6",
  x: "m6 6 12 12M6 18 18 6",
  plus: "M12 4v16M4 12h16",
  adjust:
    "M3 6h3m4 0h11M3 12h11m4 0h3M3 18h5m4 0h9M6 4v4h4V4zM14 10v4h4v-4zM8 16v4h4v-4z",
  reset: "M4 10a8 8 0 1 1 1 7M4 4v6h6",
  chip: "M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
  bolt: "m14 2-10 12h7l-1 8 10-13h-7Z",
  shield:
    "M12 2 3.5 6v5c0 5 3.5 9 8.5 11 5-2 8.5-6 8.5-11V6ZM8.5 12l2.5 2.5 5-5",
  spark: "m10 5 2.2 6L18 13l-5.8 2.2L10 21l-2-5.8L2 13l6-2ZM19 2v6M16 5h6",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  external: "M14 3h7v7m0-7L10 14M10 5H4v15h15v-6",
  play: "M7 4v16l13-8Z",
  pause: "M8 5v14m8-14v14",
};
function icon(k) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("aria-hidden", "true");
  const p = document.createElementNS(s.namespaceURI, "path");
  p.setAttribute("d", paths[k]);
  s.append(p);
  return s;
}
document
  .querySelectorAll("[data-i]")
  .forEach((el) => el.replaceChildren(icon(el.dataset.i)));
