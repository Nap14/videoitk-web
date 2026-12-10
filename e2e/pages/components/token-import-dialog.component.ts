import type { Locator, Page } from '@playwright/test';

/** «Токен із SendPulse»: confirm a token that arrived from the bookmarklet. */
export class TokenImportDialog {
  readonly root: Locator;
  readonly validUntil: Locator;
  readonly confirmButton: Locator;
  readonly cancelButton: Locator;

  constructor(page: Page) {
    this.root = page.getByRole('dialog', { name: 'Токен із SendPulse' });
    this.validUntil = this.root.getByText(/дійсний до/);
    this.confirmButton = this.root.getByRole('button', { name: 'Оновити токен' });
    this.cancelButton = this.root.getByRole('button', { name: 'Скасувати' });
  }

  async cancel(): Promise<void> {
    await this.cancelButton.click();
  }
}
