import { expect, test } from '../../fixtures';
import { uniqueSuffix } from '../../fixtures/factories';
import { pngFile } from '../../fixtures/images';
import { App } from '../../pages/app';

test.describe('Керування обкладинками', () => {
  test('an admin joins two equal covers of a teacher and deletes the unused one', async ({
    asTeacher,
    superadmin,
    browser,
    baseURL,
  }, testInfo) => {
    const id = uniqueSuffix(testInfo);
    const thumbnails = await asTeacher.goToThumbnails();
    await thumbnails.uploadWithKeyboard([pngFile(`first-${id}.png`), pngFile(`second-${id}.png`)]);
    await expect(thumbnails.cover(`second-${id}`)).toBeVisible();

    const context = await browser.newContext({ baseURL });
    const adminsApp = new App(await context.newPage());
    await adminsApp.useToken(superadmin.token);
    await adminsApp.openSignedIn();
    const admin = await adminsApp.goToAdmin();
    await admin.openSection('Обкладинки');
    const { covers } = admin;

    await expect(covers.cover(`first-${id}`)).toContainText('Є така сама');
    await covers.select(`first-${id}`);
    await covers.select(`second-${id}`);
    await covers.mergeInto(`first-${id}`);
    await expect(covers.status).toContainText("об'єднано");
    await expect(covers.cover(`second-${id}`)).toHaveCount(0);

    await covers.select(`first-${id}`);
    await covers.deleteSelected();
    await expect(covers.status).toContainText('Видалено обкладинок: 1');
    await expect(covers.cover(`first-${id}`)).toHaveCount(0);
    await context.close();
  });

  test('a teacher cannot manage the covers of others', async ({ teacher }) => {
    expect((await teacher.api.admin.deleteCovers([1])).status()).toBe(403);
  });
});
