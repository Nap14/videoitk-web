import { expect, test } from '../../fixtures';

const COURSE = 'Unity Старт';
const VIDEO = `03.12.26 ${COURSE}.mp4`; // Thursday

test.describe('Завантаження: перемикання вкладок', () => {
  test.beforeEach(async ({ teacher }) => {
    await teacher.api.schedule.createSlot({ day_of_week: 'Thursday', start_time: '19:00', course_name: COURSE });
  });

  test('an upload keeps going while another tab is open', async ({ asTeacher, zoomFolders, youtube }) => {
    const { page, upload } = asTeacher;
    await upload.selectZoomFolder(zoomFolders.create([VIDEO]));
    youtube.holdUploads();

    await test.step('start the upload', async () => {
      await upload.row(VIDEO).startUpload();
      await expect.poll(() => youtube.calls.put).toBe(1);
      await expect(page).toHaveTitle(/Іде завантаження/);
    });

    await test.step('it finishes while «Історія» is open', async () => {
      await asTeacher.goToHistory();
      youtube.release();
      await expect.poll(() => youtube.calls.complete).toBe(1);
    });

    await test.step('back on «Завантаження»: the result is there, nothing ran twice', async () => {
      await asTeacher.goToUpload();
      await expect(upload.logEntry(/✅ Завантажено: https:\/\/youtu\.be\/video\d+/)).toBeVisible();
      await expect(page).not.toHaveTitle(/Іде завантаження/);
      expect(youtube.calls).toEqual({ init: 1, put: 1, complete: 1 });
    });
  });
});
