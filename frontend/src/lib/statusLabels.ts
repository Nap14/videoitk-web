/**
 * Human-readable (Ukrainian) labels for the machine status codes stored in the DB.
 * The codes themselves ('synced', 'uploaded', ...) stay in English: they are identifiers, not UI text.
 */
const YOUTUBE_STATUS: Record<string, string> = {
  pending: 'Очікує',
  uploading: 'Завантажується',
  uploaded: 'Завантажено',
  already_uploaded: 'Вже на YouTube',
  failed: 'Помилка завантаження',
};

const LMS_STATUS: Record<string, string> = {
  pending: 'Очікує',
  synced: 'Додано в LMS',
  failed: 'Помилка LMS',
  auth_error: 'Токен LMS недійсний',
  skipped: 'Пропущено',
};

export const youtubeStatusLabel = (code: string | null | undefined): string =>
  (code && YOUTUBE_STATUS[code]) || code || '—';

export const lmsStatusLabel = (code: string | null | undefined): string =>
  (code && LMS_STATUS[code]) || code || '—';

/** Tailwind classes for an LMS status badge */
export const lmsStatusBadgeClass = (code: string | null | undefined): string => {
  switch (code) {
    case 'synced':
      return 'bg-emerald-500/20 text-emerald-300';
    case 'skipped':
      return 'bg-slate-800 text-slate-400';
    case 'pending':
      return 'bg-amber-500/20 text-amber-300';
    default:
      return 'bg-rose-500/20 text-rose-300';
  }
};
