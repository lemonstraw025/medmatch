// Typed client for the MedMatch FastAPI backend.

import type {
  CheckResponse,
  IntakeForm,
  NarrowResponse,
  ProfileResults,
  SessionResponse,
} from "./types";

// Same-origin by default: calls go to "/api/*", which Next.js proxies to the
// backend (see next.config.js). This sidesteps every cross-origin pitfall.
// Set NEXT_PUBLIC_API_URL only if you want to hit the backend directly.
const BASE = process.env.NEXT_PUBLIC_API_URL || "/api";

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = "";
    try {
      const raw = await res.text();
      // Prefer a JSON `detail` field; never surface a raw HTML error page.
      try {
        const j = JSON.parse(raw);
        detail = typeof j?.detail === "string" ? j.detail : raw;
      } catch {
        detail = /^\s*</.test(raw) ? "" : raw;
      }
    } catch {
      /* ignore */
    }
    detail = detail.trim().slice(0, 300);
    throw new Error(
      detail ? `${detail}` : `Something went wrong (${res.status}). Please try again.`,
    );
  }
  return res.json() as Promise<T>;
}

export const api = {
  createSession: (form: IntakeForm) => post<SessionResponse>("/session", form),

  checkTrial: (nctId: string, sessionId: string) =>
    post<CheckResponse>(`/trials/${nctId}/check`, { session_id: sessionId }),

  answer: (sessionId: string, attribute: string, answer: string) =>
    post<ProfileResults>("/answer", { session_id: sessionId, attribute, answer }),

  narrowDown: (sessionId: string, done = false) =>
    post<NarrowResponse>("/narrow-down", { session_id: sessionId, done }),

  chat: (sessionId: string, message: string) =>
    post<ProfileResults>("/chat", { session_id: sessionId, message }),
};

export { BASE as API_BASE };
