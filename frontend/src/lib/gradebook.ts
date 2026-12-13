import { apiFetch } from './api';
import type { GradebookReminderSummary } from './types';

export const SCHOOL_TZ = 'Europe/Kyiv';
const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

/** Today as YYYY-MM-DD in a timezone. */
export function todayIn(tz: string = SCHOOL_TZ): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit' }).format(
    new Date()
  );
}

/** The latest date (today included) that falls on `dayName` ("Monday"...), in school time. */
export function lastDateForWeekday(dayName: string, tz: string = SCHOOL_TZ): string {
  const today = todayIn(tz);
  const target = WEEKDAYS.indexOf(dayName);
  const d = new Date(`${today}T12:00:00Z`);
  if (target < 0) return today;
  const back = (d.getUTCDay() - target + 7) % 7;
  d.setUTCDate(d.getUTCDate() - back);
  return d.toISOString().slice(0, 10);
}

export const EMPTY_REMINDERS: GradebookReminderSummary = { total_debts: 0, by_course: {}, items: [] };

export async function fetchGradebookReminders(refresh = false): Promise<GradebookReminderSummary> {
  try {
    return await apiFetch<GradebookReminderSummary>(`/api/gradebook/reminders${refresh ? '?refresh=true' : ''}`);
  } catch (e) {
    // Not EMPTY_REMINDERS: that would read as "everything is filled in"
    return { ...EMPTY_REMINDERS, error: e instanceof Error ? e.message : 'Не вдалося перевірити журнал' };
  }
}

export function formatIsoDate(iso: string | null | undefined): string {
  if (!iso) return '';
  const [y, m, d] = iso.split('-');
  return `${d}.${m}.${y}`;
}
