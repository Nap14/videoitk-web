import React, { useEffect, useRef, useState } from 'react';
import {
  CalendarPlus,
  CheckCircle2,
  ExternalLink,
  FileSpreadsheet,
  FolderOpen,
  HelpCircle,
  Info,
  Pencil,
  Play,
  RefreshCw,
  Terminal,
  Trash2,
  UploadCloud,
  Wand2,
  X,
  XCircle,
} from 'lucide-react';
import { LessonModal } from '../components/LessonModal';
import { DAYS } from '../lib/lessonSlots';
import { apiFetch, getStoredToken } from '../lib/api';
import { isPreviewMode } from '../lib/preview/mode';
import { lmsStatusLabel } from '../lib/statusLabels';
import {
  deleteLocalZoomFolder,
  type LocalZoomFolder,
  markAndOptionallyCleanupFolder,
  scanViaDirectoryPicker,
  scanViaFileList,
  supportsDirectoryPicker,
  tryRestoreSavedZoomFolder,
} from '../lib/folderScanner';
import { formatBytes } from '../lib/timezones';
import type {
  CourseOption,
  GradebookTarget,
  LmsCourseOption,
  LmsHealth,
  PreviewItem,
  SuggestedCourse,
  ThumbnailItem,
  UploadRecordItem,
} from '../lib/types';
import { uploadVideoResumable } from '../lib/youtubeUploader';

interface UploadPageProps {
  activeTimezone: string;
  onLmsHealthChange: (health: LmsHealth) => void;
  /** The page stays mounted while other tabs are open (an upload must survive that); false = hidden. */
  active?: boolean;
  /** Gradebook connected: an «Оцінки» button next to uploaded lessons */
  gradebookEnabled?: boolean;
  onOpenGradebook?: (target: GradebookTarget) => void;
  /** A lesson topic was written to the gradebook (refresh the reminders) */
  onGradebookChanged?: () => void;
}

interface EditableRow extends PreviewItem {
  selected: boolean;
  manualCourseMode: boolean;
  progress: number;
  liveStatus: string;
  uploadError?: string;
}

interface CsvPreviewRow {
  date: string;
  course: string;
  youtubeUrl: string;
  status: 'ready' | 'synced' | 'failed' | 'auth_error' | 'skipped';
  lessonName?: string;
  details?: string;
}

/** A lesson found in video names that has no slot in the weekly schedule yet */
interface MissingLesson {
  key: string;
  dayOfWeek: string;
  hint: string;
  suggestion: SuggestedCourse;
  fileNames: string[];
  defaultTime: string;
  timeNote: string;
}

/** A lesson can go to YouTube / LMS only with a known date: it is part of the title and of the LMS lesson */
const hasLessonDate = (r: PreviewItem) => Boolean(r.lesson_date_iso);

const isoToDmy = (iso: string) => {
  const [y, m, d] = iso.split('-');
  return `${d}.${m}.${y}`;
};

const DAY_KEYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

const normHint = (s: string) => s.toLowerCase().replace(/\s+/g, ' ').trim();

function hhmmInZone(ms: number, tz: string): { date: string; hhmm: string } {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: tz,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(new Date(ms));
  const get = (t: string) => parts.find((p) => p.type === t)?.value || '00';
  return { date: `${get('year')}-${get('month')}-${get('day')}`, hhmm: `${get('hour')}:${get('minute')}` };
}

/**
 * Start time to prefill for a lesson known only by date: the video file was saved when the
 * recording ended, so take its modification time minus the lesson length, rounded down to :00/:30.
 */
function guessStartFromFile(
  lastModified: number | undefined,
  lessonDateIso: string,
  durationMin: number,
  tz: string
): string | null {
  if (!lastModified) return null;
  const saved = hhmmInZone(lastModified, tz);
  if (saved.date !== lessonDateIso) return null; // copied later / another day: the time says nothing
  const start = hhmmInZone(lastModified - durationMin * 60_000, tz);
  if (start.date !== lessonDateIso) return null;
  const [h, m] = start.hhmm.split(':').map(Number);
  return `${String(h).padStart(2, '0')}:${m >= 30 ? '30' : '00'}`;
}

function parseCsvLines(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = '';
  let inQuotes = false;

  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inQuotes) {
      if (ch === '"' && text[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (ch === '"') {
        inQuotes = false;
      } else {
        cell += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      row.push(cell.trim());
      cell = '';
    } else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++;
      row.push(cell.trim());
      if (row.some((c) => c.length > 0)) rows.push(row);
      row = [];
      cell = '';
    } else {
      cell += ch;
    }
  }
  if (cell.length > 0 || row.length > 0) {
    row.push(cell.trim());
    if (row.some((c) => c.length > 0)) rows.push(row);
  }
  return rows;
}

