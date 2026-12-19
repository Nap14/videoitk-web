import { test as base, expect } from '@playwright/test';
import { ApiApp } from '../api/api-app';
import { SEED_SUPERADMIN } from '../config/env';
import { App } from '../pages/app';
import { newTeacher } from './factories';
import { ApiTraffic } from './preview';
import { LmsLessonsMock } from './lms-lessons-mock';
import { ProblemsMock } from './problems-mock';
import { YoutubeMock } from './youtube-mock';
import { ZoomFolders } from './zoom-folder';

export interface TestTeacher {
  email: string;
  name: string;
  password: string;
  api: ApiApp;
}

interface Fixtures {
  /** The web app in this test's browser tab (not signed in). */
  app: App;
  /** API as the seeded superadmin (invites, statistics). */
  superadmin: ApiApp;
  /** A brand-new teacher registered through an invite, only for this test. */
  teacher: TestTeacher;
  /** The app signed in as `teacher`, on «Завантаження». */
  asTeacher: App;
  /** The app signed in as a new admin (not the superadmin), on «Завантаження». */
  asAdmin: App;
  /** The app signed in as the seeded superadmin, on «Завантаження». */
  asSuperadmin: App;
  zoomFolders: ZoomFolders;
  youtube: YoutubeMock;
  /** A video in «Історія» whose LMS lesson was not found by date, and the course lessons to pick from. */
  lmsLessons: LmsLessonsMock;
  /** What «Керування» → «Помилки» gets from the server. */
  uploadProblems: ProblemsMock;
  /** A fresh preview link for this test (revoked afterwards). */
  previewLink: { id: number; token: string };
  /** The app opened through `previewLink`: the demo, no sign-in, on «Завантаження». */
  inPreview: App;
  /** Every request from the page that reached the VideoITK API. */
  apiTraffic: ApiTraffic;
}

export const test = base.extend<Fixtures>({
  app: async ({ page }, use) => use(new App(page)),

  superadmin: async ({ request }, use) => {
    await use(await ApiApp.signIn(request, SEED_SUPERADMIN));
  },

  teacher: async ({ request, superadmin }, use, testInfo) => {
    const data = newTeacher(testInfo);
    const invite = await superadmin.auth.createInvite(data.email);
    await use({ ...data, api: await ApiApp.register(request, invite, data) });
  },

  asTeacher: async ({ app, teacher }, use) => {
    await app.useToken(teacher.api.token);
    await app.openSignedIn();
    await use(app);
  },

  asAdmin: async ({ app, request, superadmin }, use, testInfo) => {
    const data = newTeacher(testInfo);
    const invite = await superadmin.auth.createInvite(data.email, 'admin');
    await app.useToken((await ApiApp.register(request, invite, data)).token);
    await app.openSignedIn();
    await use(app);
  },

  asSuperadmin: async ({ app, superadmin }, use) => {
    await app.useToken(superadmin.token);
    await app.openSignedIn();
    await use(app);
  },

  apiTraffic: async ({ page }, use) => use(new ApiTraffic(page)),

  previewLink: async ({ superadmin }, use) => {
    const link = await superadmin.auth.createPreviewLink();
    await use(link);
    await superadmin.auth.revokeInvite(link.id).catch(() => undefined); // a test may have revoked it already
  },

  inPreview: async ({ app, previewLink }, use) => {
    await app.openPreview(previewLink.token);
    await app.upload.waitUntilLoaded();
    await use(app);
  },

  zoomFolders: async ({}, use) => {
    const folders = new ZoomFolders();
    await use(folders);
    folders.cleanup();
  },

  uploadProblems: async ({ page }, use) => use(new ProblemsMock(page)),

  lmsLessons: async ({ page }, use) => {
    const mock = new LmsLessonsMock(page);
    await mock.install();
    await use(mock);
  },

  youtube: async ({ page }, use) => {
    const mock = new YoutubeMock(page);
    await mock.install();
    await use(mock);
    mock.release(); // never leave a held route behind
  },
});

export { expect };
