import { expect, test } from '../../fixtures';

// 03.12.26 is a Thursday: the slot below is the lesson of that day
const COURSE = 'Python Старт';
const MATCHED_VIDEO = `03.12.26 ${COURSE}.mp4`;
const UNKNOWN_VIDEO = '03.12.26 Робототехніка.mp4';

test.describe('Завантаження: курс відео', () => {
  // before signing in, so the page loads with the lesson already in the schedule
  test.beforeEach(async ({ teacher }) => {
    await teacher.api.schedule.createSlot({ day_of_week: 'Thursday', start_time: '18:00', course_name: COURSE });
  });

  // Regression: the old code picked dropdown vs text input from the course list at the moment the
  // folder was read; right after the page opened the list wasn't loaded yet, so rows fell back to a
  // text input. Choosing the folder immediately after sign-in reproduces that timing.
  test('the course is chosen from a dropdown by default', async ({ asTeacher, zoomFolders }) => {
    const upload = asTeacher.upload;
    await upload.selectZoomFolder(zoomFolders.create([MATCHED_VIDEO, UNKNOWN_VIDEO]));

    await expect(upload.row(MATCHED_VIDEO).courseSelect).toHaveValue(COURSE);
    await expect(upload.row(UNKNOWN_VIDEO).courseSelect).toHaveValue('');
    await expect(upload.row(UNKNOWN_VIDEO).manualCourseInput).toHaveCount(0);
  });

  test('a course typed by hand stays selected when going back to the list', async ({ asTeacher, zoomFolders }) => {
    await asTeacher.upload.selectZoomFolder(zoomFolders.create([UNKNOWN_VIDEO]));
    const row = asTeacher.upload.row(UNKNOWN_VIDEO);

    await row.typeCourseManually('Мій новий курс');
    await row.backToCourseList();

    await expect(row.courseSelect).toHaveValue('Мій новий курс');
    await expect(row.notInScheduleOption('Мій новий курс')).toBeAttached();
  });
});
