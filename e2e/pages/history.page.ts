import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';
import { Table } from './components/table.component';

export class HistoryPage extends BasePage {
  readonly heading: Locator;
  readonly records: Table;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Історія завантажень та звіти' });
    this.records = new Table(page.getByRole('table'));
  }
}
