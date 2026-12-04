export const POPULAR_TIMEZONES = [
  { id: 'Europe/Kyiv', label: 'Київ (Україна)' },
  { id: 'Europe/Warsaw', label: 'Варшава / Берлін / Прага (CET)' },
  { id: 'Europe/London', label: 'Лондон / Лісабон (WET)' },
  { id: 'Europe/Bucharest', label: 'Бухарест / Вільнюс / Рига (EET)' },
  { id: 'Europe/Istanbul', label: 'Стамбул (UTC+3)' },
  { id: 'Asia/Tbilisi', label: 'Тбілісі / Єреван / Баку (UTC+4)' },
  { id: 'America/New_York', label: 'Нью-Йорк / Торонто (EST)' },
  { id: 'America/Chicago', label: 'Чикаго (CST)' },
  { id: 'America/Los_Angeles', label: 'Лос-Анджелес / Ванкувер (PST)' },
];

export function detectBrowserTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Europe/Kyiv';
  } catch {
    return 'Europe/Kyiv';
  }
}

export function getAllSupportedTimezones(): string[] {
  try {
    const fn = (Intl as unknown as { supportedValuesOf?: (key: string) => string[] }).supportedValuesOf;
    if (typeof fn === 'function') {
      return fn('timeZone');
    }
  } catch {
    // ignore
  }
  return POPULAR_TIMEZONES.map((t) => t.id);
}

export function formatLiveClock(date: Date, timeZone: string): {
  dateStr: string;
  timeStr: string;
  offsetStr: string;
} {
  try {
    const dateStr = new Intl.DateTimeFormat('uk-UA', {
      timeZone,
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
    }).format(date);

    const timeStr = new Intl.DateTimeFormat('uk-UA', {
      timeZone,
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    }).format(date);

    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone,
      timeZoneName: 'shortOffset',
    }).formatToParts(date);
    const tzPart = parts.find((p) => p.type === 'timeZoneName')?.value || '';
    const offsetStr = tzPart.replace('GMT', 'UTC') || 'UTC';

    return { dateStr, timeStr, offsetStr };
  } catch {
    return {
      dateStr: date.toLocaleDateString('uk-UA'),
      timeStr: date.toLocaleTimeString('uk-UA'),
      offsetStr: '',
    };
  }
}

export function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 Б';
  const units = ['Б', 'КБ', 'МБ', 'ГБ'];
  let idx = 0;
  let val = bytes;
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx++;
  }
  return `${val.toFixed(idx >= 2 ? 1 : 0)} ${units[idx]}`;
}
