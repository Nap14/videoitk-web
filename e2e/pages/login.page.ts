import type { Locator, Page } from '@playwright/test';
import type { Credentials } from '../api/auth.controller';

/** The sign-in form (shown to anyone who is not signed in). */
export class LoginPage {
  readonly email: Locator;
  readonly password: Locator;
  readonly submit: Locator;
  readonly error: Locator;

  constructor(readonly page: Page) {
    this.email = page.getByLabel(/Email/);
    this.password = page.getByLabel('Пароль');
    this.submit = page.getByRole('button', { name: 'Увійти в кабінет' });
    this.error = page.getByText('Невірна пошта або пароль');
  }

  async signIn({ email, password }: Credentials): Promise<void> {
    await this.email.fill(email);
    await this.password.fill(password);
    await this.submit.click();
  }
}
