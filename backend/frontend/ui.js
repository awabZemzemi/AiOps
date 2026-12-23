// Use text nodes for all API content, including model answers and Pod logs.
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== false && value != null) node.setAttribute(key, value);
  }
  node.append(...children.flat().filter(value => value != null));
  return node;
}

const paths = {
  user: "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2",
  users: "M14 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M2 21v-1a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v1 M17 4a4 4 0 0 1 0 8 M19 15q3 1 3 6",
  lock: "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3",
  eye: "M2 12Q12 -4 22 12Q12 28 2 12Z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  hidden: "M3 3l18 18 M9 5q7-2 13 7l-3 4 M5 8l-3 4q5 9 13 7",
  arrow: "M4 12h16m-7-7 7 7-7 7",
  send: "M12 20V4m-7 7 7-7 7 7",
  logout: "M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5",
  investigate: "M19 11a8 8 0 1 1-16 0 8 8 0 1 1 16 0 M17 17l5 5 M6 11h2l2-4 2 8 2-4h2",
  pods: "M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5 M12 12v10",
  layers: "M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5",
  plus: "M12 5v14 M5 12h14",
  close: "M6 6l12 12 M6 18 18 6",
  refresh: "M3 11a9 9 0 0 1 16-5l2 3 M21 3v6h-6 M21 13a9 9 0 0 1-16 5l-2-3 M3 21v-6h6",
  pulse: "M2 12h5l3-9 4 18 3-9h5",
  clock: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 2",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6",
  copy: "M9 9h12v12H9z M15 6V3H3v12h3",
  shield: "M12 2 4 5v6q0 7 8 11 8-4 8-11V5Z M9 12l2 2 4-4",
  menu: "M3 6h18M3 12h18M3 18h18",
  down: "m6 9 6 6 6-6",
};

export function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", paths[name]);
  svg.append(path);
  return svg;
}

export const box = (cls, ...items) => el("div", {class: cls}, ...items);
export const brand = () => box("brand", el("img", {src:"/ui/mark.svg", alt:""}), "AIOps");
export const button = (label, onclick, cls = "", glyph) =>
  el("button", {type:"button", class:cls, onclick}, glyph ? icon(glyph) : null, label);
export const action = (label, glyph, onclick) =>
  el("button", {type:"button", class:"icon", "aria-label":label, title:label, onclick}, icon(glyph));
export const status = (text = "") => el("p", {role:"status", class:"status"}, text);
export const field = (label, input) => el("label", {}, label, input);
export const badge = (text, tone = "") => el("span", {class:"badge " + tone}, text);
export function table(headers, rows) {
  return box("table-wrap", el("table", {},
    el("thead", {}, el("tr", {}, headers.map(h => el("th", {scope:"col"}, h)))),
    el("tbody", {}, rows.map(row => el("tr", {}, row.map((v, i) =>
      el("td", {"data-label":headers[i]}, v ?? "—")))))));
}

export function panel(title, content) {
  const dialog = el("dialog", {"aria-labelledby":"panel-title"},
    box("row split", el("h2", {id:"panel-title"}, title),
      action("Close", "close", () => dialog.close())), content);
  document.body.append(dialog);
  dialog.addEventListener("close", () => dialog.remove(), {once:true});
  dialog.showModal();
  return dialog;
}
