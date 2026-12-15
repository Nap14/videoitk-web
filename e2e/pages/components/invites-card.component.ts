import type { Locator } from '@playwright/test';

export type InviteType = 'Викладач' | 'Адміністратор' | 'Перегляд (без логіну)';

/** «Запрошення» card in «Керування»: create registration and preview links. */
export class InvitesCard {
  readonly type: Locator;
  readonly email: Locator;
  readonly people: Locator;
  readonly createButton: Locator;
  readonly newLink: Locator;

  constructor(readonly root: Locator) {
    this.type = root.getByLabel('Тип запрошення');
    this.email = root.getByLabel(/^Пошта/);
    this.people = root.getByLabel('Скільки людей');
    this.createButton = root.getByRole('button', { name: 'Створити посилання' });
    this.newLink = root.getByLabel('Нове посилання');
  }

  async create(type: InviteType): Promise<string> {
    await this.type.selectOption({ label: type });
    await this.createButton.click();
    return (await this.newLink.inputValue()).trim();
  }
}
