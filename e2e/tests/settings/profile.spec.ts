import { expect, test } from '../../fixtures';

test.describe('Налаштування', () => {
  // The profile fields are found by their visible labels: this fails if a label loses its control.
  test('a teacher renames themselves and the new name stays after a reload', async ({ asTeacher }) => {
    const settings = await asTeacher.goToSettings();
    // read-only until «Змінити»: a stray click must not change settings
    await expect(settings.nameField).toBeDisabled();

    await settings.renameTo('Нове Ім’я Викладача');
    await expect(settings.notice).toBeVisible();

    await asTeacher.page.reload();
    await asTeacher.goToSettings();
    await expect(settings.nameField).toHaveValue('Нове Ім’я Викладача');
    await expect(settings.nameField).toBeDisabled();
  });
});
