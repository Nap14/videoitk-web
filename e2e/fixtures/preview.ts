import type { Page, Request } from '@playwright/test';

/** Requests from the page that actually went to the VideoITK API (fetch replaced in preview → none should). */
export class ApiTraffic {
  readonly requests: string[] = [];

  constructor(page: Page) {
    page.on('request', (r: Request) => {
      const url = new URL(r.url());
      if (url.pathname.startsWith('/api/')) this.requests.push(`${r.method()} ${url.pathname}`);
    });
  }
}

export interface DemoSlot {
  course_name: string;
  source_day_of_week: string;
  source_start_time: string;
}

/** The demo's random schedule, read the way the app reads it (from the in-browser fake API). */
export async function demoSchedule(page: Page): Promise<DemoSlot[]> {
  return page.evaluate(async () => (await (await fetch('/api/schedule')).json()).slots);
}

const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

/** "DD.MM.YY HH.MM <rest>.mp4" for the latest past date that falls on `day` at `time`. */
export function videoNameFor(day: string, time: string, rest = 'урок'): string {
  const d = new Date();
  d.setUTCHours(12, 0, 0, 0);
  do d.setUTCDate(d.getUTCDate() - 1);
  while (DAYS[d.getUTCDay()] !== day);
  const p = (n: number) => String(n).padStart(2, '0');
  return `${p(d.getUTCDate())}.${p(d.getUTCMonth() + 1)}.${String(d.getUTCFullYear()).slice(2)} ${time.replace(':', '.')} ${rest}.mp4`;
}
