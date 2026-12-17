import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';
import { CoversCard } from './components/covers-card.component';
import { GuidesCard } from './components/guides-card.component';
import { InvitesCard } from './components/invites-card.component';
import { Table } from './components/table.component';

export type AdminSection = 'Доступи' | 'Помилки' | 'Статистика' | 'Запрошення' | 'Обкладинки' | 'Школа';
export type Feature = 'Google Calendar' | 'Журнал оцінок' | 'Авторозставляння';

/** «Керування» (admins): invites and school settings; features per account, upload problems and statistics for the superadmin. */
export class AdminPage extends BasePage {
  readonly heading: Locator;
  /** «Доступи»: one row per account, one switch per feature */
  readonly accounts: Table;
  readonly search: Locator;
  readonly invites: InvitesCard;
  readonly covers: CoversCard;
  readonly problems: Locator;
  readonly guides: GuidesCard;
  readonly schoolHeading: Locator;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Керування' });
    this.accounts = new Table(page.getByRole('table'));
    this.search = page.getByRole('searchbox', { name: 'Пошук акаунта' });
    this.invites = new InvitesCard(page.getByRole('region', { name: 'Запрошення' }));
    this.covers = new CoversCard(page.getByRole('region', { name: 'Обкладинки викладачів' }));
    this.problems = page.getByRole('region', { name: 'Помилки завантажень' });
    this.guides = new GuidesCard(page.getByRole('region', { name: 'Інструкції для викладачів' }));
    this.schoolHeading = page.getByRole('heading', { name: 'Системні налаштування школи' });
  }

  section(name: AdminSection): Locator {
    return this.page.getByRole('tab', { name });
  }

  async openSection(name: AdminSection): Promise<void> {
    await this.section(name).click();
  }

  async reloadProblems(): Promise<void> {
    await this.problems.getByRole('button', { name: 'Оновити' }).click();
  }

  async markProblemSolved(): Promise<void> {
    await this.problems.getByRole('button', { name: 'Вирішено' }).click();
  }

  async takeBackSolvedProblem(): Promise<void> {
    await this.problems.getByRole('button', { name: 'Повернути' }).click();
  }

  /** «Написати» next to a problem that has no guide yet. */
  async writeGuideForProblem(): Promise<void> {
    await this.problems.getByRole('button', { name: 'Інструкції ще немає. Написати' }).click();
  }

  featureSwitch(email: string, feature: Feature): Locator {
    return this.accounts.rowWith(email).getByRole('switch', { name: new RegExp(`^${feature}`) });
  }
}
