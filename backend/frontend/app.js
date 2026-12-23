import {createClient} from "./api.js";
import {action, box, brand, el, icon} from "./ui.js";
import {loginPage} from "./pages/login.js";
import {investigatePage} from "./pages/investigate.js";
import {podsPage} from "./pages/pods.js";
import {usersPage} from "./pages/users.js";

const root = document.querySelector("#app");
const pages = {investigate:["Investigate", investigatePage], pods:["Pods", podsPage], users:["Users", usersPage]};
let session;

function signOut(notice = "") {
  session?.api.close();
  session = null;
  history.replaceState(null, "", location.pathname);
  render(notice);
}

async function signIn(form) {
  const api = createClient(() => signOut("Session expired. Sign in again."));
  try {
    const user = await api.login(form);
    session = {api, user, logout:() => signOut(), namespace:user.allowed_namespaces[0], history:[], drafts:new Map(), pending:false};
    render();
  } catch (error) {
    api.close();
    throw error;
  }
}

function render(notice = "") {
  document.querySelectorAll("dialog").forEach(d => d.close());
  if (!session) {
    document.title = "Sign in · AIOps";
    root.replaceChildren(loginPage(signIn, notice));
    return;
  }
  const current = session;
  const {user, namespace} = current;
  const allowed = user.role === "admin" ? ["investigate","pods","users"] : ["investigate","pods"];
  const requested = location.hash.slice(1);
  const route = allowed.includes(requested) ? requested : "investigate";
  if (route !== requested) history.replaceState(null, "", "#" + route);
  const [title, page] = pages[route];
  document.title = title + " · AIOps";
  function showMenu(open) {
    layout.classList.toggle("open", open);
    menu.setAttribute("aria-expanded", String(open));
    if (open) sidebar.querySelector("a").focus();
    else menu.focus();
  }
  const menu = action("Toggle navigation", "menu", () => showMenu(!layout.classList.contains("open")));
  menu.classList.add("menu");
  menu.setAttribute("aria-expanded","false");
  const sidebar = el("aside", {}, brand(),
    el("nav", {"aria-label":"Workspace"}, allowed.map(key =>
      el("a", {href:"#" + key, "aria-current":key === route ? "page" : null,
        onclick:() => { if (layout.classList.contains("open")) showMenu(false); }}, icon(key), pages[key][0]))),
    box("account row", box("avatar", user.username[0].toUpperCase()),
      box("identity", el("strong", {}, user.username), el("small", {}, user.role)),
      action("Sign out", "logout", () => signOut())));
  const selector = el("select", {"aria-label":"Namespace", onchange:event => {
    current.namespace = event.target.value;
    render();
  }}, user.allowed_namespaces.map(ns => el("option", {selected:ns === namespace}, ns)));
  const header = el("header", {class:"row"}, menu, el("h1", {}, title),
    route !== "users" && namespace ? box("namespace row", icon("layers"),
      el("span", {}, "Namespace"), selector, icon("down")) : null);
  const main = el("main", {class:"page " + route});
  const layout = box("layout", sidebar, box("workspace", header, main));
  layout.onkeydown = event => {
    if (event.key === "Escape" && layout.classList.contains("open")) showMenu(false);
  };
  layout.onclick = event => {
    if (layout.classList.contains("open") && !sidebar.contains(event.target) && !menu.contains(event.target))
      showMenu(false);
  };
  root.replaceChildren(layout);
  if (!namespace && route !== "users") {
    main.append(box("empty", el("h2", {}, "No namespaces assigned"),
      el("p", {}, "Ask an administrator to grant access to a namespace.")));
    return;
  }
  const rerender = () => { if (session === current) render(); };
  page(main, current, rerender);
}
window.addEventListener("hashchange", () => { if (session) render(); });
window.addEventListener("pagehide", () => signOut());
render();
