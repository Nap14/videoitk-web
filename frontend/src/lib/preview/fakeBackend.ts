/**
 * In-browser stand-in for the VideoITK API in preview mode. Replaces window.fetch:
 *   /api/...           → answered here from memory (a reload starts over)
 *   any other origin   → refused (no Google, YouTube or SendPulse requests)
 *   own static files   → passed through
 * Shapes follow the real API (backend/app/api/*); anything not imitated answers 403 with a clear message.
 */
import type {
  CalendarStatus,
  CalendarSyncPreviewItem,
  GradebookStatus,
  UploadRecordItem,
  UserProfile,
  YoutubeStatus,
} from '../types';
import { COLORS, createDemoState, demoThumbnail, lmsHealth, lmsWorks, SCHOOL_TZ, type DemoState, type TokenState } from './demoData';
import { matchFolders, type ScannedFolder } from './matcher';
import { PREVIEW_CHANGED_EVENT } from './mode';
import { addDays, convertWeekly, DAYS, isoDate, mondayOf, type Day } from './tz';

export const PREVIEW_BLOCKED = 'У режимі перегляду ця дія недоступна: нічого не зберігається і нікуди не надсилається.';

let state: DemoState = createDemoState();

class HttpError extends Error {
  constructor(readonly status: number, readonly detail: unknown) {
    super(typeof detail === 'string' ? detail : 'error');
  }
}
const blocked = (msg = PREVIEW_BLOCKED) => new HttpError(403, msg);

/* ---------- token state switcher (banner) ---------- */

export function getTokenState(): TokenState {
  return state.tokenState;
}

export function setTokenState(t: TokenState): void {
  state.tokenState = t;
  window.dispatchEvent(new CustomEvent(PREVIEW_CHANGED_EVENT));
}

/* ---------- serializers ---------- */

function youtubeStatus(): YoutubeStatus {
  return { connected: true, source: 'shared', has_client_secret: true, channel_title: 'Канал школи (демо)' };
}

function calendarStatus(): CalendarStatus {
  return {
    feature_enabled: true,
    connected: state.calendar.connected,
    has_client_secret: true,
    has_gemini_key: false,
    school_admin_email: 'school-admin@example.com',
    sync_enabled: state.calendar.sync_enabled,
    calendar_id: state.calendar.connected ? state.calendar.calendar_id : '',
    calendar_name: state.calendar.connected ? state.calendar.calendar_name : null,
    account_email: state.calendar.connected ? 'teacher@example.com' : null,
  };
}

// The demo teacher is not a superadmin: the gradebook is off, as for a real teacher
const GRADEBOOK_OFF: GradebookStatus = { feature_enabled: false, autofill_enabled: false, connected: false };

function user(): UserProfile {
  return {
    id: 0,
    email: 'guest@example.com',
    name: state.name,
    role: 'teacher',
    is_admin: false,
    is_superadmin: false,
    timezone: state.timezone,
    lms_school_id: state.schoolId,
    lms_health: lmsHealth(state),
    youtube: youtubeStatus(),
    calendar: calendarStatus(),
    gradebook: GRADEBOOK_OFF,
    created_at: new Date().toISOString(),
  };
}

function thumbName(id: number | null): string | null {
  return state.thumbnails.find((t) => t.id === id)?.name ?? null;
}

function serializeSlot(s: DemoState['slots'][number], tz: string) {
  const local = convertWeekly(s.day, s.time, SCHOOL_TZ, tz);
  return {
    id: s.id,
    day_of_week: local.day,
    start_time: local.time,
    source_day_of_week: s.day,
    source_start_time: s.time,
    source_timezone: SCHOOL_TZ,
    duration_minutes: s.duration,
    course_name: s.course_name,
    lms_course_id: s.lms_course_id,
    thumbnail_id: s.thumbnail_id,
    thumbnail_name: thumbName(s.thumbnail_id),
    color: s.color,
  };
}

function courseOptions() {
  const seen = new Map<string, { course_name: string; lms_course_id: string; thumbnail_id: number | null; color: string }>();
  for (const s of state.slots) {
    if (!seen.has(s.course_name)) seen.set(s.course_name, { course_name: s.course_name, lms_course_id: s.lms_course_id, thumbnail_id: s.thumbnail_id, color: s.color });
  }
  for (const a of state.aliases) {
    if (!a.is_ignored && a.course_name && !seen.has(a.course_name)) {
      seen.set(a.course_name, { course_name: a.course_name, lms_course_id: a.lms_course_id, thumbnail_id: a.thumbnail_id, color: a.color });
    }
  }
  return [...seen.values()];
}

