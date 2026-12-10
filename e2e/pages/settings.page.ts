import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';
import { InvitesCard } from './components/invites-card.component';

/** «Налаштування»: profile, SendPulse token, YouTube, calendar; school settings and invites for admins. */
export class SettingsPage extends BasePage {
  readonly heading: Locator;
  readonly invites: InvitesCard;
  readonly bookmarkletToggle: Locator;
  readonly bookmarklet: Locator;
  readonly nameField: Locator;
  readonly saveProfileButton: Locator;
  readonly notice: Locator;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Профіль викладача' });
    this.invites = new InvitesCard(page.getByRole('region', { name: 'Запрошення' }));
    this.bookmarkletToggle = page.getByRole('button', { name: /Оновлювати токен в один клік/ });
    this.bookmarklet = page.getByText('Токен → VideoITK', { exact: true });
    this.nameField = page.getByLabel("Ім'я", { exact: true });
    this.saveProfileButton = page.getByRole('button', { name: 'Зберегти профіль' });
    this.notice = page.getByText('Профіль збережено');
  }

  async renameTo(name: string): Promise<void> {
    await this.nameField.fill(name);
    await this.saveProfileButton.click();
  }
}
