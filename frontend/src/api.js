const BASE_URL = import.meta.env.VITE_API_URL || "/api";

async function request(path, { method = "GET", body, token } = {}) {
  const res = await fetch(`${BASE_URL}${path}`, {
    method,
    headers: {
      ...(body ? { "Content-Type": "application/json" } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const err = new Error(data.detail || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

export function signup(email, password) {
  return request("/auth/signup", { method: "POST", body: { email, password } });
}

export function login(email, password) {
  return request("/auth/login", { method: "POST", body: { email, password } });
}

export function getSettings(token) {
  return request("/settings", { token });
}

export function getReels(token, { limit = 30, offset = 0 } = {}) {
  return request(`/reels?limit=${limit}&offset=${offset}`, { token });
}

export function ask(token, q) {
  return request(`/ask?q=${encodeURIComponent(q)}`, { token });
}

export function getCategories(token) {
  return request("/categories", { token });
}

export function updateSettings(token, allow_llm_subcategories) {
  return request("/settings", { method: "PUT", token, body: { allow_llm_subcategories } });
}

export function chat(token, message, conversationId) {
  return request("/chat", {
    method: "POST",
    token,
    body: { message, conversation_id: conversationId ?? null },
  });
}

export function getConversations(token) {
  return request("/conversations", { token });
}

export function getConversation(token, id) {
  return request(`/conversations/${id}`, { token });
}

export function getLibraryStatus(token) {
  return request("/library/status", { token });
}
