import type { Locator, Page } from '@playwright/test';

export type Tab = 'Завантаження' | 'Розклад' | 'Обкладинки' | 'Історія' | 'Налаштування' | 'Статистика';

/** Header navigation, present on every signed-in page. */
export class NavBar {
  readonly root: Locator;

  constructor(page: Page) {
    this.root = page.getByRole('navigation');
  }

  tab(name: Tab): Locator {
    return this.root.getByRole('button', { name, exact: true });
  }

  async open(name: Tab): Promise<void> {
    await this.tab(name).click();
  }
}
