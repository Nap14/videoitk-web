import { SEED_SUPERADMIN } from '../config/env';
import { expect, test } from '../fixtures';

test.describe('Вхід', () => {
  test('teacher signs in through the form @smoke', async ({ app, teacher }) => {
    await app.open();
    await app.login.signIn(teacher);

    await app.upload.waitUntilLoaded();
    await expect(app.page.getByText(teacher.name).first()).toBeVisible();
    await expect(app.nav.tab('Статистика')).toHaveCount(0); // superadmin-only
  });

  test('a wrong password is refused', async ({ app }) => {
    await app.open();
    await app.login.signIn({ email: SEED_SUPERADMIN.email, password: 'Wrong-password-1' });

    await expect(app.login.error).toBeVisible();
    await expect(app.nav.tab('Завантаження')).toHaveCount(0);
  });
});
