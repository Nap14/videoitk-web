import type { Page } from '@playwright/test';
import { NavBar } from './components/nav-bar.component';
import { HistoryPage } from './history.page';
import { LoginPage } from './login.page';
import { StatsPage } from './stats.page';
import { UploadPage } from './upload.page';

/** The whole web app in one browser tab: every page object, plus navigation between them. */
export class App {
  readonly nav: NavBar;
  readonly login: LoginPage;
  readonly upload: UploadPage;
  readonly history: HistoryPage;
  readonly stats: StatsPage;

  constructor(readonly page: Page) {
    this.nav = new NavBar(page);
    this.login = new LoginPage(page);
    this.upload = new UploadPage(page);
    this.history = new HistoryPage(page);
    this.stats = new StatsPage(page);
  }

  /** Opens the app; signed in, it lands on «Завантаження». */
  async open(): Promise<void> {
    await this.page.goto('/');
  }

  async openSignedIn(): Promise<void> {
    await this.open();
    await this.upload.waitUntilLoaded();
  }

  /** Keeps a browser session signed in with an API token (the form itself is covered in auth.spec). */
  async useToken(token: string): Promise<void> {
    await this.page.addInitScript((t) => window.localStorage.setItem('videoitk_access_token', t), token);
  }

  async goToHistory(): Promise<HistoryPage> {
    await this.nav.open('Історія');
    await this.history.waitUntilLoaded();
    return this.history;
  }

  async goToUpload(): Promise<UploadPage> {
    await this.nav.open('Завантаження');
    await this.upload.waitUntilLoaded();
    return this.upload;
  }

  async goToStats(): Promise<StatsPage> {
    await this.nav.open('Статистика');
    await this.stats.waitUntilLoaded();
    return this.stats;
  }
}
