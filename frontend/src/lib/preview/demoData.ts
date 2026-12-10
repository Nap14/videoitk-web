/** Made-up data for the demo: new random course names on every visit. Nothing here is real. */
import type {
  CourseAliasItem,
  LmsCourseOption,
  LmsHealth,
  ThumbnailItem,
  UploadRecordItem,
} from '../types';
import { addDays, dmy, mondayOf, type Day } from './tz';

export const SCHOOL_TZ = 'Europe/Kyiv';

export type TokenState = 'active' | 'expiring' | 'expired' | 'missing' | 'invalid';

export const TOKEN_STATES: { value: TokenState; label: string }[] = [
  { value: 'active', label: 'Дійсний' },
  { value: 'expiring', label: 'Скоро спливе' },
  { value: 'expired', label: 'Прострочений' },
  { value: 'invalid', label: 'Відхилений SendPulse' },
  { value: 'missing', label: 'Не додано' },
];

export interface DemoSlot {
  id: number;
  day: Day; // school time
  time: string; // HH:MM, school time
  duration: number;
  course_name: string;
  lms_course_id: string;
  thumbnail_id: number | null;
  color: string;
}

export interface DemoState {
  name: string;
  timezone: string;
  schoolId: string;
  tokenState: TokenState;
  courses: LmsCourseOption[];
  slots: DemoSlot[];
  thumbnails: ThumbnailItem[];
  records: UploadRecordItem[];
  aliases: CourseAliasItem[];
  calendar: { connected: boolean; sync_enabled: boolean; calendar_id: string; calendar_name: string | null; applied: boolean };
  nextId: number;
}

const SUBJECTS = ['Python', 'Scratch', 'Roblox Studio', 'Unity', 'Blender', 'Minecraft', 'JavaScript', 'Figma', 'Web-дизайн', 'Kodu', 'Arduino', 'Godot'];
const LEVELS = ['Start', 'Junior', 'Pro', 'Advanced', 'Kids', 'Teens', 'Basic'];
export const COLORS = ['#3b82f6', '#22c55e', '#f59e0b', '#ec4899', '#8b5cf6', '#14b8a6', '#ef4444'];

const pick = <T,>(arr: readonly T[]) => arr[Math.floor(Math.random() * arr.length)];
const shuffle = <T,>(arr: readonly T[]) => [...arr].sort(() => Math.random() - 0.5);

function randomCourses(n: number): LmsCourseOption[] {
  const names = new Set<string>();
  for (const subject of shuffle(SUBJECTS)) {
    if (names.size >= n) break;
    names.add(`${subject} ${pick(LEVELS)} ${Math.floor(Math.random() * 9) + 1}`);
  }
  return [...names].map((name) => ({ id: String(100000 + Math.floor(Math.random() * 900000)), name, status: 'published' }));
}

/** 1280×720 cover as an SVG data URL (no network, no storage). */
export function coverImage(title: string, color: string): string {
  const esc = title.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c] as string);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${color}"/><stop offset="1" stop-color="#0f172a"/></linearGradient></defs>
<rect width="1280" height="720" fill="url(#g)"/>
<text x="80" y="380" font-family="system-ui,sans-serif" font-size="88" font-weight="700" fill="#fff">${esc}</text>
<text x="80" y="460" font-family="system-ui,sans-serif" font-size="40" fill="#e2e8f0">VideoITK · демо</text></svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

export function demoThumbnail(id: number, name: string, color: string, isShared = false): ThumbnailItem {
  return {
    id,
    image_url: coverImage(name, color),
    name: `${name}.png`,
    mime_type: 'image/png',
    size_bytes: 180_000 + Math.floor(Math.random() * 90_000),
    width: 1280,
    height: 720,
    was_compressed: false,
    is_shared: isShared,
    is_owner: true,
    owner_name: 'Ви (демо)',
    created_at: new Date().toISOString(),
  };
}

const TIMES = ['10:00', '12:00', '15:00', '16:30', '18:00', '19:30'];
const DAYS_FOR_LESSONS: Day[] = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

