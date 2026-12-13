import type { Locator, Page } from '@playwright/test';
import { AdminPage } from './admin.page';
import { NavBar } from './components/nav-bar.component';
import { PreviewBanner } from './components/preview-banner.component';
import { HistoryPage } from './history.page';
import { LoginPage } from './login.page';
import { SchedulePage } from './schedule.page';
import { SettingsPage } from './settings.page';
import { StatsPage } from './stats.page';
import { ThumbnailsPage } from './thumbnails.page';
import { UploadPage } from './upload.page';

/** The whole web app in one browser tab: every page object, plus navigation between them. */
export class App {
  readonly nav: NavBar;
  readonly login: LoginPage;
  readonly upload: UploadPage;
  readonly history: HistoryPage;
  readonly admin: AdminPage;
  readonly stats: StatsPage;
  readonly schedule: SchedulePage;
  readonly thumbnails: ThumbnailsPage;
  readonly settings: SettingsPage;
  readonly previewBanner: PreviewBanner;
  /** Round LMS token indicator in the header; its name is "<label> — <message>". */
  readonly lmsIndicator: Locator;
  /** Message above the login form (e.g. a preview link that no longer works). */
  readonly loginNotice: Locator;

  constructor(readonly page: Page) {
    this.nav = new NavBar(page);
    this.login = new LoginPage(page);
    this.upload = new UploadPage(page);
    this.history = new HistoryPage(page);
    this.admin = new AdminPage(page);
    this.stats = new StatsPage(page);
    this.schedule = new SchedulePage(page);
    this.thumbnails = new ThumbnailsPage(page);
    this.settings = new SettingsPage(page);
    this.previewBanner = new PreviewBanner(page);
    this.lmsIndicator = page.getByRole('button', { name: /^LMS:/ });
    this.loginNotice = page.getByRole('alert');
  }

  /** Opens a preview link; lands in the demo on «Завантаження» (no sign-in). */
  async openPreview(token: string): Promise<void> {
    await this.page.goto(`/?preview=${encodeURIComponent(token)}`);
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

  async goToSchedule(): Promise<SchedulePage> {
    await this.nav.open('Розклад');
    await this.schedule.waitUntilLoaded();
    return this.schedule;
  }

  async goToThumbnails(): Promise<ThumbnailsPage> {
    await this.nav.open('Обкладинки');
    await this.thumbnails.waitUntilLoaded();
    return this.thumbnails;
  }

  async goToSettings(): Promise<SettingsPage> {
    await this.nav.open('Налаштування');
    await this.settings.waitUntilLoaded();
    return this.settings;
  }

  async goToAdmin(): Promise<AdminPage> {
    await this.nav.open('Керування');
    await this.admin.waitUntilLoaded();
    return this.admin;
  }

  async goToStats(): Promise<StatsPage> {
    await (await this.goToAdmin()).openSection('Статистика');
    await this.stats.waitUntilLoaded();
    return this.stats;
  }
}
