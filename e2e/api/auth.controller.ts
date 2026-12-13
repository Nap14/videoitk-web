import { TIMEZONE } from '../config/env';
import { BaseController } from './base.controller';

export interface Credentials {
  email: string;
  password: string;
}

export interface NewUser extends Credentials {
  name: string;
}

/** /api/auth: sign-in, registration by invite, invites. */
export class AuthController extends BaseController {
  async login(creds: Credentials): Promise<string> {
    return (await this.json<{ access_token: string }>('POST', '/api/auth/login', creds)).access_token;
  }

  async register(inviteToken: string, user: NewUser): Promise<string> {
    const res = await this.json<{ access_token: string }>('POST', '/api/auth/register', {
      ...user,
      timezone: TIMEZONE,
      invite_token: inviteToken,
    });
    return res.access_token;
  }

  /** Preview link (reusable, opens the demo without an account). */
  async createPreviewLink(): Promise<{ id: number; token: string }> {
    const res = await this.json<{ token: string; invite: { id: number } }>('POST', '/api/auth/invites', { role: 'preview' });
    return { id: res.invite.id, token: res.token };
  }

  async revokeInvite(id: number): Promise<void> {
    await this.json('DELETE', `/api/auth/invites/${id}`);
  }

  /** Single-use invite (admin/superadmin). Returns the raw token. */
  async createInvite(email: string, role: 'teacher' | 'admin' = 'teacher'): Promise<string> {
    return (await this.json<{ token: string }>('POST', '/api/auth/invites', { email, role })).token;
  }
}
