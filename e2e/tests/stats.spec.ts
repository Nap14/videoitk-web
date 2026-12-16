import { expect, test } from '../fixtures';

test.describe('Статистика', () => {
  test('superadmin sees every teacher in the usage statistics @smoke', async ({ teacher, asSuperadmin }) => {
    const stats = await asSuperadmin.goToStats();

    await expect(stats.users.rowWith(teacher.email)).toBeVisible();
    await expect(stats.storage).toContainText(/Зайнято \d/);
  });

  test('the statistics API is closed to teachers and leaks no secrets', async ({ teacher, superadmin }) => {
    expect((await teacher.api.admin.stats()).status()).toBe(403);
    expect((await teacher.api.admin.storage()).status()).toBe(403);

    const body = await (await superadmin.admin.stats()).text();
    expect(body).not.toContain('password');
    expect(body).not.toContain('lms_token_encrypted');
  });
});
