import type { BrowserContext, Page } from '@playwright/test';

/** Any SendPulse page (the school can point the token button at its own SendPulse address). */
export const SENDPULSE_URL = /^https:\/\/([a-z0-9-]+\.)*sendpulse\.(com|ua)\//;

/**
 * Stands in for SendPulse in the whole browser context: every SendPulse page is a blank stub, and its
 * API answers {}. The real bookmarklet code runs on it, exactly as from the bookmarks bar.
 */
export class FakeSendPulse {
  constructor(private readonly context: BrowserContext) {}

  async install(): Promise<void> {
    await this.context.route(SENDPULSE_URL, async (route) => {
      if (route.request().resourceType() === 'document') {
        await route.fulfill({ contentType: 'text/html', body: '<!doctype html><html><body><h1>SendPulse (e2e)</h1></body></html>' });
      } else {
        await route.fulfill({ json: {} });
      }
    });
  }

  /** A JWT-shaped token valid for an hour (never sent to the real SendPulse). */
  static token(): string {
    const b64 = (o: object) => Buffer.from(JSON.stringify(o)).toString('base64url');
    return `${b64({ alg: 'RS256', typ: 'JWT' })}.${b64({ sub: 'e2e', exp: Math.floor(Date.now() / 1000) + 3600 })}.e2e-signature`;
  }

  /** On a SendPulse tab: the teacher clicks the bookmark, then SendPulse's own app makes an API call. */
  async useBookmarklet(tab: Page, bookmarkletCode: string, token: string): Promise<void> {
    await tab.evaluate(bookmarkletCode);
    await tab.evaluate((t) => fetch('/edu-service/api/courses', { headers: { Authorization: `Bearer ${t}` } }), token);
  }
}
