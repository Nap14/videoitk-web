/**
 * Simplified copy of the backend's folder → lesson matching (schedule_matcher.preview_scanned_folders)
 * for the demo: Zoom folder names, "07.12.26 Blender.mp4"-style names, lesson window -5 min … end +5 min,
 * course words in the name for date-only files, parts "Ч1/Ч2" of one lesson.
 */
import type { PreviewItem } from '../types';
import { COLORS, SCHOOL_TZ, type DemoState } from './demoData';
import { dayOf, dmy, hhmm, isoDate, wallClock, zonedToInstant } from './tz';

export interface ScannedFolder {
  folder_name: string;
  mp4_filename: string;
  size_bytes: number;
  marker_video_id?: string | null;
}

interface Parsed {
  at: Date | null; // exact start
  date: { y: number; m: number; d: number } | null; // date only
  hint: string;
}

const VIDEO_EXT = /\.(mp4|m4v|mov|mkv|webm)$/i;
const ZOOM = /^(\d{4})-(\d{2})-(\d{2})\s+(\d{2})[.:-](\d{2})[.:-](\d{2})/;
const DMY = /^(\d{1,2})[.\-_/](\d{1,2})[.\-_/](\d{4}|\d{2})(?!\d)(?:[\s_]*(\d{1,2})[.:-](\d{2})(?:[.:-](\d{2}))?(?=[\s_]|$))?/;
const YMD = /^(\d{4})-(\d{2})-(\d{2})(?!\d)(?:[\s_]*(\d{1,2})[.:-](\d{2})(?:[.:-](\d{2}))?(?=[\s_]|$))?/;

function cleanHint(rest: string): string {
  let hint = rest.replace(/[\s_]+/g, ' ').trim().replace(/^[\s\-_.,]+|[\s\-_.,]+$/g, '');
  hint = hint.replace(/[\s\-_]*(\(\d{1,2}\)|(ч|част(ина)?|part|pt)\.?\s*\d{1,2})$/i, '').trim();
  const low = hint.toLowerCase();
  if (!hint || /zoom|meeting|конференц|зустріч|personal room/.test(low) || /^(video|audio|gmt)?[\d_ ]*$/.test(low)) return '';
  return hint.slice(0, 120);
}

function parseName(name: string, tz: string): Parsed {
  const base = name.trim().replace(/[/\\]+$/, '').split(/[/\\]/).pop()!.replace(VIDEO_EXT, '');
  const z = ZOOM.exec(base);
  if (z) {
    const at = zonedToInstant(+z[1], +z[2], +z[3], +z[4], +z[5], tz);
    return { at, date: null, hint: cleanHint(base.slice(z[0].length)) };
  }
  let m = DMY.exec(base);
  let y: number, mo: number, d: number;
  if (m) {
    d = +m[1]; mo = +m[2]; y = +m[3];
    if (y < 100) y += 2000;
  } else {
    m = YMD.exec(base);
    if (!m) return { at: null, date: null, hint: '' };
    y = +m[1]; mo = +m[2]; d = +m[3];
  }
  const check = new Date(Date.UTC(y, mo - 1, d));
  if (check.getUTCMonth() !== mo - 1 || y < 2020 || y > 2100) return { at: null, date: null, hint: '' };
  const hint = cleanHint(base.slice(m[0].length));
  if (m[4] !== undefined && +m[4] <= 23 && +m[5] <= 59) {
    return { at: zonedToInstant(y, mo, d, +m[4], +m[5], tz), date: null, hint };
  }
  return { at: null, date: { y, m: mo, d }, hint };
}

const tokens = (s: string) => s.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean);
function hintMatches(hint: string, course: string): boolean {
  const h = tokens(hint);
  const c = new Set(tokens(course));
  return h.length > 0 && h.every((t) => c.has(t));
}

