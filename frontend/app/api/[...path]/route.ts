// Proxy every /api/* request to the backend, with a generous timeout.
//
// We use a Route Handler (not a next.config rewrite) because the rewrite proxy
// times out around 30s, and a cold-ish search or a long rerank can take longer.
// This keeps the browser same-origin (no CORS/IPv6/PNA issues) while allowing
// slow backend calls to finish.

const BACKEND = process.env.BACKEND_URL || "http://127.0.0.1:8000";

export const dynamic = "force-dynamic";
export const maxDuration = 300; // seconds (Node runtime)

async function proxy(req: Request, path: string[]): Promise<Response> {
  const search = new URL(req.url).search;
  const target = `${BACKEND}/${path.join("/")}${search}`;

  const method = req.method.toUpperCase();
  const hasBody = method !== "GET" && method !== "HEAD";

  const init: RequestInit & { duplex?: "half" } = {
    method,
    headers: { "content-type": req.headers.get("content-type") || "application/json" },
    // give the backend up to ~4 minutes (model load + search)
    signal: AbortSignal.timeout(240_000),
  };
  if (hasBody) {
    init.body = await req.text();
    init.duplex = "half";
  }

  try {
    const res = await fetch(target, init);
    const body = await res.text();
    return new Response(body, {
      status: res.status,
      headers: { "content-type": res.headers.get("content-type") || "application/json" },
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : "proxy error";
    return new Response(JSON.stringify({ detail: `Cannot reach the API: ${message}` }), {
      status: 502,
      headers: { "content-type": "application/json" },
    });
  }
}

type Ctx = { params: { path: string[] } };

export async function GET(req: Request, ctx: Ctx) {
  return proxy(req, ctx.params.path);
}
export async function POST(req: Request, ctx: Ctx) {
  return proxy(req, ctx.params.path);
}
