import type { APIResponse } from '@playwright/test';
import { BaseController } from './base.controller';

/** /api/admin: superadmin-only endpoints. */
export class AdminController extends BaseController {
  stats(): Promise<APIResponse> {
    return this.send('GET', '/api/admin/stats');
  }
}
