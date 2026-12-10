export type LmsIndicatorColor = 'green' | 'yellow' | 'red';

export interface LmsHealth {
  color: LmsIndicatorColor;
  status: string;
  label: string;
  message: string;
  school_id: string;
  expires_at: string | null;
  seconds_remaining: number | null;
  has_token: boolean;
}

export interface YoutubeStatus {
  connected: boolean;
  source: 'personal' | 'shared' | 'none';
  has_client_secret: boolean;
  channel_title: string | null;
}

export interface CalendarStatus {
  /** Feature flag: Google Calendar sync is visible only to the superadmin for now. */
  feature_enabled: boolean;
  connected: boolean;
  has_client_secret: boolean;
  has_gemini_key: boolean;
  school_admin_email: string;
  sync_enabled: boolean;
  calendar_id: string;
  calendar_name: string | null;
  account_email: string | null;
  redirect_uri_hint?: string | null;
  youtube_redirect_uri_hint?: string | null;
}

export interface GoogleCalendarOption {
  id: string;
  summary: string;
  primary: boolean;
  recommended: boolean;
  background_color: string;
  access_role: string;
}

export interface LmsCourseOption {
  id: string;
  name: string;
  status?: string;
}

export interface CalendarSyncPreviewItem {
  event_id: string;
  series_id: string;
  is_recurring: boolean;
  raw_title: string;
  alias_key: string;
  creator_email: string;
  event_date: string;
  day_of_week: string;
  start_time: string;
  school_day_of_week: string;
  school_start_time: string;
  duration_minutes: number;
  is_ignored: boolean;
  course_name: string;
  lms_course_id: string;
  lms_course_name: string | null;
  thumbnail_id: number | null;
  color: string;
  match_method: 'alias' | 'existing_slot' | 'ai' | 'heuristic';
  action: 'create' | 'update' | 'replace' | 'skip' | 'moved_once';
  existing_slot_id: number | null;
  conflict_course_name: string | null;
  /** Applying would change nothing (identical slot already exists / saved as ignored). Hidden by default. */
  unchanged: boolean;
  /** One-off moved occurrence of a recurring lesson: never added to the weekly grid. */
  is_moved_once: boolean;
  original_school_day_of_week: string;
  original_school_start_time: string;
}

export interface CalendarSyncPreviewResponse {
  calendar_id: string;
  calendar_name: string;
  week_start: string;
  week_end: string;
  timezone: string;
  school_timezone: string;
  ai_available: boolean;
  ai_used: boolean;
  lms_courses: LmsCourseOption[];
  lms_warning: string | null;
  items: CalendarSyncPreviewItem[];
  /** Synced slots whose Google Calendar series has ended (deleted / cancelled / no more occurrences). */
  removed_slots: CalendarRemovedSlot[];
}

export interface CalendarRemovedSlot {
  slot_id: number;
  course_name: string;
  school_day_of_week: string;
  school_start_time: string;
  duration_minutes: number;
  reason: string;
}

export interface CourseAliasItem {
  id: number;
  alias_key: string;
  raw_title: string;
  external_series_id: string | null;
  is_ignored: boolean;
  course_name: string;
  lms_course_id: string;
  thumbnail_id: number | null;
  thumbnail_name: string | null;
  color: string;
  updated_at: string | null;
}

export interface UserProfile {
  id: number;
  email: string;
  name: string;
  role: string;
  is_admin: boolean;
  is_superadmin: boolean;
  /** SendPulse page opened for a fresh LMS token (school setting, admin-editable) */
  lms_token_page_url: string;
  timezone: string;
  lms_school_id: string;
  lms_health: LmsHealth;
  youtube: YoutubeStatus;
  calendar: CalendarStatus;
  created_at: string | null;
}

export interface ThumbnailItem {
  id: number;
  /** Short-lived signed link for <img src> (does not contain the session token) */
  image_url: string;
  name: string;
  mime_type: string;
  size_bytes: number;
  width: number;
  height: number;
  was_compressed: boolean;
  is_shared: boolean;
  is_owner: boolean;
  owner_name: string;
  created_at: string | null;
}

export interface ScheduleSlotItem {
  id: number;
  /** Day/time in the requested (teacher's current) timezone, for the current week */
  day_of_week: string;
  start_time: string;
  /** Canonical lesson time in school timezone (e.g. Europe/Kyiv) */
  source_day_of_week: string;
  source_start_time: string;
  source_timezone: string;
  duration_minutes: number;
  course_name: string;
  lms_course_id: string;
  thumbnail_id: number | null;
  thumbnail_name: string | null;
  color: string;
}

export interface CourseOption {
  course_name: string;
  lms_course_id: string;
  thumbnail_id: number | null;
  color: string;
}

export interface PreviewItem {
  folder_name: string;
  mp4_filename: string;
  size_bytes: number;
  recording_dt_iso: string;
  lesson_date_str: string;
  timezone_used: string;
  matched_slot_id: number | null;
  course_name: string;
  part_suffix: string;
  youtube_title: string;
  lms_course_id: string;
  thumbnail_id: number | null;
  status: 'ready' | 'unmatched' | 'already_uploaded' | 'no_video';
  already_youtube_url: string | null;
  lms_status: string | null;
  lms_details: string | null;
  record_id: number | null;
  match_source?: 'calendar_rescheduled' | 'calendar' | 'schedule' | 'filename' | null;
  calendar_event_title?: string | null;
  /** Lesson date (YYYY-MM-DD, school time) and its weekday, "" when unknown */
  lesson_date_iso?: string;
  lesson_day_of_week?: string;
  /** false when the name had only a date ("07.12.26 Blender Pro3.mp4") */
  has_time?: boolean;
  /** Course words found in the folder / file name, e.g. "Blender Pro3" */
  course_hint?: string;
  /** For an unmatched row: course built from the file name, applied with one click */
  suggested_course?: SuggestedCourse | null;
}

export interface SuggestedCourse {
  course_name: string;
  lms_course_id: string;
  thumbnail_id: number | null;
  color: string;
}

export interface UploadRecordItem {
  id: number;
  folder_name: string;
  recording_dt_iso: string;
  lesson_date_str: string;
  timezone_used: string;
  course_name: string;
  part_suffix: string;
  lms_course_id: string;
  thumbnail_id: number | null;
  youtube_video_id: string | null;
  youtube_url: string | null;
  youtube_status: string;
  youtube_details: string;
  lms_lesson_name: string | null;
  lms_status: string;
  lms_details: string;
  created_at: string | null;
}

export interface InviteItem {
  id: number;
  email: string | null;
  role: string;
  status: 'active' | 'used' | 'expired' | 'revoked';
  created_at: string | null;
  expires_at: string | null;
  used_at: string | null;
  used_by_user_id: number | null;
}
