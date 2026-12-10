import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';

/** «Обкладинки»: YouTube cover images. */
export class ThumbnailsPage extends BasePage {
  readonly heading: Locator;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Обкладинки для YouTube' });
  }
}
