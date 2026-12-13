import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';

/** «Налаштування»: profile, SendPulse token, YouTube, calendar, gradebook. */
export class SettingsPage extends BasePage {
  readonly heading: Locator;
  readonly bookmarkletToggle: Locator;
  readonly bookmarklet: Locator;
  readonly nameField: Locator;
  readonly saveProfileButton: Locator;
  /** Settings fields are read-only until «Змінити» */
  readonly editNameButton: Locator;
  readonly notice: Locator;
  /** Google Sheets gradebook card (accounts the superadmin opened the gradebook for) */
  readonly gradebookCard: Locator;
  readonly connectGradebookButton: Locator;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Профіль викладача' });
    this.bookmarkletToggle = page.getByRole('button', { name: /Оновлювати токен в один клік/ });
    this.bookmarklet = page.getByText('Токен → VideoITK', { exact: true });
    this.nameField = page.getByLabel("Ім'я", { exact: true });
    this.saveProfileButton = page.getByRole('button', { name: 'Зберегти', exact: true });
    this.editNameButton = page.getByRole('button', { name: "Змінити: Ім'я" });
    this.notice = page.getByText('Профіль збережено');
    this.gradebookCard = page.getByRole('heading', { name: 'Журнал оцінок (Google Sheets)' });
    this.connectGradebookButton = page.getByRole('button', { name: 'Підключити Google Sheets' });
  }

  async renameTo(name: string): Promise<void> {
    await this.editNameButton.click();
    await this.nameField.fill(name);
    await this.saveProfileButton.click();
  }
}
