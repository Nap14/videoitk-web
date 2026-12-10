import { TIMEZONE } from '../config/env';
import { BaseController } from './base.controller';

export type Weekday = 'Monday' | 'Tuesday' | 'Wednesday' | 'Thursday' | 'Friday' | 'Saturday' | 'Sunday';

export interface SlotInput {
  day_of_week: Weekday;
  start_time: string; // HH:MM, school time
  course_name: string;
  duration_minutes?: number;
  lms_course_id?: string;
}

/** /api/schedule: the teacher's weekly lessons. */
export class ScheduleController extends BaseController {
  async createSlot(slot: SlotInput): Promise<{ id: number; course_name: string }> {
    return (await this.json<{ slot: { id: number; course_name: string } }>('POST', '/api/schedule', {
      input_timezone: TIMEZONE,
      ...slot,
    })).slot;
  }
}
