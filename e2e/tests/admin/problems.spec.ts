import { expect, test } from '../../fixtures';
import { uniqueSuffix } from '../../fixtures/factories';
import { YoutubeMock } from '../../fixtures/youtube-mock';
import { App } from '../../pages/app';

test.describe('Помилки завантажень', () => {
  test('the superadmin sees what went wrong and what to do', async ({ asSuperadmin, uploadProblems }) => {
    await uploadProblems.show({
      teacher: 'Викладач Перший',
      details: 'Помилка API SendPulse (409)',
      guide: { id: 1, title: 'Урок відкритий', phrases: ['(409)'], steps: ['Закрийте вкладку з курсом'] },
    });
    const admin = await asSuperadmin.goToAdmin();

    await expect(admin.section('Помилки')).toContainText('1');
    await admin.openSection('Помилки');
    await expect(admin.problems).toContainText('Викладач Перший');
    await expect(admin.problems).toContainText('Помилка API SendPulse (409)');
    await expect(admin.problems).toContainText('Закрийте вкладку з курсом');

    uploadProblems.clear();
    await admin.reloadProblems();
    await expect(admin.problems).toContainText('Помилок немає');
  });

  test('a problem marked as solved leaves the list and can be taken back', async ({ asSuperadmin, uploadProblems }) => {
    await uploadProblems.show({ teacher: 'Викладач Перший', details: 'помилка обкладинки: 403' });
    const admin = await asSuperadmin.goToAdmin();
    await admin.openSection('Помилки');

    await admin.markProblemSolved();
    await expect(admin.problems).toContainText('Помилок немає');
    await expect(admin.problems).not.toContainText('помилка обкладинки: 403');

    await admin.takeBackSolvedProblem();
    await expect(admin.problems).toContainText('помилка обкладинки: 403');
  });

  test('a guide written for a new error reaches the teacher at once', async ({
    asSuperadmin,
    uploadProblems,
    teacher,
    browser,
    baseURL,
    zoomFolders,
  }, testInfo) => {
    const error = `Дивна помилка ${uniqueSuffix(testInfo)}`;
    await uploadProblems.show({ teacher: teacher.name, details: error });
    const admin = await asSuperadmin.goToAdmin();
    await admin.openSection('Помилки');

    const context = await browser.newContext({ baseURL });
    const teachersApp = new App(await context.newPage());
    await teachersApp.useToken(teacher.api.token);
    await new YoutubeMock(teachersApp.page).failInit(error);
    await teacher.api.schedule.createSlot({ day_of_week: 'Thursday', start_time: '19:00', course_name: 'Unity' });
    await teachersApp.openSignedIn();
    const { upload } = teachersApp;
    const video = '03.12.26 Unity.mp4';

    await test.step('an unknown error sends the teacher to the administrator', async () => {
      await upload.selectZoomFolder(zoomFolders.create([video]));
      await upload.row(video).startUpload();
      await upload.row(video).openErrorHelp();
      await expect(upload.row(video).errorHelp).toContainText('ще немає інструкції. Напишіть адміністратору сайту');
    });

    await test.step('the superadmin writes the steps', async () => {
      await admin.writeGuideForProblem();
      await admin.guides.fillAndSave({ title: error, steps: 'Перезапустіть Zoom\nСпробуйте ще раз' });
      await expect(admin.guides.guide(error)).toBeVisible();
    });

    await test.step('the teacher sees them', async () => {
      await teachersApp.openSignedIn();
      await upload.selectZoomFolder(zoomFolders.create([video]));
      await upload.row(video).startUpload();
      await upload.row(video).openErrorHelp();
      await expect(upload.row(video).errorHelp).toContainText('Перезапустіть Zoom');
    });

    await admin.guides.delete(error);
    await expect(admin.guides.guide(error)).toHaveCount(0);
    await context.close();
  });

  test('the list is closed to teachers and admins', async ({ teacher, asAdmin }) => {
    expect((await teacher.api.admin.problems()).status()).toBe(403);
    const admin = await asAdmin.goToAdmin();
    await expect(admin.section('Запрошення')).toBeVisible();
    await expect(admin.section('Помилки')).toHaveCount(0);
  });
});
