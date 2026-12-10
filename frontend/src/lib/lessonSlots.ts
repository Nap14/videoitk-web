import { ApiError, apiFetch } from './api';

// Shared by the lesson modal and the pages that use it. Kept out of LessonModal.tsx so that file
// exports only a component (React Fast Refresh needs that).

export const DAYS = [
  { key: 'Monday', label: 'Понеділок', short: 'Пн' },
  { key: 'Tuesday', label: 'Вівторок', short: 'Вт' },
  { key: 'Wednesday', label: 'Середа', short: 'Ср' },
  { key: 'Thursday', label: 'Четвер', short: 'Чт' },
  { key: 'Friday', label: "П'ятниця", short: 'Пт' },
  { key: 'Saturday', label: 'Субота', short: 'Сб' },
  { key: 'Sunday', label: 'Неділя', short: 'Нд' },
];

export class SaveCancelledError extends Error {}

/**
 * Saves a slot; if another lesson already occupies that exact day/time the backend answers 409
 * and we ask the teacher whether to replace it.
 */
export async function saveSlotWithConflictPrompt(
  url: string,
  method: 'POST' | 'PUT',
  body: Record<string, unknown>
): Promise<void> {
  try {
    await apiFetch(url, { method, body: JSON.stringify(body) });
  } catch (err) {
    if (err instanceof ApiError && err.code === 'slot_conflict') {
      if (!window.confirm(`${err.message}\n\nСтарий урок буде видалено з розкладу.`)) {
        throw new SaveCancelledError('cancelled');
      }
      await apiFetch(url, { method, body: JSON.stringify({ ...body, overwrite: true }) });
      return;
    }
    throw err;
  }
}
