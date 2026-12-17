import type { APIResponse } from '@playwright/test';
import { BaseController } from './base.controller';

/** /api/admin: superadmin-only endpoints. */
export class AdminController extends BaseController {
  stats(): Promise<APIResponse> {
    return this.send('GET', '/api/admin/stats');
  }

  problems(): Promise<APIResponse> {
    return this.send('GET', '/api/admin/problems');
  }

  storage(): Promise<APIResponse> {
    return this.send('GET', '/api/admin/storage');
  }

  deleteCovers(ids: number[]): Promise<APIResponse> {
    return this.send('POST', '/api/admin/covers/delete', { ids });
  }

  setFeature(userId: number, feature: string, enabled: boolean): Promise<APIResponse> {
    return this.send('PUT', `/api/admin/users/${userId}/features/${feature}`, { enabled });
  }
}
