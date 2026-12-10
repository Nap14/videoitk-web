import type { Locator, Page } from '@playwright/test';

/** Strip at the top of the app in preview mode: LMS token state switcher and the way out. */
export class PreviewBanner {
  readonly root: Locator;
  readonly tokenState: Locator;
  readonly exitButton: Locator;

  constructor(page: Page) {
    this.root = page.getByRole('region', { name: 'Режим перегляду' });
    this.tokenState = this.root.getByLabel('Стан токена LMS:');
    this.exitButton = this.root.getByRole('button', { name: 'Вийти з перегляду' });
  }

  async setTokenState(label: 'Дійсний' | 'Скоро спливе' | 'Прострочений' | 'Відхилений SendPulse' | 'Не додано'): Promise<void> {
    await this.tokenState.selectOption({ label });
  }
}
