import {box, button, el, icon, status} from "../ui.js";

const prompts = [
  ["refresh", "Why is my Pod restarting?"],
  ["pulse", "Check workload health"],
  ["clock", "Why is my Pod pending?"],
];

// Support the agent's short lists, inline code and emphasis without parsing HTML.
function answer(text) {
  const body = box("answer");
  let list;
  for (const line of text.split("\n")) {
    if (!line.trim()) continue;
    const bullet = /^\s*[-*+]\s+/.test(line);
    if (bullet && !list) {
      list = el("ul");
      body.append(list);
    }
    if (!bullet) list = null;
    const item = el(bullet ? "li" : "p");
    const clean = line.replace(/^\s*(?:[-*+]|#{1,6})\s+/, "");
    for (const part of clean.split(/(`[^`]+`|\*\*[^*]+\*\*)/g)) {
      if (part.startsWith("`") && part.endsWith("`")) item.append(el("code", {}, part.slice(1,-1)));
      else if (part.startsWith("**") && part.endsWith("**")) item.append(el("strong", {}, part.slice(2,-2)));
      else item.append(part);
    }
    (list || body).append(item);
  }
  return body;
}

const seconds = ms => ms == null ? "—" : (ms / 1000).toFixed(2) + " s";

function result(entry) {
  const card = el("article", {}, box("question", entry.text));
  const heading = box("row result-title", el("img", {src:"/ui/mark.svg", alt:""}), "AIOps");
  card.append(heading);
  if (entry.error) {
    card.append(status(entry.error));
  } else if (!entry.data) {
    const loading = box("row loading", el("span", {class:"spinner"}), el("span", {role:"status"}, "Investigating…"),
      el("time"));
    const tick = () => {
      loading.lastChild.textContent = Math.floor((Date.now() - entry.started) / 1000) + " s";
      if (!card.isConnected) clearInterval(timer);
    };
    const timer = setInterval(tick, 1000);
    card.append(loading);
  } else {
    const {metadata:m, answer:text, investigation_id:id} = entry.data;
    const copy = button("Copy", async () => {
      try {
        await navigator.clipboard.writeText(text);
        copy.textContent = "Copied";
      } catch { copy.textContent = "Select text to copy"; }
    }, "quiet", "copy");
    heading.append(copy);
    const details = el("dl");
    for (const [label, value] of [
      ["Duration",seconds(m.duration_ms)],["Model time",seconds(m.model_duration_ms)],
      ["Tool calls",m.tool_call_count],["Tools",m.tools_used.join(", ") || "None"],
      ["Input tokens",m.input_tokens],["Output tokens",m.output_tokens],["Investigation ID",id],
    ]) details.append(el("dt", {}, label), el("dd", {}, value ?? "—"));
    card.append(answer(text), el("details", {}, el("summary", {}, "Investigation details"), details));
  }
  return card;
}

export function investigatePage(main, session) {
  const {namespace, drafts, history} = session;
  const entries = history.filter(item => item.namespace === namespace);
  const chat = box("chat", entries.map(result));
  const input = el("textarea", {rows:3, maxlength:8192, "aria-label":"Investigation question",
    placeholder:"Ask about a Pod or describe a symptom…"});
  input.value = drafts.get(namespace) || "";
  const send = el("button", {class:"primary send", "aria-label":"Send investigation", title:"Send investigation"}, icon("send"));
  const feedback = status();
  const form = el("form", {class:"composer"}, input,
    box("row split", box("caption", icon("shield"), "Read-only investigation"), send));
  const sync = () => {
    drafts.set(namespace, input.value);
    send.disabled = session.pending || !input.value.trim();
    feedback.textContent = session.pending && !entries.some(e => !e.error && !e.data)
      ? "An investigation is running in another namespace." : "";
  };
  input.oninput = sync;
  input.onkeydown = event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!send.disabled) form.requestSubmit();
    }
  };
  const suggestions = box("suggestions", prompts.map(([glyph,text]) =>
    button(text, () => { input.value = text; sync(); input.focus(); }, "suggestion", glyph)));
  const intro = box("intro", box("hero-mark", el("img", {src:"/ui/mark.svg", alt:""})),
    el("h2", {}, "What would you like to investigate?"));
  const area = box("conversation", chat, intro, form, feedback, suggestions,
    el("small", {class:"hint"}, "Each question starts an independent investigation."));
  function update() {
    area.classList.toggle("active", !!entries.length);
    sync();
    if (entries.length) chat.scrollTop = chat.scrollHeight;
  }
  main.append(area);
  update();
  if (input.value) input.focus();
  form.onsubmit = async event => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text || session.pending) return;
    const message = "Namespace: " + namespace + "\n" + text;
    if (new TextEncoder().encode(message).length > 8192) {
      feedback.textContent = "Shorten the question to fit the 8 KiB request limit.";
      return;
    }
    const entry = {namespace, text, started:Date.now()};
    session.pending = true;
    history.push(entry);
    input.value = "";
    entries.push(entry);
    chat.append(result(entry));
    update();
    try {
      entry.data = await session.api.request("/agent/investigate", {method:"POST", body:{namespace, message}});
    } catch (error) { entry.error = error.message; }
    finally {
      session.pending = false;
      session.updateChat(entry);
    }
  };
  session.updateChat = entry => {
    if (!main.isConnected) return;
    const index = entries.indexOf(entry);
    if (index < 0) return sync();
    chat.children[index].replaceWith(result(entry));
    update();
  };
}
