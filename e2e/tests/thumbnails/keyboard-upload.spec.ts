import { expect, test } from '../../fixtures';
import { pngFile } from '../../fixtures/images';

test.describe('Обкладинки', () => {
  // Regression: the drop zone was a plain div with a hidden file input, so the picker could not be
  // opened without a mouse.
  test('a teacher uploads a cover using only the keyboard', async ({ asTeacher }) => {
    const thumbnails = await asTeacher.goToThumbnails();

    await thumbnails.uploadWithKeyboard([pngFile('keyboard-cover.png')]);

    await expect(thumbnails.cover('keyboard-cover')).toBeVisible();
  });
});