export function createDemoState(): DemoState {
  const courses = randomCourses(7);
  let nextId = 1;
  const thumbnails: ThumbnailItem[] = [];
  const slots: DemoSlot[] = [];
  const usedTimes = new Set<string>();

  // 5 courses in the weekly schedule (each with a cover), 2 more only in the LMS
  courses.slice(0, 5).forEach((c, i) => {
    const color = COLORS[i % COLORS.length];
    const thumb = demoThumbnail(nextId++, c.name, color);
    thumbnails.push(thumb);
    const lessons = i < 2 ? 2 : 1;
    for (let k = 0; k < lessons; k++) {
      let day: Day, time: string;
      do {
        day = pick(DAYS_FOR_LESSONS);
        time = pick(TIMES);
      } while (usedTimes.has(`${day} ${time}`));
      usedTimes.add(`${day} ${time}`);
      slots.push({ id: nextId++, day, time, duration: 90, course_name: c.name, lms_course_id: c.id, thumbnail_id: thumb.id, color });
    }
  });

  // History: last week's lessons, already on YouTube; one still waiting for the LMS
  const lastMonday = mondayOf(SCHOOL_TZ, -1);
  const records: UploadRecordItem[] = slots.slice(0, 4).map((s, i) => {
    const date = addDays(lastMonday, ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'].indexOf(s.day));
    const [h, m] = s.time.split(':');
    const stamp = `${date.y}-${String(date.m).padStart(2, '0')}-${String(date.d).padStart(2, '0')} ${h}.${m}.00`;
    const pending = i === 3;
    return {
      id: nextId++,
      folder_name: `${stamp} Zoom Meeting`,
      recording_dt_iso: `${stamp.slice(0, 10)}T${s.time}:00+02:00`,
      lesson_date_str: `${dmy(date)} ${s.time}`,
      timezone_used: SCHOOL_TZ,
      course_name: s.course_name,
      part_suffix: '',
      lms_course_id: s.lms_course_id,
      thumbnail_id: s.thumbnail_id,
      youtube_video_id: null,
      youtube_url: null,
      youtube_status: 'uploaded',
      youtube_details: 'Демо-запис: відео насправді не завантажувалось',
      lms_lesson_name: pending ? null : `Урок ${dmy(date)}`,
      lms_status: pending ? 'pending' : 'synced',
      lms_details: pending ? 'Чекає на дійсний токен SendPulse' : 'Додано в LMS (демо)',
      created_at: new Date(Date.now() - (7 - i) * 86_400_000).toISOString(),
    };
  });

  return {
    name: 'Гість (перегляд)',
    timezone: SCHOOL_TZ,
    schoolId: '10001',
    tokenState: 'active',
    courses,
    slots,
    thumbnails,
    records,
    aliases: [],
    calendar: { connected: true, sync_enabled: true, calendar_id: 'demo-school', calendar_name: 'Розклад школи (демо)', applied: false },
    nextId,
  };
}

export function lmsHealth(state: DemoState): LmsHealth {
  const base = { school_id: state.schoolId, has_token: true };
  const at = (ms: number) => new Date(Date.now() + ms).toISOString();
  switch (state.tokenState) {
    case 'active':
      return { ...base, color: 'green', status: 'active', label: 'LMS: активний (5 дн.)', message: 'Токен живий, дійсний ще 5 дн. (демо)', expires_at: at(5 * 86_400_000), seconds_remaining: 5 * 86_400 };
    case 'expiring':
      return { ...base, color: 'yellow', status: 'expiring_soon', label: 'LMS: ще 3 год', message: 'Токен скоро закінчиться (залишилось 3 год). Рекомендуємо оновити перед заливкою.', expires_at: at(3 * 3_600_000), seconds_remaining: 3 * 3600 };
    case 'expired':
      return { ...base, color: 'red', status: 'expired', label: 'LMS: токен стух', message: 'Термін дії токена SendPulse закінчився. Натисніть, щоб замінити його.', expires_at: at(-3_600_000), seconds_remaining: 0 };
    case 'invalid':
      return { ...base, color: 'red', status: 'invalid', label: 'LMS: помилка доступу', message: 'SendPulse відхилив токен (401/403). Натисніть, щоб оновити.', expires_at: at(86_400_000), seconds_remaining: 86_400 };
    case 'missing':
      return { ...base, has_token: false, color: 'red', status: 'missing', label: 'LMS: немає токена', message: 'Токен SendPulse ще не додано. Натисніть індикатор, щоб вставити токен.', expires_at: null, seconds_remaining: null };
  }
}

export const lmsWorks = (state: DemoState) => state.tokenState === 'active' || state.tokenState === 'expiring';
