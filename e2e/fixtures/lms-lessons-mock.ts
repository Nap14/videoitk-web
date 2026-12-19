import type { Page } from '@playwright/test';

const LESSONS = [
  { id: 11, name: 'Заняття 1. Знайомство', section: 'Модуль 1' },
  { id: 12, name: 'Заняття 2. Цикли', section: 'Модуль 1' },
  { id: 21, name: 'Заняття 3. Функції', section: 'Модуль 2' },
];

/**
 * Stands in for the history and SendPulse: one video whose LMS lesson was not found by its date,
 * and the course lessons to pick from. A real failed sync needs SendPulse, which tests don't reach.
 */
export class LmsLessonsMock {
  /** The lesson ids sent with «sync», in turn (null: found by the date) */
  readonly picked: (number | null)[] = [];
  private record = {
    id: 1, folder_name: 'f', recording_dt_iso: '', lesson_date_str: '16.12.2026 18:00', timezone_used: 'Europe/Kyiv',
    course_name: 'Python', part_suffix: '', lms_course_id: '5', thumbnail_id: null, youtube_video_id: 'AAAAAAAAAAA',
    youtube_url: 'https://youtu.be/AAAAAAAAAAA', youtube_status: 'uploaded', youtube_details: 'додано в плейлист',
    lms_lesson_name: null as string | null, lms_status: 'failed',
    lms_details: "Урок з датою '16.12.26' не знайдено в курсі 5", created_at: '2026-12-16T17:50:00+00:00',
  };

  constructor(private readonly page: Page) {}

  async install(): Promise<void> {
    await this.page.route('**/api/uploads/history', (route) => route.fulfill({ json: { records: [this.record] } }));
    await this.page.route('**/api/lms/sync-record/1/lessons', (route) =>
      route.fulfill({ json: { course_id: '5', lessons: LESSONS } })
    );
    await this.page.route('**/api/lms/sync-record/1', async (route) => {
      const id = (route.request().postDataJSON() as { lesson_id?: number } | null)?.lesson_id ?? null;
      this.picked.push(id);
      const lesson = LESSONS.find((l) => l.id === id);
      if (lesson) {
        Object.assign(this.record, { lms_status: 'synced', lms_lesson_name: lesson.name, lms_details: 'Кнопку відео оновлено' });
      }
      await route.fulfill({
        json: {
          record_id: 1, lms_status: this.record.lms_status, lms_lesson_name: this.record.lms_lesson_name,
          lms_details: this.record.lms_details, gradebook_topic_synced: false,
          lms_health: { status: 'active', message: '', api_ok: true },
        },
      });
    });
  }
}
