import { BaseController } from './base.controller';

/** /api/lms: SendPulse token and school LMS settings. */
export class LmsController extends BaseController {
  /** School setting (admin): the SendPulse page opened for a fresh token; "" = default login page. */
  async setTokenPage(url: string): Promise<{ lms_token_page_url: string; custom: boolean }> {
    return this.json('PUT', '/api/lms/token-page', { url });
  }
}
