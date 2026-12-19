import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';
import { Table } from './components/table.component';

export class HistoryPage extends BasePage {
  readonly heading: Locator;
  readonly records: Table;

  /** «Оберіть урок у LMS»: the lessons of the course, with a search */
  readonly lessonPicker: Locator;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Історія завантажень та звіти' });
    this.records = new Table(page.getByRole('table'));
    this.lessonPicker = page.getByRole('dialog', { name: 'Оберіть урок у LMS' });
  }

  async openLessonPicker(): Promise<void> {
    await this.page.getByRole('button', { name: 'Обрати урок' }).click();
  }

  async searchLesson(text: string): Promise<void> {
    await this.lessonPicker.getByRole('searchbox', { name: 'Пошук за назвою уроку' }).fill(text);
  }

  lessonOption(name: string): Locator {
    return this.lessonPicker.getByRole('list', { name: 'Уроки курсу' }).getByRole('button', { name });
  }
}
