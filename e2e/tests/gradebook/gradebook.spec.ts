import { expect, test } from '../../fixtures';

// The superadmin opens the gradebook per account (tests/admin). Connecting a real
// Google Sheet needs Google, which e2e never reaches; the grid logic is covered by backend unit tests.
test.describe('Журнал оцінок', () => {
  test.beforeEach(async ({ teacher }) => {
    await teacher.api.schedule.createSlot({ day_of_week: 'Monday', start_time: '18:00', course_name: 'Unity Pro' });
  });

  test('a teacher sees no gradebook: a lesson click still opens its settings', async ({ asTeacher, apiTraffic }) => {
    const schedule = await asTeacher.goToSchedule();
    await schedule.openLesson('Unity Pro');

    await expect(schedule.lessonSettings).toBeVisible();
    await expect(schedule.gradebook).toBeHidden();
    await schedule.closeLessonSettings();

    await schedule.openLessonSettings('Unity Pro');
    await expect(schedule.lessonSettings).toBeVisible();
    await schedule.closeLessonSettings();

    const settings = await asTeacher.goToSettings();
    await expect(settings.gradebookCard).toBeHidden();
    // a teacher's browser never asks the gradebook API
    expect(apiTraffic.requests.filter((r) => r.includes('/api/gradebook'))).toEqual([]);
  });

  test('the superadmin sees the Google Sheets gradebook card', async ({ asSuperadmin }) => {
    const settings = await asSuperadmin.goToSettings();

    await expect(settings.gradebookCard).toBeVisible();
    // no Google OAuth client on the test server: the connect button is there but disabled
    await expect(settings.connectGradebookButton).toBeDisabled();
  });
});
