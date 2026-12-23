import {badge, box, button, el, field, panel, status, table} from "../ui.js";

export function usersPage(main, session, render) {
  const feedback = status();
  const results = box("results");
  const prev = button("Previous", () => load(offset - 25));
  const next = button("Next", () => load(offset + 25));
  const add = button("Create user", () => edit(), "primary", "plus");
  const count = el("small");
  let offset = 0;
  main.append(box("collection", box("row split wrap", el("h2", {}, "Workspace users"), add),
    feedback, results, box("row pagination", count, prev, next)));

  async function load(start) {
    prev.disabled = next.disabled = true;
    feedback.textContent = "Loading users…";
    results.replaceChildren();
    try {
      const users = await session.api.request("/users?limit=26&offset=" + start);
      offset = start;
      results.append(table(["Username","Role","Namespaces","Status","Manage"], users.slice(0,25).map(u =>
        [u.username + (u.id === session.user.id ? " (you)" : ""), u.role,
          u.allowed_namespaces.join(", ") || "None", u.is_active ? badge("Active","green") : badge("Disabled"),
          button("Edit", () => edit(u), "quiet")])));
      feedback.textContent = users.length ? "" : "No users found.";
      count.textContent = "Page " + (offset/25 + 1);
      prev.disabled = !offset;
      next.disabled = users.length <= 25;
    } catch (error) { feedback.textContent = error.message; }
  }

  function edit(user) {
    const username = el("input", {required:true, minlength:3, maxlength:64, autocomplete:"off"});
    const password = el("input", {type:"password", required:true, autocomplete:"new-password", maxlength:1024});
    const role = el("select", {}, el("option", {value:"operator"}, "Operator"), el("option", {value:"admin"}, "Admin"));
    role.value = user?.role || "operator";
    const syncPassword = () => { password.minLength = role.value === "operator" ? 12 : 1; };
    role.onchange = syncPassword;
    syncPassword();
    const namespaces = el("textarea", {rows:3, placeholder:"aiops, default"});
    namespaces.value = user?.allowed_namespaces.join(", ") || "";
    const active = el("input", {type:"checkbox", checked:user?.is_active ?? true});
    const save = el("button", {class:"primary"}, user ? "Save changes" : "Create user");
    const error = status();
    const form = el("form", {class:"stack"},
      user ? null : field("Username", username), user ? null : field("Password", password),
      field("Role", role), field("Allowed namespaces, separated by commas", namespaces),
      el("label", {class:"row"}, active, "Active account"), error, save);
    const dialog = panel(user ? "Edit " + user.username : "Create user", form);
    form.onsubmit = async event => {
      event.preventDefault();
      if (save.disabled) return;
      const body = {role:role.value, is_active:active.checked,
        allowed_namespaces:namespaces.value.split(",").map(n => n.trim()).filter(Boolean)};
      if (user) {
        // Avoid overwriting unrelated account changes made while the form was open.
        if (body.role === user.role) delete body.role;
        if (body.is_active === user.is_active) delete body.is_active;
        if (body.allowed_namespaces.join(",") === user.allowed_namespaces.join(",")) delete body.allowed_namespaces;
        if (!Object.keys(body).length) return dialog.close();
      } else Object.assign(body, {username:username.value.trim(), password:password.value});
      save.disabled = true;
      try {
        const updated = await session.api.request(user ? "/users/" + user.id : "/users",
          {method:user ? "PATCH" : "POST", body});
        dialog.close();
        if (updated.id === session.user.id) {
          session.user = updated;
          session.history = session.history.filter(r => updated.allowed_namespaces.includes(r.namespace));
          session.drafts.clear();
          session.namespace = updated.allowed_namespaces[0];
          if (!updated.is_active) session.logout();
          else render();
        } else if (main.isConnected) await load(offset);
      } catch (e) {
        error.textContent = e.message;
        save.disabled = false;
      }
    };
  }
  load(0);
}
