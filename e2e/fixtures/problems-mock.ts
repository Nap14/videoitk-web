import type { Page } from '@playwright/test';

/** Stands in for /api/admin/problems: a real failed upload needs YouTube and SendPulse, which tests don't reach. */
export class ProblemsMock {
  private problems: object[] = [];
  private resolved = false;
  private installed = false;

  constructor(private readonly page: Page) {}

  async show(problem: { teacher: string; details: string; guide?: { id: number; title: string; phrases: string[]; steps: string[] } }): Promise<void> {
    this.problems = [
      {
        id: 1, kind: 'lms', course: 'Python', lesson_date: '16.12.2026 18:00', lesson_name: '16.12.26 Цикли',
        youtube_url: 'https://youtu.be/AAAAAAAAAAA', happened_at: '2026-12-16T17:50:00+00:00',
        guide: null, ...problem,
      },
    ];
    if (this.installed) return;
    this.installed = true;
    await this.page.route('**/api/admin/problems', (route) =>
      route.fulfill({ json: { days: 14, problems: this.resolved ? [] : this.problems } })
    );
    await this.page.route('**/api/admin/problems/*/resolved', async (route) => {
      this.resolved = route.request().postDataJSON().resolved;
      await route.fulfill({ json: { id: 1, resolved: this.resolved } });
    });
  }

  clear(): void {
    this.problems = [];
  }
}
