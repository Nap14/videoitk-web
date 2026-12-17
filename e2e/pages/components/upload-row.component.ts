import type { Locator } from '@playwright/test';

/** One video in the «Завантаження» match table. */
export class UploadRow {
  readonly courseSelect: Locator;
  readonly manualCourseInput: Locator;
  readonly uploadButton: Locator;
  readonly backToListButton: Locator;
  /** Opened by «Що робити?» next to an error */
  readonly errorHelp: Locator;

  constructor(readonly root: Locator) {
    this.courseSelect = root.getByRole('combobox', { name: 'Курс', exact: true });
    this.manualCourseInput = root.getByRole('textbox', { name: 'Назва курсу' });
    this.uploadButton = root.getByRole('button', { name: 'Завантажити', exact: true });
    this.errorHelp = root.getByRole('status');
    this.backToListButton = root.getByRole('button', { name: 'Список' });
  }

  /** The dropdown entry of a course that is not in the schedule. */
  notInScheduleOption(course: string): Locator {
    return this.courseSelect.getByRole('option', { name: `${course} (не з розкладу)` });
  }

  async chooseCourse(course: string): Promise<void> {
    await this.courseSelect.selectOption(course);
  }

  async typeCourseManually(course: string): Promise<void> {
    await this.courseSelect.selectOption('__MANUAL__');
    await this.manualCourseInput.fill(course);
  }

  async backToCourseList(): Promise<void> {
    await this.backToListButton.click();
  }

  async openErrorHelp(): Promise<void> {
    await this.root.getByRole('button', { name: 'Що робити?' }).click();
  }

  async startUpload(): Promise<void> {
    await this.uploadButton.click();
  }
}