/* ---------- schedule ---------- */

interface SlotBody {
  day_of_week: string;
  start_time: string;
  input_timezone?: string | null;
  duration_minutes?: number;
  course_name: string;
  lms_course_id?: string;
  thumbnail_id?: number | null;
  color?: string;
  overwrite?: boolean;
}

function saveSlot(body: SlotBody, id: number | null) {
  if (!body.course_name?.trim()) throw new HttpError(422, 'Вкажіть назву курсу');
  if (!/^\d{1,2}:\d{2}$/.test(body.start_time || '')) throw new HttpError(400, 'Час має бути у форматі ГГ:ХХ');
  const [h, m] = body.start_time.split(':').map(Number);
  const typed = `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
  const school = convertWeekly(body.day_of_week, typed, body.input_timezone || state.timezone, SCHOOL_TZ);
  const clash = state.slots.find((s) => s.id !== id && s.day === school.day && s.time === school.time);
  if (clash && !body.overwrite) {
    throw new HttpError(409, { code: 'slot_conflict', message: `У цей час уже стоїть урок «${clash.course_name}».` });
  }
  if (clash) state.slots = state.slots.filter((s) => s.id !== clash.id);
  const fields = {
    day: school.day,
    time: school.time,
    duration: body.duration_minutes || 50,
    course_name: body.course_name.trim(),
    lms_course_id: body.lms_course_id || '',
    thumbnail_id: body.thumbnail_id ?? null,
    color: body.color || '#3b82f6',
  };
  let slot = id ? state.slots.find((s) => s.id === id) : undefined;
  if (id && !slot) throw new HttpError(404, 'Урок не знайдено');
  if (slot) Object.assign(slot, fields);
  else {
    slot = { id: state.nextId++, ...fields };
    state.slots.push(slot);
  }
  return { slot: serializeSlot(slot, body.input_timezone || state.timezone) };
}

/* ---------- Google Calendar (imitated) ---------- */

interface CalEvent {
  title: string;
  course: string;
  lmsId: string;
  day: Day;
  time: string;
  duration: number;
  movedFrom?: { day: Day; time: string };
}
let calEvents: CalEvent[] | null = null;

function calendarEvents(): CalEvent[] {
  if (calEvents) return calEvents;
  const taken = new Set(state.slots.map((s) => `${s.day} ${s.time}`));
  const free = (): { day: Day; time: string } => {
    for (const day of ['Wednesday', 'Thursday', 'Friday', 'Saturday', 'Tuesday', 'Monday'] as Day[]) {
      for (const time of ['11:00', '14:00', '17:00', '20:00']) {
        if (!taken.has(`${day} ${time}`)) {
          taken.add(`${day} ${time}`);
          return { day, time };
        }
      }
    }
    return { day: 'Sunday', time: '12:00' };
  };
  const existing = state.slots.slice(0, 4).map((s) => ({ title: `${s.course_name} | ITK`, course: s.course_name, lmsId: s.lms_course_id, day: s.day, time: s.time, duration: s.duration }));
  const fresh = state.courses.slice(5, 7).map((c) => ({ title: `${c.name} | ITK`, course: c.name, lmsId: c.id, ...free(), duration: 90 }));
  const movedBase = state.slots[1];
  const moved = movedBase
    ? [{ title: `${movedBase.course_name} | ITK`, course: movedBase.course_name, lmsId: movedBase.lms_course_id, ...free(), duration: movedBase.duration, movedFrom: { day: movedBase.day, time: movedBase.time } }]
    : [];
  calEvents = [...existing, ...fresh, ...moved];
  return calEvents;
}

function syncItems(weekOffset: number): CalendarSyncPreviewItem[] {
  const monday = mondayOf(SCHOOL_TZ, weekOffset);
  return calendarEvents().map((e, i) => {
    const date = addDays(monday, DAYS.indexOf(e.day));
    const same = state.slots.find((s) => s.day === e.day && s.time === e.time);
    const alias = state.aliases.find((a) => a.raw_title === e.title);
    const thumb = state.slots.find((s) => s.course_name === e.course)?.thumbnail_id ?? null;
    const unchanged = !e.movedFrom && Boolean(same && same.course_name === e.course);
    const action: CalendarSyncPreviewItem['action'] = e.movedFrom
      ? 'moved_once'
      : unchanged
        ? 'skip'
        : same
          ? 'replace'
          : 'create';
    return {
      event_id: `demo-event-${i}-${isoDate(date)}`,
      series_id: `demo-series-${i}`,
      is_recurring: !e.movedFrom,
      raw_title: e.title,
      alias_key: e.title.toLowerCase(),
      creator_email: 'school-admin@example.com',
      event_date: isoDate(date),
      day_of_week: e.day,
      start_time: e.time,
      school_day_of_week: e.day,
      school_start_time: e.time,
      duration_minutes: e.duration,
      is_ignored: alias?.is_ignored ?? false,
      course_name: alias?.course_name || e.course,
      lms_course_id: alias?.lms_course_id || e.lmsId,
      lms_course_name: e.course,
      thumbnail_id: alias?.thumbnail_id ?? thumb,
      color: alias?.color || COLORS[i % COLORS.length],
      match_method: alias ? 'alias' : same ? 'existing_slot' : 'heuristic',
      action,
      existing_slot_id: same?.id ?? null,
      conflict_course_name: same && same.course_name !== e.course ? same.course_name : null,
      unchanged,
      is_moved_once: Boolean(e.movedFrom),
      original_school_day_of_week: e.movedFrom?.day ?? '',
      original_school_start_time: e.movedFrom?.time ?? '',
    };
  });
}

interface ApplyItem {
  raw_title: string;
  school_day_of_week: string;
  school_start_time: string;
  duration_minutes: number;
  is_ignored: boolean;
  include_in_schedule?: boolean;
  is_moved_once: boolean;
  course_name: string;
  lms_course_id: string;
  thumbnail_id: number | null;
  color: string;
}

function applySync(body: { delete_slot_ids?: number[]; items?: ApplyItem[] }) {
  let created = 0, updated = 0, deleted = 0, ignored = 0, aliasesSaved = 0;
  for (const id of body.delete_slot_ids ?? []) {
    const before = state.slots.length;
    state.slots = state.slots.filter((s) => s.id !== id);
    deleted += before - state.slots.length;
  }
  for (const it of body.items ?? []) {
    const existingAlias = state.aliases.find((a) => a.raw_title === it.raw_title);
    const aliasFields = {
      is_ignored: it.is_ignored,
      course_name: it.course_name,
      lms_course_id: it.lms_course_id,
      thumbnail_id: it.thumbnail_id,
      thumbnail_name: thumbName(it.thumbnail_id),
      color: it.color,
      updated_at: new Date().toISOString(),
    };
    if (existingAlias) Object.assign(existingAlias, aliasFields);
    else state.aliases.push({ id: state.nextId++, alias_key: it.raw_title.toLowerCase(), raw_title: it.raw_title, external_series_id: null, ...aliasFields });
    aliasesSaved++;
    if (it.is_ignored) { ignored++; continue; }
    if (it.is_moved_once || it.include_in_schedule === false || !it.course_name) continue;
    const day = it.school_day_of_week as Day;
    const slot = state.slots.find((s) => s.day === day && s.time === it.school_start_time);
    const fields = { course_name: it.course_name, lms_course_id: it.lms_course_id, thumbnail_id: it.thumbnail_id, color: it.color, duration: it.duration_minutes };
    if (slot) {
      const changed = slot.course_name !== it.course_name || slot.duration !== it.duration_minutes || slot.lms_course_id !== it.lms_course_id;
      Object.assign(slot, fields);
      if (changed) updated++;
    } else {
      state.slots.push({ id: state.nextId++, day, time: it.school_start_time, ...fields });
      created++;
    }
  }
  return { aliases_saved: aliasesSaved, slots_created: created, slots_updated: updated, slots_deleted: deleted, ignored };
}

/* ---------- LMS ---------- */

function syncRecord(r: UploadRecordItem) {
  if (lmsWorks(state)) {
    r.lms_status = 'synced';
    r.lms_lesson_name = `Урок ${r.lesson_date_str.slice(0, 10)}`;
    r.lms_details = 'Додано в LMS (демо, насправді нічого не надіслано)';
  } else {
    r.lms_status = 'failed';
    r.lms_details = 'Токен SendPulse недійсний: оновіть його (у перегляді — перемикачем угорі)';
  }
}

/* ---------- router ---------- */

type Body = unknown;
type Handler = (m: RegExpMatchArray, body: Body, url: URL) => unknown | Promise<unknown>;
const routes: [string, RegExp, Handler][] = [];
const on = (method: string, path: RegExp, h: Handler) => routes.push([method, path, h]);

on('GET', /^\/api\/auth\/me$/, () => ({ user: user() }));
on('PATCH', /^\/api\/auth\/profile$/, (_m, b) => {
  const body = b as { name?: string; timezone?: string; lms_school_id?: string };
  if (body.name?.trim()) state.name = body.name.trim();
  if (body.timezone) state.timezone = body.timezone;
  if (body.lms_school_id !== undefined) state.schoolId = body.lms_school_id.trim();
  return { user: user() };
});

on('GET', /^\/api\/lms\/status$/, () => lmsHealth(state));
on('PUT', /^\/api\/lms\/token$/, (_m, b) => {
  const body = b as { lms_token?: string; lms_school_id?: string };
  if (body.lms_school_id !== undefined) state.schoolId = body.lms_school_id.trim();
  state.tokenState = body.lms_token?.trim() ? 'active' : 'missing';
  return lmsHealth(state);
});
on('GET', /^\/api\/lms\/courses$/, () => ({ courses: lmsWorks(state) ? state.courses : [], lms_health: lmsHealth(state) }));
on('POST', /^\/api\/lms\/sync-record\/(\d+)$/, (m) => {
  const r = state.records.find((x) => x.id === Number(m[1]));
  if (!r) throw new HttpError(404, 'Запис не знайдено');
  syncRecord(r);
  return { record_id: r.id, lms_status: r.lms_status, lms_lesson_name: r.lms_lesson_name, lms_details: r.lms_details, lms_health: lmsHealth(state) };
});
on('GET', /^\/api\/lms\/sync-record\/(\d+)\/lessons$/, (m) => {
  const r = state.records.find((x) => x.id === Number(m[1]));
  if (!r) throw new HttpError(404, 'Запис не знайдено');
  return {
    course_id: r.lms_course_id,
    lessons: [1, 2, 3].map((n) => ({ id: n, name: `Заняття ${n} (демо)`, section: 'Модуль 1' })),
  };
});
on('POST', /^\/api\/lms\/retry-pending$/, () => {
  const pending = state.records.filter((r) => r.lms_status !== 'synced');
  pending.forEach(syncRecord);
  const synced = pending.filter((r) => r.lms_status === 'synced').length;
  return { processed: pending.length, synced, failed: pending.length - synced, lms_health: lmsHealth(state) };
});

on('GET', /^\/api\/schedule$/, (_m, _b, url) => {
  const tz = url.searchParams.get('tz') || state.timezone;
  return { timezone: tz, school_timezone: SCHOOL_TZ, slots: state.slots.map((s) => serializeSlot(s, tz)), courses: courseOptions() };
});
on('POST', /^\/api\/schedule$/, (_m, b) => saveSlot(b as SlotBody, null));
on('PUT', /^\/api\/schedule\/(\d+)$/, (m, b) => saveSlot(b as SlotBody, Number(m[1])));
on('DELETE', /^\/api\/schedule\/(\d+)$/, (m) => {
  state.slots = state.slots.filter((s) => s.id !== Number(m[1]));
  return { deleted: true };
});
on('GET', /^\/api\/schedule\/export$/, () => ({
  timezone: SCHOOL_TZ,
  note: 'Демо-розклад з режиму перегляду',
  slots: state.slots.map((s) => ({ day_of_week: s.day, start_time: s.time, duration_minutes: s.duration, course_name: s.course_name, lms_course_id: s.lms_course_id })),
}));

on('GET', /^\/api\/thumbnails$/, () => ({ thumbnails: state.thumbnails }));
on('POST', /^\/api\/thumbnails$/, async (_m, b, url) => {
  const files = b instanceof FormData ? (b.getAll('files').filter((f) => f instanceof File) as File[]) : [];
  const uploaded = [];
  for (const f of files) {
    if (!f.type.startsWith('image/')) continue;
    let width = 0, height = 0;
    try {
      const bmp = await createImageBitmap(f);
      width = bmp.width; height = bmp.height;
      bmp.close();
    } catch { /* not a decodable image */ }
    const t = {
      ...demoThumbnail(state.nextId++, f.name, '#334155', url.searchParams.get('is_shared') === 'true'),
      image_url: URL.createObjectURL(f), // stays in this tab only
      name: f.name,
      mime_type: f.type,
      size_bytes: f.size,
      width,
      height,
    };
    state.thumbnails.unshift(t);
    uploaded.push(t);
  }
  if (!uploaded.length) throw new HttpError(400, 'Оберіть файли зображень (PNG, JPG, WebP)');
  return { uploaded };
});
on('PATCH', /^\/api\/thumbnails\/(\d+)\/share$/, (m, b) => {
  const t = state.thumbnails.find((x) => x.id === Number(m[1]));
  if (!t) throw new HttpError(404, 'Обкладинку не знайдено');
  t.is_shared = Boolean((b as { is_shared?: boolean }).is_shared);
  return { thumbnail: t };
});
on('DELETE', /^\/api\/thumbnails\/(\d+)$/, (m) => {
  const id = Number(m[1]);
  state.thumbnails = state.thumbnails.filter((t) => t.id !== id);
  state.slots.forEach((s) => { if (s.thumbnail_id === id) s.thumbnail_id = null; });
  return { deleted: true };
});

on('POST', /^\/api\/uploads\/preview$/, (_m, b) => {
  const body = b as { recording_timezone?: string; folders?: ScannedFolder[] };
  return { items: matchFolders(state, body.folders ?? [], body.recording_timezone || state.timezone) };
});
on('POST', /^\/api\/uploads\/init$/, () => { throw blocked('У режимі перегляду відео не завантажуються на YouTube: ви бачите лише, як застосунок знаходить і підписує записи.'); });
on('GET', /^\/api\/uploads\/history$/, () => ({ records: state.records }));
on('GET', /^\/api\/uploads\/export-csv$/, () => new Response(
  ['date,course,status', ...state.records.map((r) => `${r.lesson_date_str},"${r.course_name}",${r.youtube_status}`)].join('\n'),
  { headers: { 'Content-Type': 'text/csv; charset=utf-8', 'Content-Disposition': 'attachment; filename="videoitk-demo.csv"' } },
));
on('DELETE', /^\/api\/uploads\/(\d+)$/, (m) => {
  state.records = state.records.filter((r) => r.id !== Number(m[1]));
  return { deleted: true };
});
on('DELETE', /^\/api\/uploads$/, () => {
  const n = state.records.length;
  state.records = [];
  return { deleted: n };
});
on('POST', /^\/api\/uploads\/(\d+)\/fail$/, () => ({ ok: true }));

on('POST', /^\/api\/error-guides\/find$/, () => ({
  guide: { id: 0, title: 'Приклад інструкції (демо)', phrases: [], steps: ['Тут будуть кроки, які допоможуть виправити помилку.'] },
  contact: null,
}));

on('GET', /^\/api\/calendar\/status$/, () => calendarStatus());
on('GET', /^\/api\/gradebook\/status$/, () => GRADEBOOK_OFF);
on('GET', /^\/api\/gradebook\/reminders$/, () => ({ total_debts: 0, by_course: {}, items: [] }));
on('GET', /^\/api\/calendar\/calendars$/, () => ({
  calendars: state.calendar.connected
    ? [
        { id: 'demo-school', summary: 'Розклад школи (демо)', primary: false, recommended: true, background_color: '#4f46e5', access_role: 'reader' },
        { id: 'demo-personal', summary: 'Особистий календар', primary: true, recommended: false, background_color: '#16a34a', access_role: 'owner' },
        { id: 'demo-holidays', summary: 'Свята в Україні', primary: false, recommended: false, background_color: '#f59e0b', access_role: 'reader' },
      ]
    : [],
}));
on('PATCH', /^\/api\/calendar\/settings$/, (_m, b) => {
  const body = b as { calendar_id?: string; sync_enabled?: boolean };
  const names: Record<string, string> = { 'demo-school': 'Розклад школи (демо)', 'demo-personal': 'Особистий календар', 'demo-holidays': 'Свята в Україні' };
  if (body.calendar_id !== undefined) {
    state.calendar.calendar_id = body.calendar_id;
    state.calendar.calendar_name = names[body.calendar_id] ?? body.calendar_id;
  }
  if (body.sync_enabled !== undefined) state.calendar.sync_enabled = body.sync_enabled;
  return calendarStatus();
});
on('DELETE', /^\/api\/calendar\/disconnect$/, () => {
  state.calendar.connected = false;
  return calendarStatus();
});
on('GET', /^\/api\/calendar\/oauth\/start$/, () => {
  // no Google sign-in in the demo: "connect" right away; the page reloads its status on return
  state.calendar.connected = true;
  return { auth_url: '#', redirect_uri: '' };
});
on('POST', /^\/api\/calendar\/sync-preview$/, (_m, b) => {
  if (!state.calendar.connected) throw new HttpError(400, 'Спершу підключіть Google Calendar');
  const offset = Number((b as { week_offset?: number }).week_offset) || 0;
  const monday = mondayOf(SCHOOL_TZ, offset);
  return {
    calendar_id: state.calendar.calendar_id,
    calendar_name: state.calendar.calendar_name ?? '',
    week_start: isoDate(monday),
    week_end: isoDate(addDays(monday, 6)),
    timezone: state.timezone,
    school_timezone: SCHOOL_TZ,
    ai_available: false,
    ai_used: false,
    lms_courses: lmsWorks(state) ? state.courses : [],
    lms_warning: lmsWorks(state) ? null : 'Токен SendPulse недійсний: курси LMS не підтягнулися',
    items: syncItems(offset),
    removed_slots: [],
  };
});
on('GET', /^\/api\/calendar\/pending$/, () => ({
  pending: state.calendar.connected ? syncItems(0).filter((i) => !i.unchanged && !i.is_moved_once && !i.is_ignored).length : 0,
}));
on('POST', /^\/api\/calendar\/sync-apply$/, (_m, b) => applySync(b as { delete_slot_ids?: number[]; items?: ApplyItem[] }));
on('GET', /^\/api\/calendar\/aliases$/, () => ({ aliases: state.aliases }));
on('POST', /^\/api\/calendar\/aliases$/, (_m, b) => {
  const body = b as Partial<ApplyItem> & { raw_title: string };
  const fields = {
    is_ignored: Boolean(body.is_ignored),
    course_name: body.course_name || '',
    lms_course_id: body.lms_course_id || '',
    thumbnail_id: body.thumbnail_id ?? null,
    thumbnail_name: thumbName(body.thumbnail_id ?? null),
    color: body.color || '#3b82f6',
    updated_at: new Date().toISOString(),
  };
  const found = state.aliases.find((a) => a.raw_title === body.raw_title);
  if (found) Object.assign(found, fields);
  else state.aliases.push({ id: state.nextId++, alias_key: body.raw_title.toLowerCase(), raw_title: body.raw_title, external_series_id: null, ...fields });
  return { aliases: state.aliases };
});
on('DELETE', /^\/api\/calendar\/aliases\/(\d+)$/, (m) => {
  state.aliases = state.aliases.filter((a) => a.id !== Number(m[1]));
  return { deleted: true };
});

on('DELETE', /^\/api\/youtube\/disconnect$/, () => youtubeStatus());

/* ---------- fetch replacement ---------- */

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } });
}

function parseBody(body: BodyInit | null | undefined): Body {
  if (typeof body === 'string') {
    try { return JSON.parse(body); } catch { return body; }
  }
  return body ?? {};
}

async function handle(method: string, url: URL, body: Body): Promise<Response> {
  await new Promise((r) => setTimeout(r, 120)); // feels like a network round trip
  for (const [m, re, h] of routes) {
    if (m !== method) continue;
    const match = url.pathname.match(re);
    if (!match) continue;
    try {
      const out = await h(match, body, url);
      return out instanceof Response ? out : json(out);
    } catch (e) {
      if (e instanceof HttpError) return json({ detail: e.detail }, e.status);
      return json({ detail: 'Помилка в режимі перегляду' }, 500);
    }
  }
  return json({ detail: PREVIEW_BLOCKED }, 403);
}

export function installFakeBackend(): void {
  state = createDemoState();
  calEvents = null;
  const realFetch = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const url = new URL(raw, window.location.href);
    const method = (init?.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
    if (url.origin === window.location.origin && url.pathname.startsWith('/api/')) {
      return handle(method, url, parseBody(init?.body));
    }
    if (url.origin !== window.location.origin) {
      throw new TypeError(PREVIEW_BLOCKED);
    }
    return realFetch(input, init);
  };
}
