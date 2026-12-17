import type { Locator } from '@playwright/test';

/** «Керування» → «Помилки» → «Інструкції для викладачів». */
export class GuidesCard {
  constructor(readonly root: Locator) {}

  guide(title: string): Locator {
    return this.root.getByRole('listitem').filter({ hasText: title });
  }

  /** The form is already open with the error's phrase filled in. */
  async fillAndSave(guide: { title: string; steps: string }): Promise<void> {
    await this.root.getByRole('textbox', { name: 'Назва' }).fill(guide.title);
    await this.root.getByRole('textbox', { name: /^Кроки/ }).fill(guide.steps);
    await this.root.getByRole('button', { name: 'Зберегти' }).click();
  }

  /** Presses the bin and agrees in the browser's confirmation. */
  async delete(title: string): Promise<void> {
    this.root.page().once('dialog', (dialog) => void dialog.accept());
    await this.root.getByRole('button', { name: `Видалити «${title}»` }).click();
  }
}
