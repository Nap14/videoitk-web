import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';
import { Table } from './components/table.component';

/** «Керування» → «Статистика» (superadmin only). */
export class StatsPage extends BasePage {
  readonly heading: Locator;
  readonly users: Table;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Статистика використання' });
    this.users = new Table(page.getByRole('table'));
  }
}
