/** Small timezone helpers for the demo (the real conversions live on the backend). */
export const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'] as const;
export type Day = (typeof DAYS)[number];

function parts(d: Date, tz: string) {
  const p = new Intl.DateTimeFormat('en-GB', {
    timeZone: tz,
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
  }).formatToParts(d);
  const get = (t: string) => Number(p.find((x) => x.type === t)?.value);
  return { y: get('year'), m: get('month'), d: get('day'), h: get('hour'), min: get('minute'), s: get('second') };
}

/** Instant of a wall-clock time in a timezone. */
export function zonedToInstant(y: number, m: number, d: number, h: number, min: number, tz: string): Date {
  const guess = Date.UTC(y, m - 1, d, h, min);
  const p = parts(new Date(guess), tz);
  const offset = Date.UTC(p.y, p.m - 1, p.d, p.h, p.min, p.s) - guess;
  return new Date(guess - offset);
}

export function wallClock(instant: Date, tz: string) {
  return parts(instant, tz);
}

export function dayOf(y: number, m: number, d: number): Day {
  return DAYS[(new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7];
}

const pad = (n: number) => String(n).padStart(2, '0');
export const hhmm = (h: number, m: number) => `${pad(h)}:${pad(m)}`;

/** Monday (y, m, d) of the current week shifted by `weekOffset`, in `tz`. */
export function mondayOf(tz: string, weekOffset = 0): { y: number; m: number; d: number } {
  const now = wallClock(new Date(), tz);
  const base = new Date(Date.UTC(now.y, now.m - 1, now.d));
  const back = (base.getUTCDay() + 6) % 7;
  base.setUTCDate(base.getUTCDate() - back + weekOffset * 7);
  return { y: base.getUTCFullYear(), m: base.getUTCMonth() + 1, d: base.getUTCDate() };
}

export function addDays(date: { y: number; m: number; d: number }, n: number) {
  const t = new Date(Date.UTC(date.y, date.m - 1, date.d + n));
  return { y: t.getUTCFullYear(), m: t.getUTCMonth() + 1, d: t.getUTCDate() };
}

export const isoDate = (x: { y: number; m: number; d: number }) => `${x.y}-${pad(x.m)}-${pad(x.d)}`;
export const dmy = (x: { y: number; m: number; d: number }) => `${pad(x.d)}.${pad(x.m)}.${x.y}`;

/** Weekly slot (day + time in `fromTz`) as seen in `toTz` this week. */
export function convertWeekly(day: string, time: string, fromTz: string, toTz: string): { day: Day; time: string } {
  const idx = Math.max(0, DAYS.indexOf(day as Day));
  const date = addDays(mondayOf(fromTz), idx);
  const [h, m] = time.split(':').map(Number);
  const w = wallClock(zonedToInstant(date.y, date.m, date.d, h, m, fromTz), toTz);
  return { day: dayOf(w.y, w.m, w.d), time: hhmm(w.h, w.min) };
}
