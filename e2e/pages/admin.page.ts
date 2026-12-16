import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';
import { CoversCard } from './components/covers-card.component';
import { InvitesCard } from './components/invites-card.component';
import { Table } from './components/table.component';

export type AdminSection = 'Доступи' | 'Статистика' | 'Запрошення' | 'Обкладинки' | 'Школа';
export type Feature = 'Google Calendar' | 'Журнал оцінок' | 'Авторозставляння';

/** «Керування» (admins): invites and school settings; features per account and statistics for the superadmin. */
export class AdminPage extends BasePage {
  readonly heading: Locator;
  /** «Доступи»: one row per account, one switch per feature */
  readonly accounts: Table;
  readonly search: Locator;
  readonly invites: InvitesCard;
  readonly covers: CoversCard;
  readonly schoolHeading: Locator;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Керування' });
    this.accounts = new Table(page.getByRole('table'));
    this.search = page.getByRole('searchbox', { name: 'Пошук акаунта' });
    this.invites = new InvitesCard(page.getByRole('region', { name: 'Запрошення' }));
    this.covers = new CoversCard(page.getByRole('region', { name: 'Обкладинки викладачів' }));
    this.schoolHeading = page.getByRole('heading', { name: 'Системні налаштування школи' });
  }

  section(name: AdminSection): Locator {
    return this.page.getByRole('tab', { name });
  }

  async openSection(name: AdminSection): Promise<void> {
    await this.section(name).click();
  }

  featureSwitch(email: string, feature: Feature): Locator {
    return this.accounts.rowWith(email).getByRole('switch', { name: new RegExp(`^${feature}`) });
  }
}
