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
  /** Opened per account by the superadmin in «Керування». */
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
  timezone: string;
  lms_school_id: string;
  lms_health: LmsHealth;
  youtube: YoutubeStatus;
  calendar: CalendarStatus;
  /** Absent in old cached responses. */
  gradebook?: GradebookStatus;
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

/** A cover as an admin sees it in «Керування» (GET /api/admin/covers) */
export interface SchoolCover {
  id: number;
  image_url: string;
  name: string;
  size_bytes: number;
  width: number;
  height: number;
  is_shared: boolean;
  owner_name: string;
  /** Names of the teachers who have it in the schedule or calendar titles, or uploaded a video with it lately */
  used_by: string[];
  /** The same number = exactly the same picture; null = no copies */
  copy_group: number | null;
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
  /** Google Sheets gradebook tab bound to this course ("" when not bound) */
  gradebook_sheet_tab?: string;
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
  max_uses: number;
  used_count: number;
}

// --- Gradebook (Google Sheets) ---

export interface GradebookStatus {
  /** Opened per account by the superadmin in «Керування». */
  feature_enabled: boolean;
  /** Bulk autofill is opened separately, and only together with the gradebook. */
  autofill_enabled: boolean;
  connected: boolean;
  has_client_secret?: boolean;
  spreadsheet_id?: string;
  spreadsheet_title?: string | null;
  spreadsheet_url?: string;
  account_email?: string | null;
  redirect_uri_hint?: string | null;
}

export interface GradebookTabOption {
  sheet_id: number;
  title: string;
  index: number;
  is_service: boolean;
}

export interface GradebookCourseBinding {
  course_name: string;
  sheet_tab: string;
  tab_exists: boolean;
  suggested_tab: string | null;
  suggestions: { title: string; score: number }[];
}

export interface GradebookTabsResponse {
  spreadsheet_id: string;
  spreadsheet_title: string;
  spreadsheet_url: string;
  tabs: GradebookTabOption[];
  courses: GradebookCourseBinding[];
}

export interface GradebookLessonColumn {
  class_col: number;
  extra_col: number | null;
  date_label: string;
  date_iso: string | null;
  topic: string;
}

export interface GradebookCell {
  attended: boolean;
  class_grade: number | null;
  /** A value that is not 1..5 (shown read-only) */
  class_raw: string;
  extra_grade: number | null;
  extra_raw: string;
}

export interface GradebookStudentRow {
  row_idx: number;
  number: string;
  name: string;
  total_score: string;
  average: number | null;
  /** by GradebookLessonColumn.class_col */
  cells: Record<string, GradebookCell>;
}

export interface GradebookDebt {
  course_name: string;
  sheet_tab: string;
  class_col: number;
  date_label: string;
  date_iso: string | null;
  kinds: ('missing_topic' | 'missing_grades' | 'unmarked')[];
  missing_grades: number;
  message: string;
}

export interface GradebookViewResponse {
  course_name: string;
  spreadsheet_id: string;
  spreadsheet_title: string;
  spreadsheet_url: string;
  tabs: GradebookTabOption[];
  suggested_tab: string | null;
  lms_course_id: string;
  has_slots: boolean;
  sheet_tab: string;
  tab_bound: boolean;
  tab: {
    title: string;
    sheet_id: number;
    green_hex: string;
    lessons: GradebookLessonColumn[];
    students: GradebookStudentRow[];
  } | null;
  focus_index?: number;
  /** ISO date -> topic found in SendPulse LMS (or saved upload records) */
  topic_suggestions?: Record<string, string>;
  ignored_dates?: string[];
  debts?: GradebookDebt[];
  today?: string;
}

export interface GradebookReminderSummary {
  total_debts: number;
  by_course: Record<string, number>;
  items: GradebookDebt[];
  error?: string;
}

/** One proposed change shown in the gradebook grid before saving (autofill now, video analysis later). */
export interface GradeCellProposal {
  row_idx: number;
  class_col: number;
  student_name: string;
  date_label: string;
  attended?: boolean;
  class_grade?: number;
  extra_grade?: number;
  source?: 'manual' | 'autofill' | 'video_ai';
  comment?: string | null;
}

export interface GradebookAutofillPreviewResponse {
  sheet_tab: string;
  cell_proposals: GradeCellProposal[];
  topic_proposals: { class_col: number; date_label: string; topic: string; source?: string }[];
}

/** Where to open the gradebook popup: a course and (optionally) a lesson date YYYY-MM-DD. */
export interface GradebookTarget {
  course_name: string;
  target_date?: string;
}

/** What to do about an error (edited in «Керування» → «Помилки»). */
export interface ErrorGuide {
  id: number;
  title: string;
  /** The guide fits an error whose text contains any of these */
  phrases: string[];
  steps: string[];
}
