import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';

export type ImageFile = { name: string; mimeType: string; buffer: Buffer };

/** «Обкладинки»: YouTube cover images. */
export class ThumbnailsPage extends BasePage {
  readonly heading: Locator;
  /** Drop zone that is also a button opening the file picker. */
  readonly uploadZone: Locator;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Обкладинки для YouTube' });
    this.uploadZone = page.getByRole('button', { name: 'Обрати файли обкладинок' });
  }

  /** A cover card, found by its image's name (the file name without the extension). */
  cover(name: string): Locator {
    return this.page.getByRole('img', { name });
  }

  /** Opens the file picker with the keyboard only (Tab focus + Enter) and picks the files. */
  async uploadWithKeyboard(files: ImageFile[]): Promise<void> {
    await this.uploadZone.focus();
    const chooser = this.page.waitForEvent('filechooser');
    await this.page.keyboard.press('Enter');
    await (await chooser).setFiles(files);
  }
}
