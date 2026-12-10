import { SENDPULSE_URL, FakeSendPulse } from '../../fixtures/fake-sendpulse';
import { expect, test } from '../../fixtures';

test.describe('Токен SendPulse: туди й назад', () => {
  test('the token comes back from SendPulse into the same tab, without copying @smoke', async ({
    asTeacher, sendPulse, page,
  }) => {
    const settings = await asTeacher.goToSettings();
    const code = await settings.lmsTokenHelp.bookmarkletCode();
    await asTeacher.markDocument();

    const [sendPulseTab] = await Promise.all([
      page.waitForEvent('popup'),
      settings.lmsTokenHelp.getTokenButton.click(),
    ]);
    await expect(sendPulseTab).toHaveURL(SENDPULSE_URL);

    const tabClosed = sendPulseTab.waitForEvent('close');
    await sendPulse.useBookmarklet(sendPulseTab, code, FakeSendPulse.token());

    await expect(asTeacher.tokenDialog.root).toBeVisible();
    await expect(asTeacher.tokenDialog.validUntil).toBeVisible();
    await tabClosed; // the SendPulse tab closes itself once VideoITK confirmed
    expect(await asTeacher.isSameDocument()).toBe(true); // no reload: the teacher stays where they were
    await asTeacher.tokenDialog.cancel(); // confirming would check the token with the real SendPulse
  });

  test('the bookmark clicked on VideoITK opens SendPulse', async ({ asTeacher, sendPulse, page }) => {
    const code = await (await asTeacher.goToSettings()).lmsTokenHelp.bookmarkletCode();

    const [sendPulseTab] = await Promise.all([page.waitForEvent('popup'), page.evaluate(code)]);

    await expect(sendPulseTab).toHaveURL(SENDPULSE_URL);
    expect(sendPulse).toBeTruthy();
  });

  test('an admin sets the SendPulse page the button opens', async ({ asSuperadmin, sendPulse, setSchoolTokenPage, page }) => {
    const customPage = 'https://login.sendpulse.com/education/e2e-school';
    await setSchoolTokenPage(''); // registers the cleanup: the default comes back after the test
    const settings = await asSuperadmin.goToSettings();

    await settings.setTokenPage('https://evil.example.com/');
    await expect(settings.message(/Потрібна адреса SendPulse/)).toBeVisible();

    await settings.setTokenPage(customPage);
    await expect(settings.message('Збережено ✓')).toBeVisible();

    const [sendPulseTab] = await Promise.all([page.waitForEvent('popup'), settings.lmsTokenHelp.getTokenButton.click()]);
    await expect(sendPulseTab).toHaveURL(customPage);
    expect(sendPulse).toBeTruthy();
  });
});
