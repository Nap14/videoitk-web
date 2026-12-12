import { demoSchedule, videoNameFor } from '../../fixtures/preview';
import { expect, test } from '../../fixtures';

test.describe('Режим перегляду', () => {
  test('a preview link opens the demo without signing in, and nothing reaches the server @smoke', async ({
    app, previewLink, apiTraffic,
  }) => {
    await app.openPreview(previewLink.token);

    await expect(app.previewBanner.root).toBeVisible();
    await app.upload.waitUntilLoaded();
    const [firstLesson] = await demoSchedule(app.page);
    await expect((await app.goToSchedule()).lesson(firstLesson.course_name)).toBeVisible();
    await app.goToThumbnails();
    await app.goToHistory();
    await app.goToSettings();

    // the only real request is the link check itself
    expect(apiTraffic.requests).toEqual([`GET /api/auth/invites/${previewLink.token}`]);
  });

  test('the LMS token state can be switched', async ({ inPreview }) => {
    await expect(inPreview.lmsIndicator).toHaveAccessibleName(/^LMS: активний/);

    await inPreview.previewBanner.setTokenState('Прострочений');
    await expect(inPreview.lmsIndicator).toHaveAccessibleName(/^LMS: токен стух/);

    await inPreview.previewBanner.setTokenState('Не додано');
    await expect(inPreview.lmsIndicator).toHaveAccessibleName(/^LMS: немає токена/);
  });

  test('videos from a Zoom folder are matched to the demo schedule but not uploaded', async ({
    inPreview, zoomFolders, apiTraffic,
  }) => {
    const [lesson] = await demoSchedule(inPreview.page);
    const video = videoNameFor(lesson.source_day_of_week, lesson.source_start_time);
    const before = apiTraffic.requests.length;

    await inPreview.upload.selectZoomFolder(zoomFolders.create([video]));

    await expect(inPreview.upload.row(video).courseSelect).toHaveValue(lesson.course_name);
    await expect(inPreview.upload.runButton).toBeDisabled();
    await expect(inPreview.upload.previewNotice).toBeVisible();
    expect(apiTraffic.requests.slice(before)).toEqual([]);
  });

  test('the token bookmark is only a look-alike: no real script to drag or copy', async ({ inPreview }) => {
    const settings = await inPreview.goToSettings();
    await settings.bookmarkletToggle.click();

    await expect(settings.bookmarklet).toBeVisible();
    await expect(settings.bookmarklet).not.toHaveAttribute('href', /.+/);
    await expect(settings.bookmarklet).toHaveAttribute('draggable', 'false');
    await expect(inPreview.page.getByRole('button', { name: 'скопіювати код закладки' })).toHaveCount(0);
  });

  test('a token in the address bar is ignored in preview', async ({ app, previewLink }) => {
    await app.page.goto(`/?preview=${previewLink.token}#lms_token=eyJhbGciOiJIUzI1NiJ9.e30.x`);
    await expect(app.previewBanner.root).toBeVisible();
    await app.upload.waitUntilLoaded();

    await expect(app.page.getByRole('heading', { name: 'Токен із SendPulse' })).toHaveCount(0);
    expect(new URL(app.page.url()).hash).toBe('');
  });

  test('leaving the demo shows the login page', async ({ inPreview }) => {
    await inPreview.previewBanner.exitButton.click();
    await expect(inPreview.login.submit).toBeVisible();
    await expect(inPreview.previewBanner.root).toHaveCount(0);
  });

  test('a revoked preview link no longer opens the demo', async ({ app, superadmin, previewLink }) => {
    await superadmin.auth.revokeInvite(previewLink.id);

    await app.openPreview(previewLink.token);

    await expect(app.loginNotice).toHaveText(/Посилання для перегляду недійсне/);
    await expect(app.login.submit).toBeVisible();
  });

  test('an admin creates a preview link in «Керування»', async ({ asSuperadmin }) => {
    const admin = await asSuperadmin.goToAdmin();
    await admin.openSection('Запрошення');
    const invites = admin.invites;

    await invites.type.selectOption({ label: 'Перегляд (без логіну)' });
    await expect(invites.email).toHaveCount(0); // not tied to an address
    const link = await invites.create('Перегляд (без логіну)');

    expect(new URL(link).searchParams.get('preview')).toBeTruthy();
  });
});
