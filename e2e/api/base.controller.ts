import type { APIRequestContext, APIResponse } from '@playwright/test';

export type Method = 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';

/** Shared plumbing of every API controller: auth header, JSON, readable errors. */
export abstract class BaseController {
  constructor(
    protected readonly request: APIRequestContext,
    protected readonly token: string | null
  ) {}

  /** Raw call, for tests that check a status code (e.g. 403). */
  send(method: Method, path: string, data?: unknown): Promise<APIResponse> {
    return this.request.fetch(path, {
      method,
      data,
      headers: this.token ? { Authorization: `Bearer ${this.token}` } : {},
    });
  }

  protected async json<T>(method: Method, path: string, data?: unknown): Promise<T> {
    const r = await this.send(method, path, data);
    if (!r.ok()) throw new Error(`API ${method} ${path} → ${r.status()} ${await r.text()}`);
    return (await r.json()) as T;
  }
}
