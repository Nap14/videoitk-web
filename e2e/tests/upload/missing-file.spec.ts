import { expect, test } from '../../fixtures';

const COURSE = 'Unity Старт';
const VIDEO = `03.12.26 ${COURSE}.mp4`; // Thursday

test.describe('Завантаження: файл зник', () => {
  test('a video deleted from the disk is reported at once, without retries', async ({
    teacher,
    asTeacher,
    zoomFolders,
    youtube,
  }) => {
    await teacher.api.schedule.createSlot({ day_of_week: 'Thursday', start_time: '19:00', course_name: COURSE });
    const { upload } = asTeacher;
    const folder = zoomFolders.create([VIDEO]);
    await upload.selectZoomFolder(folder);
    await expect(upload.row(VIDEO).uploadButton).toBeEnabled();

    zoomFolders.deleteVideo(folder, VIDEO);
    await upload.row(VIDEO).startUpload();

    await expect(upload.logEntry(/❌ Помилка .*Файл відео недоступний/)).toBeVisible();
    await upload.row(VIDEO).openErrorHelp();
    await expect(upload.row(VIDEO).errorHelp).toContainText('Перевірте «Історію»');
    expect(youtube.calls).toEqual({ init: 0, put: 0, complete: 0 });
  });
});
