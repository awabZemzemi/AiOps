import {badge, box, button, el, icon, panel, status, table} from "../ui.js";

function phase(name) {
  const tone = {Running:"green", Succeeded:"green", Pending:"amber", Failed:"red"}[name];
  return badge(name || "Unknown", tone);
}
const ready = value => value == null ? badge("Unknown") : value ? badge("Ready","green") : badge("Not ready","amber");
const state = s => s ? [s.state, s.reason, s.exit_code != null ? "exit " + s.exit_code : null,
  s.message].filter(Boolean).join(" · ") : "—";

function overview({pod, containers}) {
  return box("stack",
    box("row", phase(pod.phase), el("span", {}, "Node " + (pod.node_name || "unassigned"))),
    containers.map(c => box("inset", el("h3", {}, c.name),
      el("dl", {}, el("dt", {}, "Image"), el("dd", {}, c.image || "—"),
        el("dt", {}, "State"), el("dd", {}, state(c.state)),
        el("dt", {}, "Readiness"), el("dd", {}, ready(c.ready)),
        el("dt", {}, "Restarts"), el("dd", {}, c.restart_count ?? "—"),
        el("dt", {}, "Previous exit"), el("dd", {}, state(c.previous_termination))))),
    (pod.conditions || []).filter(c => c.status !== "True").map(c =>
      el("p", {}, [c.type, c.reason, c.message].filter(Boolean).join(" · "))));
}

function logs({logs}) {
  const items = Object.entries(logs);
  if (!items.length) return el("p", {}, "No logs available.");
  return box("stack", items.map(([name, streams]) => box("stack", el("h3", {}, name),
    ["current","previous"].map(key => box("stream", el("h4", {}, key + " logs"),
      el("pre", {}, streams[key] == null ? "Unavailable" : streams[key] || "Empty log stream"))))));
}

function events({events}) {
  if (!events.length) return el("p", {}, "No events returned for this Pod.");
  return box("stack", events.map(e => box("inset",
    box("row", badge(e.type || "Event", e.type === "Warning" ? "amber" : ""), el("strong", {}, e.reason || "—"),
      el("small", {}, e.count != null ? "× " + e.count : "")),
    el("p", {}, e.message || "—"), el("small", {}, e.last_observed_at || e.first_observed_at || ""))));
}

function metrics({metrics, containers}) {
  const usage = new Map((metrics?.containers || []).map(c => [c.name,c]));
  return box("stack",
    el("p", {}, usage.size ? "Latest sample · " + (metrics.timestamp || "time unavailable") : "Current usage unavailable."),
    containers.map(c => box("stack", el("h3", {}, c.name),
      table(["Resource","Usage","Request","Limit"], ["cpu","memory"].map(key =>
        [key === "cpu" ? "CPU" : "Memory", usage.get(c.name)?.[key], c.resources?.requests?.[key],
          c.resources?.limits?.[key]])))));
}

async function inspect(session, name) {
  const {namespace} = session;
  const data = box("stack", status("Loading evidence…"));
  const investigate = button("Investigate with AI", () => {
    session.drafts.set(namespace, "Investigate Pod " + name + " and explain its current health and any issues.");
    dialog.close();
    location.hash = "investigate";
  }, "primary", "investigate");
  const dialog = panel(name, box("stack", box("row split wrap", badge(namespace), investigate), data));
  try {
    const report = await session.api.request("/api/v1/pods/" + namespace + "/" + encodeURIComponent(name) + "/evidence");
    if (!dialog.open) return;
    const tabs = box("tabs");
    const view = box("tab-view");
    for (const [text, render] of Object.entries({Overview:overview, Logs:logs, Events:events, Metrics:metrics})) {
      const tab = button(text, () => {
        for (const other of tabs.children) other.setAttribute("aria-pressed", String(other === tab));
        view.replaceChildren(render(report));
      }, "quiet");
      tabs.append(tab);
    }
    data.replaceChildren(tabs);
    if (report.collection_errors.length) {
      data.append(el("details", {}, el("summary", {}, "Some evidence is unavailable"),
        report.collection_errors.map(err => el("p", {}, [err.container, err.operation, err.message].filter(Boolean).join(" · ")))));
    }
    data.append(view);
    tabs.firstChild.click();
  } catch (error) { data.replaceChildren(status(error.message)); }
}

export function podsPage(main, session) {
  let list = [];
  const feedback = status();
  const results = box("results");
  const search = el("input", {type:"search", placeholder:"Search Pods", "aria-label":"Search Pods", oninput:filter});
  const refresh = button("Refresh", load, "", "refresh");
  function filter() {
    const pods = list.filter(p => p.name.includes(search.value.trim().toLowerCase()));
    results.replaceChildren(pods.length ? table(["Pod name","Phase","Readiness","Restarts","Details"],
      pods.map(p => [el("code", {}, p.name),phase(p.phase),ready(p.ready),p.restart_count,
        button("View", () => inspect(session, p.name), "quiet")])) :
      box("empty", list.length ? "No matching Pods." : "No Pods returned for this namespace."));
  }
  async function load() {
    refresh.disabled = search.disabled = true;
    results.replaceChildren();
    feedback.textContent = "Loading Pods…";
    try {
      const data = await session.api.request("/api/v1/pods/" + session.namespace);
      list = data.pods;
      feedback.textContent = data.truncated || data.collection_errors.length
        ? "Showing a partial list. Some Pods may be missing." : "";
      filter();
      search.disabled = false;
    } catch (error) { feedback.textContent = error.message; }
    finally { refresh.disabled = false; }
  }
  main.append(box("collection", box("row split", box("input search", icon("search"), search), refresh),
    feedback, results));
  load();
}
