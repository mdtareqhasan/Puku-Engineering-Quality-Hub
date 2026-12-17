// Typed fetch helpers for the PEQH API (/api/v1, proxied by Vite in dev).
// Errors follow the API envelope: { error: { code, message, details } }.

export async function apiGet<T>(path: string): Promise<T> {
  const res = await fetch(path, { headers: { Accept: "application/json" } });
  if (!res.ok) throw await toError(res);
  return (await res.json()) as T;
}

export async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw await toError(res);
  return (await res.json()) as T;
}

export async function apiPatch<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(path, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw await toError(res);
  return (await res.json()) as T;
}

async function toError(res: Response): Promise<Error> {
  let message = `HTTP ${res.status}`;
  try {
    const data = await res.json();
    if (data?.error?.message) message = `${data.error.code}: ${data.error.message}`;
    else if (data?.detail) message = JSON.stringify(data.detail);
  } catch {
    /* keep HTTP status message */
  }
  return new Error(message);
}

export function errText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
