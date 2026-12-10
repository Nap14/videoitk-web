import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';
import { LmsTokenHelp } from './components/lms-token-help.component';

/** «Налаштування»: profile, SendPulse token, YouTube; school settings for admins. */
export class SettingsPage extends BasePage {
  readonly heading: Locator;
  readonly lmsCard: Locator;
  readonly lmsTokenHelp: LmsTokenHelp;
  readonly tokenPageInput: Locator;
  readonly saveTokenPageButton: Locator;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Профіль викладача' });
    this.lmsCard = page.getByRole('region', { name: 'Токен SendPulse LMS' });
    this.lmsTokenHelp = new LmsTokenHelp(this.lmsCard);
    this.tokenPageInput = page.getByLabel('Сторінка SendPulse для оновлення токена');
    this.saveTokenPageButton = page.getByRole('button', { name: 'Зберегти сторінку' });
  }

  async setTokenPage(url: string): Promise<void> {
    await this.tokenPageInput.fill(url);
    await this.saveTokenPageButton.click();
  }

  message(text: string | RegExp): Locator {
    return this.page.getByText(text);
  }
}
