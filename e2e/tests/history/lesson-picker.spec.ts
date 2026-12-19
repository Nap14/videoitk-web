import { expect, test } from '../../fixtures';

test.describe('Історія: урок LMS вибирають зі списку', () => {
  test('when no lesson has the date, the teacher finds one by name and the video goes there', async ({
    asTeacher,
    lmsLessons,
  }) => {
    const history = await asTeacher.goToHistory();
    await expect(history.records.root).toContainText('не знайдено в курсі');

    await history.openLessonPicker();
    await expect(history.lessonPicker).toContainText('Python 16.12.2026');
    await expect(history.lessonOption('Заняття 3. Функції')).toBeVisible();

    await history.searchLesson('цикли');
    await expect(history.lessonOption('Заняття 3. Функції')).toBeHidden();
    await history.lessonOption('Заняття 2. Цикли').click();

    await expect(history.lessonPicker).toBeHidden();
    await expect(history.records.root).toContainText('Урок: Заняття 2. Цикли');
    await expect(history.page.getByRole('button', { name: 'Обрати урок' })).toBeHidden();
    expect(lmsLessons.picked).toEqual([12]);
  });

  test('the search says when nothing matches, and Escape closes the list without syncing', async ({
    asTeacher,
    lmsLessons,
  }) => {
    const history = await asTeacher.goToHistory();
    await history.openLessonPicker();
    await history.searchLesson('такого немає');
    await expect(history.lessonPicker).toContainText('Нічого не знайдено');

    await history.page.keyboard.press('Escape');
    await expect(history.lessonPicker).toBeHidden();
    expect(lmsLessons.picked).toEqual([]);
  });
});
