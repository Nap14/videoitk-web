import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';
import { InvitesCard } from './components/invites-card.component';

/** «Налаштування»: profile, SendPulse token, YouTube, calendar; school settings and invites for admins. */
export class SettingsPage extends BasePage {
  readonly heading: Locator;
  readonly invites: InvitesCard;

  constructor(page: Page) {
    super(page);
    this.heading = page.getByRole('heading', { name: 'Профіль викладача' });
    this.invites = new InvitesCard(page.getByRole('region', { name: 'Запрошення' }));
  }
}
