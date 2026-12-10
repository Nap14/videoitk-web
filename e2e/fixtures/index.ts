import { test as base, expect } from '@playwright/test';
import { ApiApp } from '../api/api-app';
import { SEED_SUPERADMIN } from '../config/env';
import { App } from '../pages/app';
import { FakeSendPulse } from './fake-sendpulse';
import { newTeacher } from './factories';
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
  /** The app signed in as the seeded superadmin, on «Завантаження». */
  asSuperadmin: App;
  zoomFolders: ZoomFolders;
  youtube: YoutubeMock;
  /** SendPulse stub for every SendPulse page in this browser context. */
  sendPulse: FakeSendPulse;
  /**
   * Changes the school's SendPulse token page for this test and puts the default back afterwards.
   * School settings are shared by all tests: others must not rely on the exact value.
   */
  setSchoolTokenPage: (url: string) => Promise<void>;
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

  asSuperadmin: async ({ app, superadmin }, use) => {
    await app.useToken(superadmin.token);
    await app.openSignedIn();
    await use(app);
  },

  zoomFolders: async ({}, use) => {
    const folders = new ZoomFolders();
    await use(folders);
    folders.cleanup();
  },

  sendPulse: async ({ context }, use) => {
    const fake = new FakeSendPulse(context);
    await fake.install();
    await use(fake);
  },

  setSchoolTokenPage: async ({ superadmin }, use) => {
    let changed = false;
    await use(async (url) => {
      changed = true;
      await superadmin.lms.setTokenPage(url);
    });
    if (changed) await superadmin.lms.setTokenPage('');
  },

  youtube: async ({ page }, use) => {
    const mock = new YoutubeMock(page);
    await mock.install();
    await use(mock);
    mock.release(); // never leave a held route behind
  },
});

export { expect };
