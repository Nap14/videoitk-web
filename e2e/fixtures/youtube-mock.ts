import type { Page } from '@playwright/test';

const UPLOAD_URL = 'https://upload.youtube.test/session';
const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'PUT, OPTIONS',
  'Access-Control-Allow-Headers': '*',
  'Access-Control-Expose-Headers': 'Range',
};

/**
 * Stands in for YouTube: our /api/uploads/init and /complete (they call YouTube on the server)
 * and the browser's resumable PUT to YouTube. Counts calls; can hold the upload until release().
 */
export class YoutubeMock {
  readonly calls = { init: 0, put: 0, complete: 0 };
  private holdUntil: Promise<void> = Promise.resolve();
  private releaseFn: () => void = () => undefined;
  private nextRecordId = 9000;

  constructor(private readonly page: Page) {}

  /** The next uploads stay "in progress" until release() is called. */
  holdUploads(): void {
    this.holdUntil = new Promise((resolve) => (this.releaseFn = resolve));
  }

  release(): void {
    this.releaseFn();
  }

  /** YouTube refuses every new upload with this error. */
  async failInit(detail: string): Promise<void> {
    await this.page.route('**/api/uploads/init', (route) => route.fulfill({ status: 502, json: { detail } }));
  }

  async install(): Promise<void> {
    await this.page.route('**/api/uploads/init', async (route) => {
      this.calls.init += 1;
      const id = this.nextRecordId++;
      const body = route.request().postDataJSON();
      await route.fulfill({
        json: { record_id: id, upload_url: `${UPLOAD_URL}/${id}`, youtube_title: `${body.course_name}/${body.lesson_date_str}` },
      });
    });

    await this.page.route(`${UPLOAD_URL}/*`, async (route) => {
      if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers: CORS });
      this.calls.put += 1;
      await this.holdUntil;
      const id = route.request().url().split('/').pop();
      await route.fulfill({ status: 201, headers: CORS, json: { id: `video${id}` } });
    });

    await this.page.route('**/api/uploads/*/complete', async (route) => {
      this.calls.complete += 1;
      const id = Number(route.request().url().split('/').at(-2));
      const { youtube_video_id } = route.request().postDataJSON();
      await route.fulfill({
        json: {
          record: {
            id, folder_name: '', recording_dt_iso: '', lesson_date_str: '', timezone_used: 'Europe/Kyiv',
            course_name: '', part_suffix: '', lms_course_id: '', thumbnail_id: null,
            youtube_video_id, youtube_url: `https://youtu.be/${youtube_video_id}`, youtube_status: 'uploaded',
            youtube_details: 'завантажено', lms_lesson_name: null, lms_status: 'skipped', lms_details: '', created_at: null,
          },
          lms_health: { color: 'red', label: 'LMS', message: '', expires_at: null },
        },
      });
    });
  }
}
