import type { Locator } from '@playwright/test';

/** «Керування» → «Обкладинки»: every teacher's covers. */
export class CoversCard {
  readonly status: Locator;
  readonly deleteButton: Locator;

  constructor(readonly root: Locator) {
    this.status = root.getByRole('status');
    this.deleteButton = root.getByRole('button', { name: 'Видалити', exact: true });
  }

  /** `text`: a part of the cover's or the owner's name */
  cover(text: string): Locator {
    return this.root.getByRole('listitem').filter({ hasText: text });
  }

  async select(text: string): Promise<void> {
    await this.cover(text).getByRole('checkbox').check();
  }

  async mergeInto(text: string): Promise<void> {
    await this.root.getByRole('button', { name: "Об'єднати" }).click();
    await this.root.getByRole('radio', { name: text }).check();
    await this.root.getByRole('button', { name: 'Залишити вибрану, інші видалити' }).click();
  }

  /** Presses «Видалити» and agrees in the browser's confirmation. */
  async deleteSelected(): Promise<void> {
    this.root.page().once('dialog', (dialog) => void dialog.accept());
    await this.deleteButton.click();
  }
}
