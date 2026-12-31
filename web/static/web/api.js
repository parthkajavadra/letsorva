// Every request from the website to the REST API goes through api().

export class ApiError extends Error {
  constructor(status, body) {
    super(firstMessage(body) || "Something went wrong. Please try again.");
    this.status = status; // 0 means we never got an answer
    this.fields = body && typeof body === "object" ? body : {};
  }
}

// DRF sends {"detail": "..."} for general errors and {"email": ["..."]} for form fields.
function firstMessage(body) {
  if (typeof body === "string") return body;
  if (Array.isArray(body)) return firstMessage(body[0]);
  if (body && typeof body === "object") return firstMessage(body.detail ?? Object.values(body)[0]);
  return "";
}

function cookie(name) {
  const pair = document.cookie.split("; ").find((c) => c.startsWith(name + "="));
  return pair ? decodeURIComponent(pair.slice(name.length + 1)) : "";
}

export async function api(method, path, body, headers = {}) {
  const options = { method, headers: { Accept: "application/json", ...headers } };
  // Proves the request came from our own page. Other sites can't read this cookie.
  if (method !== "GET") options.headers["X-CSRFToken"] = cookie("csrftoken");
  if (body instanceof FormData) {
    options.body = body; // the browser sets the content type, needed for file uploads
  } else if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch("/api" + path, options);
  } catch {
    throw new ApiError(0, "Couldn't reach the store. Check your connection and try again.");
  }
  const isJson = response.headers.get("content-type")?.includes("application/json");
  const data = isJson ? await response.json() : null;
  if (!response.ok) throw new ApiError(response.status, data);
  return data;
}
