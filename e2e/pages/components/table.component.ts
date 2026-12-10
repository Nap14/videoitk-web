import type { Locator } from '@playwright/test';

/** Any data table: rows found by the text they contain. */
export class Table {
  constructor(readonly root: Locator) {}

  rowWith(text: string): Locator {
    return this.root.getByRole('row').filter({ hasText: text });
  }
}
