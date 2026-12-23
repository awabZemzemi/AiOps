import {action, box, brand, el, icon, status} from "../ui.js";

export function loginPage(signIn, notice) {
  const password = el("input", {name:"password", type:"password", autocomplete:"current-password",
    required:true, placeholder:"Enter your password"});
  const reveal = action("Show password", "eye", () => {
    const show = password.type === "password";
    password.type = show ? "text" : "password";
    reveal.title = show ? "Hide password" : "Show password";
    reveal.setAttribute("aria-label", reveal.title);
    reveal.replaceChildren(icon(show ? "hidden" : "eye"));
  });
  const user = el("input", {name:"username", autocomplete:"username", autocapitalize:"none",
    required:true, placeholder:"Enter your username", maxlength:64});
  const feedback = status(notice);
  const submit = el("button", {class:"primary"}, "Sign in", icon("arrow"));
  const form = el("form", {class:"login-card", method:"post", action:"/auth/token"},
    el("h1", {}, "Sign in"), el("p", {}, "Access your Kubernetes workspace."),
    el("label", {for:"username"}, "Username"), box("input", icon("user"), user),
    el("label", {for:"password"}, "Password"), box("input", icon("lock"), password, reveal),
    feedback, submit);
  user.id = "username";
  password.id = "password";
  form.onsubmit = async event => {
    event.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    submit.textContent = "Signing in…";
    feedback.textContent = "";
    try { await signIn(form); }
    catch (error) {
      feedback.textContent = error.message;
      password.value = "";
      password.focus();
      submit.replaceChildren("Sign in", icon("arrow"));
      submit.disabled = false;
    }
  };
  return el("main", {class:"login"}, brand(), form,
    box("caption", icon("shield"), "Read-only Kubernetes diagnostics"));
}