export function matchFolders(state: DemoState, folders: ScannedFolder[], recordingTz: string): PreviewItem[] {
  const entries = folders.map((f) => {
    let p = parseName(f.folder_name, recordingTz);
    if (!p.at && !p.date && f.mp4_filename) p = parseName(f.mp4_filename, recordingTz);
    let slot = null as DemoState['slots'][number] | null;
    let lessonDate: { y: number; m: number; d: number } | null = null;
    let lessonTime = '';

    if (p.at) {
      const w = wallClock(p.at, SCHOOL_TZ);
      lessonDate = { y: w.y, m: w.m, d: w.d };
      const day = dayOf(w.y, w.m, w.d);
      const minutes = w.h * 60 + w.min;
      slot = state.slots.find((s) => {
        if (s.day !== day) return false;
        const [sh, sm] = s.time.split(':').map(Number);
        const start = sh * 60 + sm;
        return minutes >= start - 5 && minutes < start + s.duration + 5;
      }) ?? null;
      lessonTime = slot ? slot.time : hhmm(w.h, w.min);
    } else if (p.date) {
      lessonDate = p.date;
      const day = dayOf(p.date.y, p.date.m, p.date.d);
      slot = state.slots.find((s) => s.day === day && p.hint && hintMatches(p.hint, s.course_name)) ?? null;
      lessonTime = slot ? slot.time : '';
    }
    return { f, p, slot, lessonDate, lessonTime };
  });

  // several recordings of one lesson → parts "Ч1", "Ч2" in recording order
  const groups = new Map<string, number[]>();
  entries.forEach((e, i) => {
    if (!e.slot || !e.lessonDate) return;
    const key = `${e.slot.id} ${isoDate(e.lessonDate)}`;
    groups.set(key, [...(groups.get(key) ?? []), i]);
  });
  const suffix = new Map<number, string>();
  for (const idxs of groups.values()) {
    if (idxs.length < 2) continue;
    idxs.sort((a, b) => (entries[a].p.at?.getTime() ?? 0) - (entries[b].p.at?.getTime() ?? 0));
    idxs.forEach((idx, n) => suffix.set(idx, ` Ч${n + 1}`));
  }

  return entries.map((e, i): PreviewItem => {
    const { f, p, slot, lessonDate, lessonTime } = e;
    const part = suffix.get(i) ?? '';
    const dateStr = lessonDate ? (lessonTime ? `${dmy(lessonDate)} ${lessonTime}` : dmy(lessonDate)) : 'Невідома дата';
    const status: PreviewItem['status'] = !f.mp4_filename
      ? 'no_video'
      : f.marker_video_id
        ? 'already_uploaded'
        : slot
          ? 'ready'
          : 'unmatched';
    const course = slot?.course_name ?? '';
    return {
      folder_name: f.folder_name,
      mp4_filename: f.mp4_filename,
      size_bytes: f.size_bytes,
      recording_dt_iso: p.at ? p.at.toISOString() : '',
      lesson_date_str: dateStr,
      timezone_used: SCHOOL_TZ,
      matched_slot_id: slot?.id ?? null,
      course_name: course,
      part_suffix: part,
      youtube_title: course && lessonDate ? `${course}/${dmy(lessonDate)}${part}` : '',
      lms_course_id: slot?.lms_course_id ?? '',
      thumbnail_id: slot?.thumbnail_id ?? null,
      status,
      already_youtube_url: f.marker_video_id ? `https://youtu.be/${f.marker_video_id}` : null,
      lms_status: null,
      lms_details: null,
      record_id: null,
      match_source: slot ? (p.at ? 'schedule' : 'filename') : null,
      calendar_event_title: null,
      lesson_date_iso: lessonDate ? isoDate(lessonDate) : '',
      lesson_day_of_week: lessonDate ? dayOf(lessonDate.y, lessonDate.m, lessonDate.d) : '',
      has_time: Boolean(lessonTime),
      course_hint: p.hint,
      suggested_course:
        status === 'unmatched' && p.hint
          ? { course_name: p.hint, lms_course_id: '', thumbnail_id: null, color: COLORS[i % COLORS.length] }
          : null,
    };
  });
}
