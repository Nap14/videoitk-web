import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';

/** «Розклад»: the teacher's weekly lessons. */
export class SchedulePage extends BasePage {
  readonly heading: Locator;
  /** LessonModal opened for an existing lesson */
  readonly lessonSettings: Locator;
  /** The gradebook popup (Google Sheets) */
  readonly gradebook: Locator;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Мій тижневий розклад' });
    this.lessonSettings = page.getByRole('heading', { name: 'Редагувати заняття' });
    this.gradebook = page.getByRole('dialog', { name: /^Журнал:/ });
  }

  async openLesson(courseName: string): Promise<void> {
    await this.lesson(courseName).click();
  }

  /** Right click: lesson settings, with or without the gradebook */
  async openLessonSettings(courseName: string): Promise<void> {
    await this.lesson(courseName).click({ button: 'right' });
  }

  async closeLessonSettings(): Promise<void> {
    await this.page.getByRole('button', { name: 'Скасувати' }).click();
  }

  lesson(courseName: string): Locator {
    return this.page.getByText(courseName, { exact: true }).first();
  }
}
