import { expect, test } from '../../fixtures';
import { App } from '../../pages/app';

test.describe('Керування', () => {
  test('a feature opened for one teacher appears in their settings, and closes again', async ({
    asSuperadmin,
    teacher,
    browser,
    baseURL,
  }) => {
    const admin = await asSuperadmin.goToAdmin();
    await admin.search.fill(teacher.email);
    const gradebook = admin.featureSwitch(teacher.email, 'Журнал оцінок');
    const autofill = admin.featureSwitch(teacher.email, 'Авторозставляння');
    await expect(gradebook).not.toBeChecked();
    await expect(autofill).toBeDisabled(); // works only together with the gradebook

    await gradebook.click();
    await expect(gradebook).toBeChecked();
    await expect(autofill).toBeEnabled();

    const context = await browser.newContext({ baseURL });
    const teachersApp = new App(await context.newPage());
    await teachersApp.useToken(teacher.api.token);
    await teachersApp.openSignedIn();
    await expect((await teachersApp.goToSettings()).gradebookCard).toBeVisible();

    await gradebook.click();
    await expect(gradebook).not.toBeChecked();
    await teachersApp.openSignedIn();
    await expect((await teachersApp.goToSettings()).gradebookCard).toBeHidden();
    await context.close();
  });

  test('an admin can invite and change school settings, but not open features or see statistics', async ({ asAdmin }) => {
    const admin = await asAdmin.goToAdmin();
    await expect(admin.section('Доступи')).toHaveCount(0);
    await expect(admin.section('Статистика')).toHaveCount(0);

    expect(await admin.invites.create('Викладач')).toContain('invite=');

    await admin.openSection('Школа');
    await expect(admin.schoolHeading).toBeVisible();

    await asAdmin.goToSettings(); // all of it lives in one place
    await expect(admin.schoolHeading).toBeHidden();
  });

  test('an invite can be for several teachers, but not for an address or an admin', async ({ asSuperadmin }) => {
    const admin = await asSuperadmin.goToAdmin();
    await admin.openSection('Запрошення');
    const { invites } = admin;
    await invites.email.fill('one@example.com');
    await expect(invites.people).toBeHidden();
    await invites.email.fill('');
    await invites.people.fill('3');
    expect(await invites.create('Викладач')).toContain('invite=');
    await expect(invites.root.getByRole('row').nth(1)).toContainText('0 з 3');

    await invites.type.selectOption({ label: 'Адміністратор' });
    await expect(invites.people).toBeHidden();
  });

  test('a teacher cannot open a feature for themselves', async ({ teacher }) => {
    expect((await teacher.api.admin.setFeature(1, 'gradebook', true)).status()).toBe(403);
  });
});
