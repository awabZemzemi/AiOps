// Each sign-in owns a separate client. Late replies cannot cross sessions.
export function createClient(expired) {
  const controller = new AbortController();
  let token, timer;
  function close() {
    clearTimeout(timer);
    token = null;
    controller.abort();
  }
  async function request(path, {method = "GET", body} = {}) {
    const headers = {};
    if (token) headers.Authorization = "Bearer " + token;
    if (body && !(body instanceof URLSearchParams)) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(body);
    }
    const response = await fetch(path, {method, body, headers, signal:controller.signal,
      cache:"no-store", redirect:"error"});
    const data = await response.json().catch(() => null);
    controller.signal.throwIfAborted();
    if (!response.ok) {
      if (response.status === 401 && token) expired();
      let detail = data?.detail ?? data?.answer;
      if (Array.isArray(detail)) detail = detail.map(d => d.loc.at(-1) + ": " + d.msg).join(" · ");
      throw new Error(typeof detail === "string" ? detail : "Request failed (HTTP " + response.status + ")");
    }
    if (data == null) throw new Error("The server returned an empty response.");
    return data;
  }
  async function login(form) {
    const result = await request("/auth/token", {method:"POST", body:new URLSearchParams(new FormData(form))});
    token = result.access_token;
    timer = setTimeout(expired, result.expires_in * 1000);
    return request("/auth/me");
  }
  return {request, login, close};
}
