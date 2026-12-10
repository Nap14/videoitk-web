import { expect, type Locator, type Page } from '@playwright/test';
import { NavBar } from './components/nav-bar.component';

/** A page of the signed-in app: has the navigation bar and a heading that marks it loaded. */
export abstract class BasePage {
  readonly nav: NavBar;
  abstract readonly heading: Locator;

  constructor(readonly page: Page) {
    this.nav = new NavBar(page);
  }

  async waitUntilLoaded(): Promise<void> {
    await expect(this.heading).toBeVisible();
  }
}