export const UploadPage: React.FC<UploadPageProps> = ({
  activeTimezone,
  onLmsHealthChange,
  active = true,
  gradebookEnabled = false,
  onOpenGradebook,
  onGradebookChanged,
}) => {
  const previewMode = isPreviewMode();
  const [mode, setMode] = useState<'1' | '2' | '3'>('1');
  const [rootFolderName, setRootFolderName] = useState<string>('');
  const [localFolders, setLocalFolders] = useState<LocalZoomFolder[]>([]);
  const [rows, setRows] = useState<EditableRow[]>([]);
  const [courses, setCourses] = useState<CourseOption[]>([]);
  const [thumbnails, setThumbnails] = useState<ThumbnailItem[]>([]);
  const [deleteLocalAfterUpload, setDeleteLocalAfterUpload] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [running, setRunning] = useState(false);
  const [logs, setLogs] = useState<string[]>([]);
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [csvRows, setCsvRows] = useState<CsvPreviewRow[]>([]);
  const [savedFolderNeedsPerm, setSavedFolderNeedsPerm] = useState<string | null>(null);
  const [openTooltipFolder, setOpenTooltipFolder] = useState<string | null>(null);
  const [lmsCourses, setLmsCourses] = useState<LmsCourseOption[]>([]);
  const [addingLesson, setAddingLesson] = useState<MissingLesson | null>(null);
  const [hiddenMissingKeys, setHiddenMissingKeys] = useState<string[]>([]);
  /** Rows where the teacher chose to type the LMS course ID instead of picking from the dropdown */
  const [manualLmsRows, setManualLmsRows] = useState<string[]>([]);

  const fallbackInputRef = useRef<HTMLInputElement | null>(null);

  // «Оцінки» next to an uploaded lesson: opens the gradebook on that course and date
  const gradebookButton = (row: PreviewItem) =>
    gradebookEnabled && onOpenGradebook && row.course_name.trim() ? (
      <button
        type="button"
        onClick={() => onOpenGradebook({ course_name: row.course_name.trim(), target_date: row.lesson_date_iso || undefined })}
        className="inline-flex items-center gap-1 rounded-md border border-emerald-500/40 bg-emerald-500/10 px-1.5 py-0.5 text-[11px] font-semibold text-emerald-300 hover:bg-emerald-500/20"
        title="Відкрити журнал оцінок цього заняття"
      >
        <FileSpreadsheet className="h-3 w-3" />
        Оцінки
      </button>
    ) : null;

  const appendLog = (msg: string) => {
    const ts = new Date().toLocaleTimeString('uk-UA', { hour12: false });
    setLogs((prev) => [...prev, `[${ts}] ${msg}`]);
  };

  // SendPulse courses for the LMS dropdown; empty when the token is missing / dead (then the ID is typed)
  const loadLmsCourses = async () => {
    try {
      const res = await apiFetch<{ courses: LmsCourseOption[]; lms_health?: LmsHealth }>('/api/lms/courses');
      setLmsCourses(res.courses || []);
      if (res.lms_health) onLmsHealthChange(res.lms_health);
    } catch {
      setLmsCourses([]);
    }
  };

  const buildPreview = async (scanned: LocalZoomFolder[], tz: string, keepEdits = false) => {
    setScanning(true);
    try {
      const res = await apiFetch<{ items: PreviewItem[] }>('/api/uploads/preview', {
        method: 'POST',
        body: JSON.stringify({
          recording_timezone: tz,
          folders: scanned.map((f) => ({
            folder_name: f.folderName,
            mp4_filename: f.mp4Filename,
            size_bytes: f.sizeBytes,
            marker_video_id: f.markerVideoId,
            file_mtime_ms: f.lastModified ?? null,
          })),
        }),
      });

      const mapped: EditableRow[] = res.items.map((item) => ({
        ...item,
        // A course found only by name on a day without that lesson (a move?) is offered, not pre-selected
        selected: item.status === 'ready' && item.match_source !== 'filename',
        // Always the dropdown first: a course that is not in the schedule is shown as an extra option.
        // (Deciding here from `courses` broke on page load: the list was not loaded into this closure yet.)
        manualCourseMode: false,
        progress: item.status === 'already_uploaded' ? 100 : 0,
        liveStatus: '',
      }));
      setRows((prev) => {
        if (!keepEdits) return mapped;
        // Re-scan after adding a lesson to the schedule: keep courses the teacher already set by hand
        const prevByFolder = new Map(prev.map((r) => [r.folder_name, r]));
        return mapped.map((r) => {
          const old = prevByFolder.get(r.folder_name);
          if (!old || r.status !== 'unmatched') return r;
          let next = r;
          // a date typed by hand for a video whose name has none
          if (!hasLessonDate(next) && hasLessonDate(old)) {
            next = {
              ...next,
              lesson_date_iso: old.lesson_date_iso,
              lesson_date_str: old.lesson_date_str,
              lesson_day_of_week: old.lesson_day_of_week,
            };
          }
          if (!next.course_name && old.course_name.trim()) {
            next = {
              ...next,
              course_name: old.course_name,
              lms_course_id: old.lms_course_id,
              thumbnail_id: old.thumbnail_id,
              manualCourseMode: old.manualCourseMode,
            };
          }
          if (next === r) return r;
          const ready = Boolean(next.course_name.trim() && next.mp4_filename && hasLessonDate(next));
          const datePart = next.lesson_date_str.split(' ')[0] || '';
          return {
            ...next,
            youtube_title: ready ? `${next.course_name}/${datePart}${next.part_suffix}` : '',
            status: ready ? 'ready' : next.status,
            selected: ready && old.selected,
          };
        });
      });
      appendLog(
        `Знайдено записів: ${mapped.length} (готово до заливки: ${
          mapped.filter((r) => r.status === 'ready').length
        }, пояс: ${tz})`
      );
    } catch (err) {
      appendLog(`Помилка аналізу папок: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setScanning(false);
    }
  };

  useEffect(() => {
    void loadLmsCourses();
    (async () => {
      try {
        const [schedRes, thumbRes] = await Promise.all([
          apiFetch<{ courses: CourseOption[] }>('/api/schedule'),
          apiFetch<{ thumbnails: ThumbnailItem[] }>('/api/thumbnails'),
        ]);
        setCourses(schedRes.courses || []);
        setThumbnails(thumbRes.thumbnails || []);
      } catch {
        // ignore initial fetch error
      }

      // Automatically restore saved Zoom folder from IndexedDB if permission is still granted
      const restored = await tryRestoreSavedZoomFolder(false);
      if (restored.status === 'restored' && restored.folders) {
        setRootFolderName(restored.rootName || 'Zoom');
        setLocalFolders(restored.folders);
        setSavedFolderNeedsPerm(null);
        await buildPreview(restored.folders, activeTimezone);
      } else if (restored.status === 'needs_permission' && restored.rootName) {
        setSavedFolderNeedsPerm(restored.rootName);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Re-run preview automatically whenever teacher changes activeTimezone in Header!
  useEffect(() => {
    if (localFolders.length > 0 && !running) {
      void buildPreview(localFolders, activeTimezone);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTimezone]);

  const loadCourses = async () => {
    try {
      const schedRes = await apiFetch<{ courses: CourseOption[] }>('/api/schedule');
      setCourses(schedRes.courses || []);
    } catch {
      // ignore
    }
  };

  // Back from another tab (e.g. a lesson was added in «Розклад»): refresh courses and the match,
  // keeping what the teacher typed. Never during an upload: the rows are in use.
  const wasActive = useRef(active);
  useEffect(() => {
    const cameBack = active && !wasActive.current;
    wasActive.current = active;
    if (!cameBack || running) return;
    void loadCourses();
    if (localFolders.length > 0) void buildPreview(localFolders, activeTimezone, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active]);

  // While uploading: warn before closing/reloading the page, and hold a Web Lock so the browser does
  // not freeze or discard this tab when the teacher switches to another browser tab.
  useEffect(() => {
    if (!running) return;
    let release: () => void = () => undefined;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    navigator.locks?.request('videoitk-upload', () => held).catch(() => undefined);
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    const prevTitle = document.title;
    document.title = '⬆ Іде завантаження — VideoITK';
    return () => {
      release();
      window.removeEventListener('beforeunload', onBeforeUnload);
      document.title = prevTitle;
    };
  }, [running]);

  const handlePickFolderModern = async () => {
    try {
      const { rootName, folders } = await scanViaDirectoryPicker();
      setRootFolderName(rootName);
      setLocalFolders(folders);
      setSavedFolderNeedsPerm(null);
      await buildPreview(folders, activeTimezone);
    } catch (err) {
      if ((err as DOMException)?.name !== 'AbortError') {
        appendLog(`Не вдалося відкрити папку: ${err instanceof Error ? err.message : String(err)}`);
      }
    }
  };

  const handleRestoreSavedFolder = async () => {
    const res = await tryRestoreSavedZoomFolder(true);
    if (res.status === 'restored' && res.folders) {
      setRootFolderName(res.rootName || 'Zoom');
      setLocalFolders(res.folders);
      setSavedFolderNeedsPerm(null);
      await buildPreview(res.folders, activeTimezone);
    }
  };

  const handleFallbackInput = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files || e.target.files.length === 0) return;
    const { rootName, folders } = await scanViaFileList(e.target.files);
    setRootFolderName(rootName);
    setLocalFolders(folders);
    await buildPreview(folders, activeTimezone);
  };

  const handleCourseOverride = (idx: number, courseName: string) => {
    const matchedCourse = courses.find((c) => c.course_name === courseName);
    setRows((prev) =>
      prev.map((r, i) => {
        if (i !== idx) return r;
        const datePart = r.lesson_date_str.split(' ')[0] || '';
        const newCourse = courseName;
        return {
          ...r,
          course_name: newCourse,
          lms_course_id: matchedCourse ? matchedCourse.lms_course_id : r.lms_course_id,
          thumbnail_id: matchedCourse ? matchedCourse.thumbnail_id : r.thumbnail_id,
          youtube_title: newCourse && hasLessonDate(r) ? `${newCourse}/${datePart}${r.part_suffix}` : '',
          status: newCourse && r.mp4_filename && hasLessonDate(r) ? 'ready' : r.status,
          selected: Boolean(newCourse && r.mp4_filename && hasLessonDate(r) && !r.already_youtube_url),
        };
      })
    );
  };

  const applySuggestedCourse = (idx: number) => {
    setRows((prev) =>
      prev.map((r, i) => {
        if (i !== idx || !r.suggested_course) return r;
        const sug = r.suggested_course;
        const known = courses.find((c) => c.course_name === sug.course_name);
        const datePart = r.lesson_date_str.split(' ')[0] || '';
        return {
          ...r,
          course_name: sug.course_name,
          lms_course_id: known?.lms_course_id || sug.lms_course_id || r.lms_course_id,
          thumbnail_id: known?.thumbnail_id ?? sug.thumbnail_id ?? r.thumbnail_id,
          youtube_title: hasLessonDate(r) ? `${sug.course_name}/${datePart}${r.part_suffix}` : '',
          manualCourseMode: false,
          status: r.mp4_filename && hasLessonDate(r) ? 'ready' : r.status,
          selected: Boolean(r.mp4_filename && hasLessonDate(r) && !r.already_youtube_url),
        };
      })
    );
  };

  const openAddLesson = async (lesson: MissingLesson) => {
    setAddingLesson(lesson);
    if (lmsCourses.length === 0) {
      await loadLmsCourses();
    }
  };

  /** The teacher types the date of a video whose name has none (e.g. Zoom's raw "video1360282743.mp4") */
  const setRowDate = (idx: number, iso: string) => {
    setRows((prev) =>
      prev.map((r, i) => {
        if (i !== idx) return r;
        if (!iso) {
          return { ...r, lesson_date_iso: '', lesson_date_str: 'Невідома дата', youtube_title: '', status: 'unmatched', selected: false };
        }
        const dmy = isoToDmy(iso);
        const course = r.course_name.trim();
        return {
          ...r,
          lesson_date_iso: iso,
          lesson_date_str: dmy,
          lesson_day_of_week: DAY_KEYS[new Date(`${iso}T12:00:00`).getDay()],
          youtube_title: course ? `${course}/${dmy}${r.part_suffix}` : '',
          status: course && r.mp4_filename ? 'ready' : r.status,
          selected: Boolean(course && r.mp4_filename && !r.already_youtube_url),
        };
      })
    );
  };

  const updateRowField = <K extends keyof EditableRow>(
    idx: number,
    key: K,
    value: EditableRow[K]
  ) => {
    setRows((prev) => prev.map((r, i) => (i === idx ? { ...r, [key]: value } : r)));
  };

  const handleCsvFileSelected = async (file: File | null) => {
    setCsvFile(file);
    if (!file) {
      setCsvRows([]);
      return;
    }
    try {
      const text = await file.text();
      const parsed = parseCsvLines(text.replace(/^\uFEFF/, ''));
      const dataRows = parsed.slice(1).map((cols) => ({
        date: cols[0] || '',
        course: cols[1] || '',
        youtubeUrl: cols[2] || '',
        status: (cols[2] ? 'ready' : 'skipped') as CsvPreviewRow['status'],
        details: cols[2] ? '' : 'Порожнє посилання YouTube',
      }));
      setCsvRows(dataRows);
      appendLog(`Завантажено CSV «${file.name}»: ${dataRows.length} рядків.`);
    } catch {
      setCsvRows([]);
    }
  };

  const runCsvOnlyMode = async () => {
    if (!csvFile) {
      appendLog('Оберіть CSV-файл зі звітом YouTube для синхронізації LMS');
      return;
    }
    setRunning(true);
    appendLog(`Запуск синхронізації SendPulse LMS із файлу ${csvFile.name}...`);
    try {
      const fd = new FormData();
      fd.append('file', csvFile);
      const token = getStoredToken();
      const res = await fetch('/api/lms/sync-csv', {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || 'Помилка синхронізації CSV');
      }
      if (data.lms_health) {
        onLmsHealthChange(data.lms_health);
      }
      const apiResults = (data.results || []) as Array<{
        date: string;
        course: string;
        lms_lesson_name?: string;
        status: CsvPreviewRow['status'];
        details: string;
      }>;
      setCsvRows((prev) =>
        prev.map((row) => {
          const match = apiResults.find(
            (r) => r.date === row.date && r.course === row.course
          );
          return match
            ? {
                ...row,
                status: match.status,
                lessonName: match.lms_lesson_name,
                details: match.details,
              }
            : row;
        })
      );
      for (const r of apiResults) {
        appendLog(`${r.date} | ${r.course} -> ${lmsStatusLabel(r.status)} (${r.details})`);
      }
      appendLog('Синхронізацію з CSV завершено!');
    } catch (err) {
      appendLog(`Помилка: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setRunning(false);
    }
  };

  const processSingleTarget = async (row: EditableRow, idx: number, localObj: LocalZoomFolder) => {
    if (!localObj.mp4File) {
      updateRowField(idx, 'uploadError', 'Локальний .mp4 файл недоступний');
      return;
    }

    let startedRecordId: number | null = null;
    let videoUploaded = false;
    try {
      updateRowField(idx, 'liveStatus', 'Ініціалізація сесії YouTube...');
      updateRowField(idx, 'uploadError', undefined);
      appendLog(`Підготовка до заливки: ${row.course_name}${row.part_suffix} (${row.lesson_date_str})`);

      const initRes = await apiFetch<{
        record_id: number;
        upload_url: string;
        youtube_title: string;
      }>('/api/uploads/init', {
        method: 'POST',
        body: JSON.stringify({
          folder_name: row.folder_name,
          recording_dt_iso: row.recording_dt_iso,
          lesson_date_str: row.lesson_date_str,
          timezone_used: row.timezone_used || activeTimezone,
          course_name: row.course_name.trim(),
          part_suffix: row.part_suffix,
          lms_course_id: row.lms_course_id.trim(),
          thumbnail_id: row.thumbnail_id,
          file_size_bytes: localObj.mp4File.size,
          file_mtime_ms: localObj.mp4File.lastModified || null,
          mime_type: localObj.mp4File.type || 'video/mp4',
        }),
      });

      startedRecordId = initRes.record_id;
      const videoId = await uploadVideoResumable({
        recordId: initRes.record_id,
        uploadUrl: initRes.upload_url,
        file: localObj.mp4File,
        onProgress: (pct, transportMode) => {
          updateRowField(idx, 'progress', pct);
          updateRowField(
            idx,
            'liveStatus',
            `YouTube: ${pct}% (${transportMode === 'direct' ? 'прямий потік' : 'через сервер'})`
          );
        },
        onRetry: (attempt, maxAttempts, waitSec) => {
          updateRowField(
            idx,
            'liveStatus',
            `Зв'язок перервався — повтор ${attempt}/${maxAttempts} через ${waitSec} с...`
          );
          appendLog(`⚠️ ${row.folder_name}: збій мережі, повтор ${attempt}/${maxAttempts}`);
        },
      });
      videoUploaded = true;

      updateRowField(idx, 'liveStatus', 'Обкладинка, плейлист та LMS...');
      const compRes = await apiFetch<{
        record: UploadRecordItem;
        lms_health: LmsHealth;
        gradebook_topic_synced?: boolean;
      }>(`/api/uploads/${initRes.record_id}/complete`, {
        method: 'POST',
        body: JSON.stringify({
          youtube_video_id: videoId,
          sync_lms: mode === '1',
        }),
      });

      onLmsHealthChange(compRes.lms_health);

      const cleanupNote = await markAndOptionallyCleanupFolder(
        localObj,
        videoId,
        deleteLocalAfterUpload
      );

      setRows((prev) =>
        prev.map((r, i) =>
          i === idx
            ? {
                ...r,
                selected: false,
                status: 'already_uploaded',
                already_youtube_url: compRes.record.youtube_url,
                lms_status: compRes.record.lms_status,
                lms_details: compRes.record.lms_details,
                record_id: compRes.record.id,
                progress: 100,
                liveStatus: '',
              }
            : r
        )
      );

      appendLog(
        `✅ Завантажено: ${compRes.record.youtube_url} | ${lmsStatusLabel(compRes.record.lms_status)} (${compRes.record.lms_details})${
          cleanupNote ? ` | ${cleanupNote}` : ''
        }`
      );
      if (compRes.gradebook_topic_synced) {
        appendLog('📊 Тему автоматично записано в Google Sheets');
        onGradebookChanged?.();
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      updateRowField(idx, 'uploadError', msg);
      updateRowField(idx, 'liveStatus', '');
      appendLog(`❌ Помилка (${row.folder_name}): ${msg}`);
      if (startedRecordId !== null && !videoUploaded) {
        // Mark the history record as failed so it doesn't stay "uploading" forever
        void apiFetch(`/api/uploads/${startedRecordId}/fail`, {
          method: 'POST',
          body: JSON.stringify({ details: msg.slice(0, 500) }),
        }).catch(() => undefined);
      }
    }
  };

  const startSingleUpload = async (idx: number) => {
    const row = rows[idx];
    if (!row || !row.mp4_filename || !row.course_name.trim() || !hasLessonDate(row)) return;
    const localMap = new Map(localFolders.map((f) => [f.folderName, f]));
    const localObj = localMap.get(row.folder_name);
    if (!localObj) return;

    setRunning(true);
    await processSingleTarget(row, idx, localObj);
    setRunning(false);
  };

  const handleDeleteFolder = async (folderName: string) => {
    const localObj = localFolders.find((f) => f.folderName === folderName);
    if (!localObj || !localObj.parentDirHandle) return;
    const what = localObj.isLooseFile ? 'відео' : 'папку';
    if (!window.confirm(`Видалити ${what} «${folderName}» з диска назавжди?`)) return;

    try {
      const ok = await deleteLocalZoomFolder(localObj);
      if (ok) {
        setLocalFolders((prev) => prev.filter((f) => f.folderName !== folderName));
        setRows((prev) => prev.filter((r) => r.folder_name !== folderName));
        appendLog(`🗑 ${localObj.isLooseFile ? 'Відео' : 'Папку'} видалено з диска: ${folderName}`);
      }
    } catch (err) {
      appendLog(`Не вдалося видалити папку: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const startBatchUpload = async () => {
    if (mode === '3') {
      await runCsvOnlyMode();
      return;
    }

    const targets = rows
      .map((r, idx) => ({ row: r, idx }))
      .filter(({ row }) => row.selected && row.mp4_filename && row.course_name.trim() && hasLessonDate(row));

    if (targets.length === 0) {
      appendLog('Не обрано жодного запису з курсом та відеофайлом для завантаження.');
      return;
    }

    setRunning(true);
    appendLog(`Старт обробки ${targets.length} уроків (режим: ${mode === '1' ? 'YouTube + LMS' : 'Тільки YouTube'})...`);

    const localMap = new Map(localFolders.map((f) => [f.folderName, f]));

    for (const { row, idx } of targets) {
      const localObj = localMap.get(row.folder_name);
      if (!localObj) continue;
      await processSingleTarget(row, idx, localObj);
    }

    appendLog('Пакетну обробку завершено.');
    setRunning(false);
  };

  const hasHandles = localFolders.some((f) => Boolean(f.parentDirHandle));
  const selectableRows = rows.filter((r) => Boolean(r.mp4_filename) && hasLessonDate(r));
  const allSelectableSelected =
    selectableRows.length > 0 && selectableRows.every((r) => r.selected);

  // Lessons found in file / folder names that the weekly schedule doesn't have (matched by nothing)
  const missingLessons: MissingLesson[] = (() => {
    const byKey = new Map<string, MissingLesson>();
    for (const r of rows) {
      if (!r.mp4_filename || r.already_youtube_url || r.matched_slot_id || r.match_source) continue;
      if (!r.lesson_day_of_week) continue;
      // A Zoom recording with an exact time but a default topic ("Personal Meeting Room") is still a
      // lesson missing from the schedule: offered without a name, the teacher types it in the form.
      if (!r.course_hint && !r.has_time) continue;
      const suggestion: SuggestedCourse =
        r.suggested_course ||
        (r.course_name.trim()
          ? { course_name: r.course_name, lms_course_id: r.lms_course_id, thumbnail_id: r.thumbnail_id, color: '#3b82f6' }
          : { course_name: '', lms_course_id: '', thumbnail_id: null, color: '#3b82f6' });
      // the slot form reads day and time in the header timezone: take them from the recording instant
      const recMs = r.has_time && r.recording_dt_iso ? Date.parse(r.recording_dt_iso) : NaN;
      const recLocal = Number.isNaN(recMs) ? null : hhmmInZone(recMs, activeTimezone);
      const dayOfWeek = recLocal
        ? DAY_KEYS[new Date(`${recLocal.date}T12:00:00`).getDay()]
        : r.lesson_day_of_week;
      const lessonTime = recLocal ? recLocal.hhmm : '';
      const key = r.course_hint
        ? `${dayOfWeek}|${normHint(r.course_hint)}`
        : `${dayOfWeek}|@${lessonTime}`;
      if (hiddenMissingKeys.includes(key)) continue;
      const existing = byKey.get(key);
      if (existing) {
        existing.fileNames.push(r.mp4_filename);
        continue;
      }
      let defaultTime = '18:00';
      let timeNote = 'У назві файлу немає часу — вкажіть, о котрій починається урок.';
      if (recLocal) {
        defaultTime = recLocal.hhmm;
        timeNote = 'Час узято з назви папки Zoom.';
      } else {
        const local = localFolders.find((f) => f.folderName === r.folder_name);
        const guess = guessStartFromFile(local?.lastModified, r.lesson_date_iso || '', 60, activeTimezone);
        if (guess) {
          defaultTime = guess;
          timeNote = `Час приблизний (за часом збереження відео) — перевірте його.`;
        }
      }
      byKey.set(key, {
        key,
        dayOfWeek,
        hint: r.course_hint || '',
        suggestion,
        fileNames: [r.mp4_filename],
        defaultTime,
        timeNote,
      });
    }
    return Array.from(byKey.values());
  })();

  const dayLabel = (key: string) => DAYS.find((d) => d.key === key)?.label || key;

  const myThumbnails = thumbnails.filter((t) => t.is_owner);
  const sharedThumbnails = thumbnails.filter((t) => !t.is_owner && t.is_shared);

  return (
    <div className="space-y-6">
      {/* Top Control Card */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-xl font-bold text-white">Автоматизація завантаження записів</h2>
            <p className="mt-1 text-xs text-slate-400">
              Оберіть вашу локальну папку Zoom — система розпізнає дати уроків за поясом{' '}
              <span className="font-mono text-indigo-300">{activeTimezone}</span>, згрупує частини (Ч1/Ч2) і завантажить відео.
            </p>
          </div>

          {/* Mode Selector */}
          <div className="flex flex-wrap gap-1.5 rounded-xl border border-slate-800 bg-slate-950 p-1">
            {[
              { id: '1', label: 'Повний цикл (YouTube + LMS)' },
              { id: '2', label: 'Тільки YouTube' },
              { id: '3', label: 'LMS із CSV' },
            ].map((m) => (
              <button
                key={m.id}
                type="button"
                disabled={running}
                onClick={() => setMode(m.id as '1' | '2' | '3')}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  mode === m.id
                    ? 'bg-indigo-600 text-white shadow'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>
        </div>

        {mode === '3' ? (
          <div className="mt-5 flex flex-wrap items-center gap-4 rounded-xl border border-slate-800 bg-slate-950/70 p-4">
            <FileSpreadsheet className="h-6 w-6 text-emerald-400" />
            <input
              type="file"
              accept=".csv"
              onChange={(e) => void handleCsvFileSelected(e.target.files?.[0] || null)}
              className="text-xs text-slate-300 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-800 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-white hover:file:bg-slate-700"
            />
            <button
              type="button"
              disabled={running || !csvFile}
              onClick={startBatchUpload}
              className="ml-auto inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              <Play className="h-4 w-4" />
              Синхронізувати уроки в LMS
            </button>
          </div>
        ) : (
          <div className="mt-5 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <div className="flex flex-wrap items-center gap-3">
              {savedFolderNeedsPerm && (
                <button
                  type="button"
                  disabled={running || scanning}
                  onClick={handleRestoreSavedFolder}
                  className="inline-flex items-center gap-2 rounded-xl bg-emerald-600/20 border border-emerald-500/40 px-4 py-2.5 text-xs font-semibold text-emerald-200 transition hover:bg-emerald-600/30"
                >
                  <FolderOpen className="h-4 w-4 text-emerald-400" />
                  Відкрити збережену папку «{savedFolderNeedsPerm}»
                </button>
              )}

              <button
                type="button"
                disabled={running || scanning}
                onClick={() => {
                  if (supportsDirectoryPicker()) {
                    void handlePickFolderModern();
                  } else {
                    fallbackInputRef.current?.click();
                  }
                }}
                className="inline-flex items-center gap-2 rounded-xl bg-slate-800 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-slate-700 border border-slate-700"
              >
                <FolderOpen className="h-4 w-4 text-indigo-400" />
                {rootFolderName ? `Папка: ${rootFolderName}` : 'Обрати папку Zoom'}
              </button>

              <input
                ref={fallbackInputRef}
                aria-label="Папка Zoom"
                type="file"
                multiple
                onChange={handleFallbackInput}
                className="hidden"
                {...({ webkitdirectory: '', directory: '' } as Record<string, string>)}
              />

              {localFolders.length > 0 && (
                <button
                  type="button"
                  disabled={running || scanning}
                  onClick={() => buildPreview(localFolders, activeTimezone)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-800 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${scanning ? 'animate-spin' : ''}`} />
                  Оновити звірку
                </button>
              )}

              {hasHandles && (
                <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={deleteLocalAfterUpload}
                    onChange={(e) => setDeleteLocalAfterUpload(e.target.checked)}
                    className="rounded border-slate-700 bg-slate-900 text-indigo-500"
                  />
                  <Trash2 className="h-3.5 w-3.5 text-slate-400" />
                  Видаляти залиті підпапки з диска
                </label>
              )}
            </div>

            {previewMode && (
              <span className="text-xs text-amber-300">
                У режимі перегляду відео не завантажуються: ви бачите, як застосунок знаходить і підписує записи.
              </span>
            )}
            <button
              type="button"
              disabled={previewMode || running || rows.filter((r) => r.selected).length === 0}
              onClick={startBatchUpload}
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-6 py-2.5 text-sm font-bold text-white shadow-lg shadow-indigo-600/20 transition hover:bg-indigo-500 disabled:opacity-40"
            >
              <Play className="h-4 w-4" />
              {running
                ? 'Виконується завантаження...'
                : `Запустити (${rows.filter((r) => r.selected).length})`}
            </button>
          </div>
        )}
      </div>

      {/* CSV Preview Table (Mode 3: LMS only) */}
      {mode === '3' && csvRows.length > 0 && (
        <div className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/70">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-slate-950/80 text-slate-400 uppercase">
                <tr>
                  <th className="px-4 py-3">Дата уроку</th>
                  <th className="px-4 py-3">Курс</th>
                  <th className="px-4 py-3">YouTube</th>
                  <th className="px-4 py-3">Статус LMS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {csvRows.map((r, i) => (
                  <tr key={`${r.date}-${r.course}-${i}`} className="hover:bg-slate-900/50">
                    <td className="px-4 py-3 font-mono font-semibold text-slate-200">{r.date}</td>
                    <td className="px-4 py-3 font-semibold text-white">{r.course}</td>
                    <td className="px-4 py-3">
                      {r.youtubeUrl ? (
                        <a
                          href={r.youtubeUrl}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-indigo-400 hover:underline"
                        >
                          {r.youtubeUrl}
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      ) : (
                        <span className="text-slate-500">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      {r.status === 'synced' ? (
                        <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-400">
                          <CheckCircle2 className="h-4 w-4" />
                          Додано в LMS {r.lessonName ? `(${r.lessonName})` : ''}
                        </span>
                      ) : r.status === 'failed' || r.status === 'auth_error' ? (
                        <span className="inline-flex items-center gap-1.5 font-semibold text-rose-400">
                          <XCircle className="h-4 w-4" />
                          {r.details || 'Помилка LMS'}
                        </span>
                      ) : r.status === 'skipped' ? (
                        <span className="text-slate-400">{r.details || 'Пропущено'}</span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 font-semibold text-amber-400">
                          <UploadCloud className="h-4 w-4" />
                          Готове до синхронізації
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Lessons from file names that are not in the weekly schedule yet */}
      {mode !== '3' && missingLessons.length > 0 && (
        <div className="rounded-2xl border border-indigo-500/30 bg-indigo-500/10 p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-start gap-2.5">
              <CalendarPlus className="mt-0.5 h-5 w-5 shrink-0 text-indigo-300" />
              <div>
                <div className="text-sm font-semibold text-white">
                  Виявлено уроки, яких ще немає в розкладі. Бажаєте їх додати?
                </div>
                <div className="mt-0.5 text-xs text-indigo-200/80">
                  Назви відео підказують курс і день. Після додавання такі записи розпізнаватимуться
                  автоматично, і наступного разу теж.
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setHiddenMissingKeys((prev) => [...prev, ...missingLessons.map((l) => l.key)])}
              title="Сховати"
              className="rounded-lg p-1 text-indigo-300/70 hover:bg-indigo-500/20 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            {missingLessons.map((lesson) => (
              <button
                key={lesson.key}
                type="button"
                disabled={running}
                onClick={() => void openAddLesson(lesson)}
                title={lesson.fileNames.join('\n')}
                className="inline-flex items-center gap-2 rounded-xl border border-indigo-400/40 bg-slate-950/60 px-3 py-1.5 text-xs text-slate-100 hover:border-indigo-300 hover:bg-indigo-500/20 disabled:opacity-40"
              >
                <span className="font-semibold text-indigo-200">{dayLabel(lesson.dayOfWeek)}</span>
                {lesson.suggestion.course_name ? (
                  <span>{lesson.suggestion.course_name}</span>
                ) : (
                  <span className="italic text-slate-400">{lesson.defaultTime} · назву вкажете у формі</span>
                )}
                {lesson.fileNames.length > 1 && (
                  <span className="text-slate-400">({lesson.fileNames.length} відео)</span>
                )}
                <span className="inline-flex items-center gap-0.5 font-semibold text-indigo-300">
                  <CalendarPlus className="h-3.5 w-3.5" />
                  Додати
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Preview Table */}
      {mode !== '3' && rows.length > 0 && (
        <div className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/70">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-slate-950/80 text-slate-400 uppercase">
                <tr>
                  <th className="px-4 py-3 w-10">
                    <input
                      type="checkbox"
                      disabled={running || selectableRows.length === 0}
                      checked={allSelectableSelected}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        setRows((prev) =>
                          prev.map((r) =>
                            r.mp4_filename && hasLessonDate(r) ? { ...r, selected: checked } : r
                          )
                        );
                      }}
                      title="Обрати всі / зняти виділення з усіх"
                      className="rounded border-slate-700 bg-slate-900 cursor-pointer"
                    />
                  </th>
                  <th className="px-4 py-3">Дата / Папка Zoom</th>
                  <th className="px-4 py-3">Курс</th>
                  <th className="px-4 py-3">Курс LMS & Обкладинка</th>
                  <th className="px-4 py-3">Статус / Прогрес</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {rows.map((row, idx) => (
                  <tr
                    key={row.folder_name}
                    className={`transition ${
                      row.selected ? 'bg-indigo-950/15' : 'hover:bg-slate-900/50'
                    }`}
                  >
                    <td className="px-4 py-3 align-top">
                      <input
                        type="checkbox"
                        disabled={running || !row.mp4_filename || !hasLessonDate(row)}
                        title={hasLessonDate(row) ? undefined : 'Спочатку вкажіть дату уроку'}
                        checked={row.selected}
                        onChange={(e) => updateRowField(idx, 'selected', e.target.checked)}
                        className="mt-1 rounded border-slate-700 bg-slate-900"
                      />
                    </td>

                    <td className="px-4 py-3 align-top">
                      <div className="flex flex-wrap items-center gap-1.5 font-semibold text-slate-100">
                        {hasLessonDate(row) || row.already_youtube_url ? (
                          <span>{row.lesson_date_str}</span>
                        ) : (
                          <span className="text-amber-300">Невідома дата</span>
                        )}
                        {row.part_suffix && (
                          <span className="rounded bg-indigo-500/20 px-1.5 py-0.5 text-[11px] text-indigo-300">
                            {row.part_suffix.trim()}
                          </span>
                        )}
                        {row.match_source === 'calendar_rescheduled' && (
                          <span
                            title={
                              row.calendar_event_title
                                ? `Розпізнано перенос/заміну з Google Calendar: «${row.calendar_event_title}»`
                                : 'Розпізнано з Google Calendar (поза тижневою сіткою)'
                            }
                            className="rounded border border-amber-500/40 bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-200"
                          >
                            📅 Перенос
                          </span>
                        )}
                        {row.match_source === 'calendar' && (
                          <span
                            title={
                              row.calendar_event_title
                                ? `Підтверджено подією в Google Calendar: «${row.calendar_event_title}»`
                                : 'Підтверджено подією в Google Calendar'
                            }
                            className="rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300"
                          >
                            📅 Календар
                          </span>
                        )}
                        {row.match_source === 'filename' && (
                          <span
                            title={`Курс розпізнано за назвою «${row.course_hint || row.folder_name}»`}
                            className="rounded border border-sky-500/30 bg-sky-500/10 px-1.5 py-0.5 text-[10px] font-medium text-sky-300"
                          >
                            📄 За назвою
                          </span>
                        )}
                      </div>
                      {row.folder_name !== row.mp4_filename && (
                        <div className="mt-0.5 max-w-xs truncate text-[11px] text-slate-400" title={row.folder_name}>
                          {row.folder_name}
                        </div>
                      )}
                      {!hasLessonDate(row) && !row.already_youtube_url && row.mp4_filename && (() => {
                        const local = localFolders.find((f) => f.folderName === row.folder_name);
                        const fileDate = local?.lastModified
                          ? hhmmInZone(local.lastModified, activeTimezone).date
                          : '';
                        return (
                          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                            <input
                              type="date"
                              disabled={running}
                              onChange={(e) => setRowDate(idx, e.target.value)}
                              className="rounded-lg border border-amber-500/40 bg-slate-950 px-2 py-1 text-xs text-white"
                            />
                            {fileDate && (
                              <button
                                type="button"
                                disabled={running}
                                onClick={() => setRowDate(idx, fileDate)}
                                title="Дата, коли файл було збережено. Якщо відео копіювали пізніше, вона може бути іншою."
                                className="rounded-lg border border-slate-700 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800 disabled:opacity-40"
                              >
                                Дата файлу: {isoToDmy(fileDate)}
                              </button>
                            )}
                          </div>
                        );
                      })()}
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        {row.mp4_filename
                          ? `${row.mp4_filename} (${formatBytes(row.size_bytes)})`
                          : 'Немає .mp4 у папці'}
                      </div>
                    </td>

                    <td className="px-4 py-3 align-top">
                      <div className="max-w-xs">
                        {courses.length > 0 && !row.manualCourseMode ? (
                          <div className="flex items-center gap-1.5">
                            <select
                              aria-label="Курс"
                              disabled={running}
                              value={row.course_name}
                              onChange={(e) => {
                                if (e.target.value === '__MANUAL__') {
                                  updateRowField(idx, 'manualCourseMode', true);
                                } else {
                                  handleCourseOverride(idx, e.target.value);
                                }
                              }}
                              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
                            >
                              <option value="">— Оберіть курс —</option>
                              {row.course_name && !courses.some((c) => c.course_name === row.course_name) && (
                                <option value={row.course_name}>{row.course_name} (не з розкладу)</option>
                              )}
                              {courses.map((c) => (
                                <option key={c.course_name} value={c.course_name}>
                                  {c.course_name}
                                </option>
                              ))}
                              <option value="__MANUAL__">✏️ Ввести назву вручну...</option>
                            </select>
                            <button
                              type="button"
                              disabled={running}
                              onClick={() => updateRowField(idx, 'manualCourseMode', true)}
                              title="Ввести назву курсу вручну"
                              className="rounded-lg border border-slate-800 bg-slate-950 p-1.5 text-slate-400 hover:text-white"
                            >
                              <Pencil className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        ) : (
                          <div className="flex items-center gap-1.5">
                            <input
                              aria-label="Назва курсу"
                              type="text"
                              disabled={running}
                              value={row.course_name}
                              onChange={(e) => handleCourseOverride(idx, e.target.value)}
                              placeholder="Назва курсу для YouTube..."
                              className="w-full rounded-lg border border-slate-800 bg-slate-950/80 px-2.5 py-1.5 text-xs text-white placeholder-slate-500"
                            />
                            {courses.length > 0 && (
                              <button
                                type="button"
                                disabled={running}
                                onClick={() => updateRowField(idx, 'manualCourseMode', false)}
                                title="Обрати зі списку розкладу"
                                className="rounded-lg border border-slate-800 bg-slate-950 px-2 py-1 text-[11px] text-slate-400 hover:text-white"
                              >
                                Список
                              </button>
                            )}
                          </div>
                        )}
                        {!row.course_name.trim() && row.suggested_course && (
                          <button
                            type="button"
                            disabled={running}
                            onClick={() => applySuggestedCourse(idx)}
                            title={`З назви «${row.course_hint}»`}
                            className="mt-1.5 inline-flex max-w-full items-center gap-1 rounded-lg border border-sky-500/40 bg-sky-500/10 px-2 py-1 text-[11px] font-semibold text-sky-300 hover:bg-sky-500/20 disabled:opacity-40"
                          >
                            <Wand2 className="h-3 w-3 shrink-0" />
                            <span className="truncate">Підставити «{row.suggested_course.course_name}»</span>
                          </button>
                        )}
                      </div>
                    </td>

                    <td className="px-4 py-3 align-top">
                      <div className="flex flex-col gap-1.5 max-w-[190px]">
                        {lmsCourses.length > 0 && !manualLmsRows.includes(row.folder_name) ? (
                          (() => {
                            const current = lmsCourses.find((c) => c.id === row.lms_course_id);
                            return (
                              <select
                                disabled={running}
                                value={row.lms_course_id}
                                title={current ? `${current.name} (${current.id})` : row.lms_course_id || 'Курс у LMS'}
                                onChange={(e) => {
                                  if (e.target.value === '__MANUAL__') {
                                    setManualLmsRows((prev) => [...prev, row.folder_name]);
                                  } else {
                                    updateRowField(idx, 'lms_course_id', e.target.value);
                                  }
                                }}
                                className={`rounded-lg border bg-slate-950 px-2 py-1 text-xs ${
                                  row.lms_course_id ? 'border-slate-800 text-slate-200' : 'border-slate-800 text-slate-500'
                                }`}
                              >
                                <option value="">— Курс у LMS —</option>
                                {row.lms_course_id && !current && (
                                  <option value={row.lms_course_id}>ID {row.lms_course_id} (немає в списку)</option>
                                )}
                                {lmsCourses.map((c) => (
                                  <option key={c.id} value={c.id}>
                                    {c.name} ({c.id})
                                  </option>
                                ))}
                                <option value="__MANUAL__">✏️ Ввести ID вручну...</option>
                              </select>
                            );
                          })()
                        ) : (
                          <div className="flex items-center gap-1">
                            <input
                              type="text"
                              disabled={running}
                              value={row.lms_course_id}
                              onChange={(e) => updateRowField(idx, 'lms_course_id', e.target.value)}
                              placeholder="LMS Course ID"
                              className="min-w-0 flex-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 font-mono text-xs text-slate-200 placeholder-slate-500"
                            />
                            {lmsCourses.length > 0 && (
                              <button
                                type="button"
                                disabled={running}
                                onClick={() => setManualLmsRows((prev) => prev.filter((f) => f !== row.folder_name))}
                                title="Обрати зі списку курсів LMS"
                                className="rounded-lg border border-slate-800 bg-slate-950 px-1.5 py-1 text-[11px] text-slate-400 hover:text-white"
                              >
                                Список
                              </button>
                            )}
                          </div>
                        )}
                        <select
                          disabled={running}
                          value={row.thumbnail_id ?? ''}
                          onChange={(e) =>
                            updateRowField(
                              idx,
                              'thumbnail_id',
                              e.target.value ? Number(e.target.value) : null
                            )
                          }
                          className="rounded-lg border border-slate-800 bg-slate-950 px-2 py-1 text-xs text-slate-300"
                        >
                          <option value="">Без обкладинки</option>
                          {myThumbnails.length > 0 && (
                            <optgroup label="Мої обкладинки">
                              {myThumbnails.map((t) => (
                                <option key={t.id} value={t.id}>
                                  🖼 {t.name}
                                </option>
                              ))}
                            </optgroup>
                          )}
                          {sharedThumbnails.length > 0 && (
                            <optgroup label="Спільні обкладинки школи">
                              {sharedThumbnails.map((t) => (
                                <option key={t.id} value={t.id}>
                                  🌐 {t.name}
                                </option>
                              ))}
                            </optgroup>
                          )}
                        </select>
                      </div>
                    </td>

                    <td className="px-4 py-3 align-top min-w-[260px]">
                      {(() => {
                        const localObj = localFolders.find((f) => f.folderName === row.folder_name);
                        const canDeleteFolder = Boolean(localObj?.parentDirHandle);
                        const canUploadSingle =
                          Boolean(
                            row.mp4_filename && row.course_name.trim() && hasLessonDate(row) && !row.already_youtube_url
                          );
                        const lmsOk = row.lms_status === 'synced';
                        const lmsInfoText =
                          row.lms_details || 'Детальна інформація відсутня (перевірте токен LMS або ID курсу)';

                        return (
                          <div className="space-y-2">
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0 flex-1">
                                {row.uploadError ? (
                                  <span className="inline-flex items-center gap-1.5 font-semibold text-rose-400">
                                    <XCircle className="h-4 w-4 shrink-0 text-rose-400" />
                                    Помилка завантаження
                                  </span>
                                ) : row.already_youtube_url ? (
                                  lmsOk ? (
                                    <div className="flex flex-wrap items-center gap-2">
                                      <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-400">
                                        <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                                        Відео успішно збережено та додано до заняття
                                      </span>
                                      <a
                                        href={row.already_youtube_url}
                                        target="_blank"
                                        rel="noreferrer"
                                        title="Відкрити на YouTube"
                                        className="inline-flex items-center gap-0.5 text-[11px] text-emerald-300/80 hover:text-emerald-200 hover:underline"
                                      >
                                        YouTube <ExternalLink className="h-3 w-3" />
                                      </a>
                                      {gradebookButton(row)}
                                    </div>
                                  ) : (
                                    <div className="flex flex-wrap items-center gap-3">
                                      <a
                                        href={row.already_youtube_url}
                                        target="_blank"
                                        rel="noreferrer"
                                        className="inline-flex items-center gap-1 font-semibold text-emerald-400 hover:underline"
                                      >
                                        <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                                        YouTube
                                        <ExternalLink className="h-3 w-3" />
                                      </a>
                                      {gradebookButton(row)}

                                      <div className="relative inline-flex items-center gap-1">
                                        <span className="inline-flex items-center gap-1 font-semibold text-rose-400">
                                          <XCircle className="h-4 w-4 text-rose-400" />
                                          LMS
                                        </span>
                                        <button
                                          type="button"
                                          title={lmsInfoText}
                                          onClick={() =>
                                            setOpenTooltipFolder(
                                              openTooltipFolder === row.folder_name
                                                ? null
                                                : row.folder_name
                                            )
                                          }
                                          className="rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-white"
                                        >
                                          <Info className="h-3.5 w-3.5" />
                                        </button>
                                        {openTooltipFolder === row.folder_name && (
                                          <div className="absolute left-0 top-6 z-30 w-64 rounded-xl border border-rose-500/40 bg-slate-950 p-2.5 text-[11px] text-rose-200 shadow-xl">
                                            {lmsInfoText}
                                          </div>
                                        )}
                                      </div>
                                    </div>
                                  )
                                ) : !row.mp4_filename ? (
                                  <span className="inline-flex items-center gap-1.5 text-slate-400">
                                    <HelpCircle className="h-4 w-4 shrink-0 text-slate-500" />
                                    {localObj?.hasZoomRawFiles
                                      ? 'Необхідна локальна конвертація в Zoom (.zoom → .mp4)'
                                      : 'Не знайдено відео (.mp4)'}
                                  </span>
                                ) : !hasLessonDate(row) ? (
                                  <span className="inline-flex items-center gap-1.5 text-amber-300">
                                    <HelpCircle className="h-4 w-4 shrink-0 text-amber-400" />
                                    Вкажіть дату уроку — без неї не буде назви на YouTube і заняття в LMS
                                  </span>
                                ) : !row.course_name.trim() ? (
                                  <span className="inline-flex items-center gap-1.5 text-slate-400">
                                    <HelpCircle className="h-4 w-4 shrink-0 text-slate-500" />
                                    Не знайдено інформації про курс
                                  </span>
                                ) : (
                                  <span className="inline-flex items-center gap-1.5 font-semibold text-amber-400">
                                    <UploadCloud className="h-4 w-4 shrink-0 text-amber-400" />
                                    Готове до завантаження
                                  </span>
                                )}
                              </div>

                              {/* Per-row actions: single upload + delete folder */}
                              <div className="flex shrink-0 items-center gap-1">
                                {canUploadSingle && (
                                  <button
                                    type="button"
                                    disabled={running}
                                    onClick={() => startSingleUpload(idx)}
                                    title="Завантажити тільки це відео"
                                    className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/10 px-2 py-1 text-[11px] font-semibold text-amber-300 hover:bg-amber-500/20 disabled:opacity-40"
                                  >
                                    <Play className="h-3 w-3" />
                                    Завантажити
                                  </button>
                                )}
                                {canDeleteFolder && (
                                  <button
                                    type="button"
                                    disabled={running}
                                    onClick={() => handleDeleteFolder(row.folder_name)}
                                    title={localObj?.isLooseFile ? 'Видалити відео з диска' : 'Видалити папку з диска'}
                                    className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-500/15 hover:text-rose-400 disabled:opacity-40"
                                  >
                                    <Trash2 className="h-3.5 w-3.5" />
                                  </button>
                                )}
                              </div>
                            </div>

                            {row.liveStatus && (
                              <div className="space-y-1">
                                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                                  <div
                                    className="h-full bg-indigo-500 transition-all duration-300"
                                    style={{ width: `${row.progress}%` }}
                                  />
                                </div>
                                <div className="text-[11px] text-slate-300">{row.liveStatus}</div>
                              </div>
                            )}

                            {row.uploadError && (
                              <div className="text-[11px] text-rose-400">{row.uploadError}</div>
                            )}
                          </div>
                        );
                      })()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Console Log Panel */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-2 flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-300">
            <Terminal className="h-4 w-4 text-indigo-400" />
            Журнал виконання
          </div>
          {logs.length > 0 && (
            <button
              type="button"
              onClick={() => setLogs([])}
              className="text-xs text-slate-400 hover:text-white"
            >
              Очистити
            </button>
          )}
        </div>
        <div className="h-40 overflow-y-auto rounded-xl border border-slate-800/80 bg-slate-950 p-3 font-mono text-xs text-slate-300 space-y-1">
          {logs.length === 0 ? (
            <div className="text-slate-500">
              Очікування дій... Оберіть папку із записами Zoom, щоб побачити прев&apos;ю уроків.
            </div>
          ) : (
            logs.map((line, i) => <div key={i}>{line}</div>)
          )}
        </div>
      </div>
      {addingLesson && (
        <LessonModal
          defaultDay={addingLesson.dayOfWeek}
          defaultTime={addingLesson.defaultTime}
          defaults={{
            courseName: addingLesson.suggestion.course_name,
            lmsCourseId: addingLesson.suggestion.lms_course_id,
            thumbnailId: addingLesson.suggestion.thumbnail_id,
            color: addingLesson.suggestion.color,
          }}
          nameHint={addingLesson.hint}
          note={`${addingLesson.fileNames.join(', ')}. ${addingLesson.timeNote}`}
          activeTimezone={activeTimezone}
          thumbnails={thumbnails}
          lmsCourses={lmsCourses}
          gradebookEnabled={gradebookEnabled}
          onClose={() => setAddingLesson(null)}
          onSaved={async () => {
            appendLog(`Додано в розклад: ${dayLabel(addingLesson.dayOfWeek)} — «${addingLesson.hint || addingLesson.defaultTime}»`);
            setAddingLesson(null);
            await loadCourses();
            await buildPreview(localFolders, activeTimezone, true);
          }}
        />
      )}
    </div>
  );
};
