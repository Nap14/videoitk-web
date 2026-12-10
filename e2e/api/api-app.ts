import type { APIRequestContext } from '@playwright/test';
import { AdminController } from './admin.controller';
import { AuthController, type Credentials, type NewUser } from './auth.controller';
import { LmsController } from './lms.controller';
import { ScheduleController } from './schedule.controller';

/**
 * The whole API as one user sees it: one controller per service, sharing the user's token.
 * Used for preparing test data, never for the behaviour under test.
 */
export class ApiApp {
  readonly auth: AuthController;
  readonly schedule: ScheduleController;
  readonly admin: AdminController;
  readonly lms: LmsController;

  private constructor(
    request: APIRequestContext,
    readonly token: string
  ) {
    this.auth = new AuthController(request, token);
    this.schedule = new ScheduleController(request, token);
    this.admin = new AdminController(request, token);
    this.lms = new LmsController(request, token);
  }

  static async signIn(request: APIRequestContext, creds: Credentials): Promise<ApiApp> {
    return new ApiApp(request, await new AuthController(request, null).login(creds));
  }

  static async register(request: APIRequestContext, inviteToken: string, user: NewUser): Promise<ApiApp> {
    return new ApiApp(request, await new AuthController(request, null).register(inviteToken, user));
  }
}
