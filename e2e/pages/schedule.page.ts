import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';

/** «Розклад»: the teacher's weekly lessons. */
export class SchedulePage extends BasePage {
  readonly heading: Locator;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Мій тижневий розклад' });
  }

  lesson(courseName: string): Locator {
    return this.page.getByText(courseName, { exact: true }).first();
  }
}
