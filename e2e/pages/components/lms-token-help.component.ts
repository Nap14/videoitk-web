import type { Locator } from '@playwright/test';

/** «Отримати токен із SendPulse» + the "Токен → VideoITK" bookmark (Settings card and the LMS modal). */
export class LmsTokenHelp {
  readonly getTokenButton: Locator;
  readonly instructionsToggle: Locator;
  readonly bookmark: Locator;

  constructor(readonly root: Locator) {
    this.getTokenButton = root.getByRole('button', { name: 'Отримати токен із SendPulse' });
    this.instructionsToggle = root.getByRole('button', { name: /Оновлювати токен в один клік/ });
    this.bookmark = root.getByRole('link', { name: 'Токен → VideoITK' });
  }

  /** JavaScript of the bookmark, as the browser would run it from the bookmarks bar. */
  async bookmarkletCode(): Promise<string> {
    if (!(await this.bookmark.isVisible())) await this.instructionsToggle.click();
    const href = (await this.bookmark.getAttribute('href')) ?? '';
    return decodeURIComponent(href.replace(/^javascript:/, ''));
  }
}
