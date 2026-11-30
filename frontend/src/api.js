const BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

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
    throw new Error(data.detail || `Request failed (${res.status})`);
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

export function getReels(token) {
  return request("/reels", { token });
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
