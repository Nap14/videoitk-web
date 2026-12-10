import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base.page';
import { Table } from './components/table.component';
import { UploadRow } from './components/upload-row.component';

/** «Завантаження»: choose a Zoom folder, match videos to lessons, upload. */
export class UploadPage extends BasePage {
  readonly heading: Locator;
  readonly folderInput: Locator;
  readonly matches: Table;
  /** «Запустити (N)»: uploads the selected rows */
  readonly runButton: Locator;
  /** Shown instead of uploading in preview mode */
  readonly previewNotice: Locator;

  constructor(page: Page) {
    super(page);
    // the hidden fallback input: Chromium's folder picker dialog can't be driven by tests
    this.folderInput = page.getByLabel('Папка Zoom');
    this.heading = page.getByRole('heading', { name: 'Автоматизація завантаження записів' });
    this.matches = new Table(page.getByRole('table'));
    this.runButton = page.getByRole('button', { name: /^Запустити/ });
    this.previewNotice = page.getByText('У режимі перегляду відео не завантажуються');
  }

  async selectZoomFolder(path: string): Promise<void> {
    await this.folderInput.setInputFiles(path);
  }

  row(videoFileName: string): UploadRow {
    return new UploadRow(this.matches.rowWith(videoFileName));
  }

  logEntry(text: string | RegExp): Locator {
    return this.page.getByText(text);
  }
}
