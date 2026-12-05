const TOKEN_STORAGE_KEY = 'videoitk_access_token';

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

/** Error thrown by apiFetch: keeps HTTP status and the structured `detail` from FastAPI. */
export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(message: string, status: number, detail: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }

  /** Machine-readable code when the backend sends `detail: {code, message}` (e.g. 'slot_conflict'). */
  get code(): string | undefined {
    const d = this.detail as { code?: unknown } | null;
    return d && typeof d === 'object' && typeof d.code === 'string' ? d.code : undefined;
  }
}

export async function apiFetch<T = unknown>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (
    options.body &&
    typeof options.body === 'string' &&
    !headers.has('Content-Type')
  ) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(path, { ...options, headers });
  if (!res.ok) {
    let message = `Помилка запиту (${res.status})`;
    let detail: unknown = null;
    try {
      const errJson = await res.json();
      detail = errJson.detail;
      if (typeof detail === 'string') {
        message = detail;
      } else if (detail && typeof detail === 'object' && typeof (detail as { message?: unknown }).message === 'string') {
        message = (detail as { message: string }).message;
      }
    } catch {
      // ignore
    }
    throw new ApiError(message, res.status, detail);
  }
  return (await res.json()) as T;
}
