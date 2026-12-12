import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  Ban,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileSpreadsheet,
  RefreshCw,
  Settings as SettingsIcon,
  Sparkles,
  X,
} from 'lucide-react';
import { apiFetch } from '../lib/api';
import { formatIsoDate } from '../lib/gradebook';
import type {
  GradebookAutofillPreviewResponse,
  GradebookCell,
  GradebookLessonColumn,
  GradebookStudentRow,
  GradebookTarget,
  GradebookViewResponse,
} from '../lib/types';

const WINDOW = 5; // lessons visible at once
const EMPTY_CELL: GradebookCell = { attended: false, class_grade: null, class_raw: '', extra_grade: null, extra_raw: '' };

type Source = 'manual' | 'autofill' | 'video_ai';
type CellEdit = {
  attended?: boolean;
  class_grade?: number | null;
  extra_grade?: number | null;
  source: Source;
  comment?: string | null;
};
type Kind = 'class' | 'extra';
type SubCol = { lesson: GradebookLessonColumn; lessonIdx: number; kind: Kind };
type Cursor = { row: number; col: number; kind: Kind } | null;

const key = (row: number, col: number) => `${row}:${col}`;
/** Identifies a lesson date across years, like lesson_key() on the server */
const lessonKey = (l: { date_iso: string | null; date_label: string }) =>
  (l.date_iso || l.date_label).slice(0, 32);

interface Props {
  target: GradebookTarget;
  autofillEnabled: boolean;
  onClose: () => void;
  /** After a save, a new tab binding or an ignored date (refresh the reminders) */
  onSaved?: () => void;
  /** Switch to the lesson's schedule settings (time, cover, LMS ID) */
  onOpenSlotSettings?: () => void;
}

export const GradebookModal: React.FC<Props> = ({ target, autofillEnabled, onClose, onSaved, onOpenSlotSettings }) => {
  const uid = useId();
  const [view, setView] = useState<GradebookViewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [saving, setSaving] = useState(false);
  const [edits, setEdits] = useState<Record<string, CellEdit>>({});
  const [topicEdits, setTopicEdits] = useState<Record<number, { topic: string; source: Source }>>({});
  const [start, setStart] = useState(0);
  const [cursor, setCursor] = useState<Cursor>(null);
  const [bindChoice, setBindChoice] = useState('');
  const [showAutofill, setShowAutofill] = useState(false);
  const [afBusy, setAfBusy] = useState(false);
  // The grid is rebuilt from the server's answer afterwards: an edit made meanwhile would be lost
  const busy = saving || loading || afBusy;
  const gridRef = useRef<HTMLDivElement | null>(null);

  const load = useCallback(
    async (refresh = false, keepPosition = false) => {
      setLoading(true);
      setError('');
      try {
        const qs = new URLSearchParams({ course_name: target.course_name });
        if (target.target_date) qs.set('target_date', target.target_date);
        if (refresh) qs.set('refresh', 'true');
        const v = await apiFetch<GradebookViewResponse>(`/api/gradebook/lesson-view?${qs.toString()}`);
        setView(v);
        setEdits({});
        setTopicEdits({});
        setBindChoice(v.sheet_tab && v.tabs.some((t) => t.title === v.sheet_tab) ? v.sheet_tab : v.suggested_tab || '');
        if (v.tab && !keepPosition) {
          const focus = Math.max(0, v.focus_index ?? 0);
          const n = v.tab.lessons.length;
          // the focused lesson sits near the right edge, with earlier lessons to its left
          setStart(Math.max(0, Math.min(focus - (WINDOW - 2), n - WINDOW)));
          const lesson = v.tab.lessons[focus];
          const first = v.tab.students[0];
          setCursor(lesson && first ? { row: first.row_idx, col: lesson.class_col, kind: 'class' } : null);
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Не вдалося завантажити журнал');
      } finally {
        setLoading(false);
      }
    },
    [target.course_name, target.target_date]
  );

  useEffect(() => {
    void load();
  }, [load]);

  const tab = view?.tab ?? null;
  const lessons = useMemo(() => tab?.lessons ?? [], [tab]);
  const students = useMemo(() => tab?.students ?? [], [tab]);
  const today = view?.today || '';
  const ignored = useMemo(() => new Set(view?.ignored_dates || []), [view]);
  const debtsByCol = useMemo(() => {
    const m = new Map<number, string>();
    for (const d of view?.debts || []) m.set(d.class_col, d.message);
    return m;
  }, [view]);

  const allSub: SubCol[] = useMemo(
    () =>
      lessons.flatMap((lesson, lessonIdx) => [
        { lesson, lessonIdx, kind: 'class' as Kind },
        ...(lesson.extra_col != null ? [{ lesson, lessonIdx, kind: 'extra' as Kind }] : []),
      ]),
    [lessons]
  );
  const visible = lessons.slice(start, start + WINDOW);
  const visibleSub = allSub.filter((s) => s.lessonIdx >= start && s.lessonIdx < start + WINDOW);

  const baseCell = (st: GradebookStudentRow, col: number): GradebookCell => st.cells[String(col)] ?? EMPTY_CELL;

  const effective = (st: GradebookStudentRow, col: number) => {
    const b = baseCell(st, col);
    const e = edits[key(st.row_idx, col)];
    return {
      attended: e?.attended ?? b.attended,
      class_grade: e && 'class_grade' in e ? (e.class_grade ?? null) : b.class_grade,
      class_raw: e && 'class_grade' in e ? '' : b.class_raw,
      extra_grade: e && 'extra_grade' in e ? (e.extra_grade ?? null) : b.extra_grade,
      extra_raw: e && 'extra_grade' in e ? '' : b.extra_raw,
      edit: e,
    };
  };

  /** Merges a change into the pending edits; fields equal to the sheet are dropped. */
  const applyPatch = (
    acc: Record<string, CellEdit>,
    st: GradebookStudentRow,
    col: number,
    patch: Omit<CellEdit, 'source'>,
    source: Source
  ) => {
    const k = key(st.row_idx, col);
    const b = baseCell(st, col);
    const next: CellEdit = { ...(acc[k] || { source }), ...patch, source };
    if (next.attended !== undefined && next.attended === b.attended) delete next.attended;
    if ('class_grade' in next && next.class_grade === b.class_grade && !b.class_raw) delete next.class_grade;
    if ('extra_grade' in next && next.extra_grade === b.extra_grade && !b.extra_raw) delete next.extra_grade;
    const changed = next.attended !== undefined || 'class_grade' in next || 'extra_grade' in next;
    const out = { ...acc };
    if (changed) out[k] = next;
    else delete out[k];
    return out;
  };

  const patchCell = (st: GradebookStudentRow, col: number, patch: Omit<CellEdit, 'source'>) => {
    if (!busy) setEdits((prev) => applyPatch(prev, st, col, patch, 'manual'));
  };

  const topicValue = (l: GradebookLessonColumn) => topicEdits[l.class_col]?.topic ?? l.topic;
  const changedTopics = lessons.filter((l) => topicValue(l).trim() !== l.topic.trim());
  const dirtyCount = Object.keys(edits).length + changedTopics.length;

  const setTopic = (l: GradebookLessonColumn, topic: string, source: Source = 'manual') => {
    if (!busy) setTopicEdits((prev) => ({ ...prev, [l.class_col]: { topic, source } }));
  };

  const suggestion = (l: GradebookLessonColumn) => (l.date_iso ? view?.topic_suggestions?.[l.date_iso] : undefined);
  const lessonsWithSuggestion = lessons.filter((l) => !topicValue(l).trim() && suggestion(l));

  // --- navigation ---------------------------------------------------------------------------
  const ensureVisible = (lessonIdx: number) => {
    setStart((s) => {
      if (lessonIdx < s) return lessonIdx;
      if (lessonIdx >= s + WINDOW) return lessonIdx - WINDOW + 1;
      return s;
    });
  };

  const moveH = (delta: number) => {
    if (!cursor || !allSub.length) return;
    const idx = allSub.findIndex((s) => s.lesson.class_col === cursor.col && s.kind === cursor.kind);
    const next = allSub[Math.max(0, Math.min(allSub.length - 1, (idx < 0 ? 0 : idx) + delta))];
    setCursor({ ...cursor, col: next.lesson.class_col, kind: next.kind });
    ensureVisible(next.lessonIdx);
  };

  const moveV = (delta: number) => {
    if (!cursor) return;
    const idx = students.findIndex((s) => s.row_idx === cursor.row);
    const next = students[Math.max(0, Math.min(students.length - 1, idx + delta))];
    if (next) setCursor({ ...cursor, row: next.row_idx });
  };

  const shiftWindow = (delta: number) => {
    const s = Math.max(0, Math.min(Math.max(0, lessons.length - WINDOW), start + delta));
    setStart(s);
    if (cursor) {
      const li = lessons.findIndex((l) => l.class_col === cursor.col);
      if (li < s || li >= s + WINDOW) {
        const l = lessons[li < s ? s : Math.min(lessons.length - 1, s + WINDOW - 1)];
        if (l) setCursor({ ...cursor, col: l.class_col, kind: 'class' });
      }
    }
  };

  const onGridKey = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.target !== gridRef.current || !cursor) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return; // browser shortcuts: Cmd+0, Ctrl+1...
    const st = students.find((s) => s.row_idx === cursor.row);
    if (!st) return;
    const eff = effective(st, cursor.col);
    const k = e.key;
    let handled = true;
    if (k === 'ArrowLeft') moveH(-1);
    else if (k === 'ArrowRight') moveH(1);
    else if (k === 'ArrowUp') moveV(-1);
    else if (k === 'ArrowDown' || k === 'Enter') moveV(1);
    else if (k === 'Tab') moveH(e.shiftKey ? -1 : 1);
    else if (/^[1-5]$/.test(k)) {
      const g = Number(k);
      patchCell(st, cursor.col, cursor.kind === 'class' ? { class_grade: g, attended: true } : { extra_grade: g });
      if (!busy) moveV(1);
    } else if (k === ' ') {
      patchCell(st, cursor.col, { attended: !eff.attended });
    } else if (k === 'Backspace' || k === 'Delete' || k === '0') {
      patchCell(st, cursor.col, cursor.kind === 'class' ? { class_grade: null } : { extra_grade: null });
    } else handled = false;
    if (handled) e.preventDefault();
  };

  const focusCell = (st: GradebookStudentRow, col: number, kind: Kind) => {
    setCursor({ row: st.row_idx, col, kind });
    gridRef.current?.focus();
  };

  // --- actions ------------------------------------------------------------------------------
  const close = () => {
    if (dirtyCount > 0 && !window.confirm(`Є незбережені зміни (${dirtyCount}). Закрити без збереження?`)) return;
    onClose();
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  /** The unsaved grid edits in the API's format */
  const pendingCells = () => {
    const studentsByRow = new Map(students.map((s) => [s.row_idx, s]));
    return Object.entries(edits).map(([k, e]) => {
      const [row, col] = k.split(':').map(Number);
      const body: Record<string, unknown> = {
        row_idx: row,
        class_col: col,
        date_label: lessons.find((l) => l.class_col === col)?.date_label || '',
        student_name: studentsByRow.get(row)?.name || '',
      };
      if (e.attended !== undefined) body.attended = e.attended;
      if ('class_grade' in e) body.class_grade = e.class_grade ?? null;
      if ('extra_grade' in e) body.extra_grade = e.extra_grade ?? null;
      return body;
    });
  };

  const save = async () => {
    if (!tab || dirtyCount === 0 || busy) return;
    setSaving(true);
    setError('');
    try {
      const cell_updates = pendingCells();
      const topic_updates = changedTopics.map((l) => ({ class_col: l.class_col, date_label: l.date_label, topic: topicValue(l).trim() }));
      await apiFetch('/api/gradebook/tabs/update', {
        method: 'POST',
        body: JSON.stringify({ course_name: target.course_name, sheet_tab: tab.title, topic_updates, cell_updates }),
      });
      setNotice(`Збережено в Google Sheets: ${dirtyCount}`);
      onSaved?.();
      await load(false, true);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не вдалося зберегти');
    } finally {
      setSaving(false);
    }
  };

  const bindTab = async (title: string) => {
    if (dirtyCount > 0 && !window.confirm('Незбережені зміни буде втрачено. Змінити вкладку?')) return;
    setError('');
    try {
      await apiFetch('/api/gradebook/course-tab', {
        method: 'PUT',
        body: JSON.stringify({ course_name: target.course_name, sheet_tab: title }),
      });
      onSaved?.();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не вдалося прив'язати вкладку");
    }
  };

  const toggleIgnore = async (l: GradebookLessonColumn) => {
    if (!tab) return;
    const isIgnored = ignored.has(lessonKey(l));
    try {
      const qs = new URLSearchParams({ sheet_tab: tab.title, lesson_key: lessonKey(l) });
      const res = await apiFetch<{ ignored_dates: string[] }>(
        isIgnored ? `/api/gradebook/ignore-date?${qs.toString()}` : '/api/gradebook/ignore-date',
        isIgnored
          ? { method: 'DELETE' }
          : { method: 'POST', body: JSON.stringify({ sheet_tab: tab.title, lesson_key: lessonKey(l) }) }
      );
      setView((v) =>
        v
          ? {
              ...v,
              ignored_dates: res.ignored_dates,
              debts: isIgnored ? v.debts : (v.debts || []).filter((d) => lessonKey(d) !== lessonKey(l)),
            }
          : v
      );
      onSaved?.();
      if (isIgnored) {
        // Only the debts: a full reload would drop the unsaved grades
        const fresh = await apiFetch<GradebookViewResponse>(
          `/api/gradebook/lesson-view?${new URLSearchParams({ course_name: target.course_name, with_topics: 'false' }).toString()}`
        );
        setView((v) => (v ? { ...v, debts: fresh.debts } : v));
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не вдалося змінити позначку');
    }
  };

  // --- autofill ----------------------------------------------------------------
  const pastLessons = lessons.filter((l) => l.date_iso && today && l.date_iso <= today);
  const [afDates, setAfDates] = useState<Set<string>>(new Set());
  const [afMarkAll, setAfMarkAll] = useState(false);
  const [afExtra, setAfExtra] = useState(false);
  const [afTopics, setAfTopics] = useState(true);

  const openAutofill = () => {
    const debtDates = (view?.debts || []).map((d) => d.date_iso).filter((d): d is string => Boolean(d));
    const focus = lessons[view?.focus_index ?? -1]?.date_iso;
    setAfDates(new Set(debtDates.length ? debtDates : focus ? [focus] : []));
    setShowAutofill(true);
  };

  const generatePreview = async () => {
    if (!tab || afDates.size === 0 || busy) return;
    setAfBusy(true);
    setError('');
    try {
      const res = await apiFetch<GradebookAutofillPreviewResponse>('/api/gradebook/autofill-preview', {
        method: 'POST',
        body: JSON.stringify({
          sheet_tab: tab.title,
          course_name: target.course_name,
          lms_course_id: view?.lms_course_id || '',
          lesson_dates: Array.from(afDates),
          mark_all_present_if_unmarked: afMarkAll,
          fill_extra: afExtra,
          fill_topics: afTopics,
          default_grade: 5,
          pending_edits: pendingCells(),
        }),
      });
      // Whatever the teacher has already entered here wins.
      // Editing is locked while the preview is built, so `edits` and `topicEdits` are current.
      const byRow = new Map(students.map((s) => [s.row_idx, s]));
      const byCol = new Map(lessons.map((l) => [l.class_col, l]));
      let acc = edits;
      let cellCount = 0;
      for (const p of res.cell_proposals) {
        const st = byRow.get(p.row_idx);
        // the sheet changed since it was opened: this row or column is now something else
        if (!st || st.name !== p.student_name || byCol.get(p.class_col)?.date_label !== p.date_label) continue;
        const mine = edits[key(p.row_idx, p.class_col)];
        if (mine?.attended === false) continue;
        const patch: Omit<CellEdit, 'source'> = {};
        if (p.attended !== undefined && mine?.attended === undefined) patch.attended = p.attended;
        if (p.class_grade !== undefined && !(mine && 'class_grade' in mine)) patch.class_grade = p.class_grade;
        if (p.extra_grade !== undefined && !(mine && 'extra_grade' in mine)) patch.extra_grade = p.extra_grade;
        if (Object.keys(patch).length === 0) continue;
        acc = applyPatch(acc, st, p.class_col, { ...patch, comment: p.comment ?? null }, p.source || 'autofill');
        cellCount += 1;
      }
      setEdits(acc);
      const topics = res.topic_proposals.filter((t) => {
        const l = byCol.get(t.class_col);
        return l && l.date_label === t.date_label && !topicValue(l).trim();
      });
      setTopicEdits((prev) => ({
        ...prev,
        ...Object.fromEntries(topics.map((t) => [t.class_col, { topic: t.topic, source: 'autofill' as Source }])),
      }));
      const firstIdx = lessons.findIndex((l) => l.date_iso && afDates.has(l.date_iso));
      if (firstIdx >= 0) ensureVisible(firstIdx);
      setNotice(
        `Прев'ю: клітинок ${cellCount}, тем ${topics.length}. Перевірте (фіолетова рамка) і натисніть «Зберегти».`
      );
      setShowAutofill(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не вдалося згенерувати прев'ю");
    } finally {
      setAfBusy(false);
    }
  };

  // --- render -------------------------------------------------------------------------------
  const ring = (e: CellEdit | undefined) =>
    e ? (e.source === 'manual' ? 'ring-1 ring-sky-400' : 'ring-2 ring-violet-400') : '';

  const gradeText = (g: number | null, raw: string) => (g != null ? String(g) : raw || '');

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-3 backdrop-blur-sm sm:p-5">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${uid}-title`}
        className="flex max-h-[94vh] w-full max-w-6xl flex-col rounded-2xl border border-slate-800 bg-slate-900 shadow-2xl"
      >
        {/* Header */}
        {/* The close button stays in the corner even when the toolbar wraps to a second line */}
        <div className="relative flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 py-3.5 pl-5 pr-14">
          <button
            type="button"
            onClick={close}
            aria-label="Закрити"
            className="absolute right-4 top-3.5 rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
          <X className="h-5 w-5" />
          </button>
          <div className="flex min-w-0 items-center gap-2.5">
            <FileSpreadsheet className="h-5 w-5 shrink-0 text-emerald-400" />
            <div className="min-w-0">
              <h3 id={`${uid}-title`} className="truncate text-base font-bold text-white">
                Журнал: {target.course_name}
              </h3>
              {view?.spreadsheet_title && (
                <div className="truncate text-[11px] text-slate-400">Google Таблиця «{view.spreadsheet_title}»</div>
              )}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {autofillEnabled && tab && (
              <button
                type="button"
                onClick={() => (showAutofill ? setShowAutofill(false) : openAutofill())}
                className="inline-flex items-center gap-1.5 rounded-lg border border-violet-500/40 bg-violet-500/15 px-2.5 py-1.5 text-[11px] font-semibold text-violet-200 hover:bg-violet-500/25"
              >
                <Sparkles className="h-3.5 w-3.5" />
                Авторозставляння
              </button>
            )}
            {view?.spreadsheet_url && (
              <a
                href={view.spreadsheet_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-[11px] text-slate-200 hover:bg-slate-800"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                Відкрити таблицю
              </a>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                if (dirtyCount > 0 && !window.confirm('Незбережені зміни буде втрачено. Оновити?')) return;
                void load(true, true);
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-[11px] text-slate-200 hover:bg-slate-800"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Оновити
            </button>
            {onOpenSlotSettings && (
              <button
                type="button"
                onClick={() => {
                  if (dirtyCount > 0 && !window.confirm('Незбережені зміни буде втрачено. Перейти до налаштувань слоту?'))
                    return;
                  onOpenSlotSettings();
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-[11px] text-slate-200 hover:bg-slate-800"
              >
                <SettingsIcon className="h-3.5 w-3.5" />
                Слот
              </button>
            )}
          </div>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto px-5 py-4">
          {error && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">{error}</div>
          )}
          {notice && !error && (
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
              {notice}
            </div>
          )}
          {loading && !view && <div className="py-10 text-center text-sm text-slate-400">Читаю Google Таблицю…</div>}

          {/* Not bound yet: pick the tab */}
          {view && !view.tab_bound && (
            <div className="space-y-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4">
              <div className="text-sm text-amber-100">
                {view.sheet_tab
                  ? `Вкладку «${view.sheet_tab}» не знайдено в таблиці. Оберіть іншу.`
                  : "Курс ще не прив'язано до вкладки журналу."}
              </div>
              {!view.has_slots ? (
                <div className="text-xs text-amber-200">
                  Курсу «{target.course_name}» немає в розкладі — спершу додайте його в Розклад.
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Вкладка журналу для курсу"
                    value={bindChoice}
                    onChange={(e) => setBindChoice(e.target.value)}
                    className="min-w-[260px] rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white"
                  >
                    <option value="">— оберіть вкладку —</option>
                    {view.tabs.map((t) => (
                      <option key={t.title} value={t.title}>
                        {t.title}
                        {t.title === view.suggested_tab ? ' (схоже)' : ''}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    disabled={!bindChoice}
                    onClick={() => void bindTab(bindChoice)}
                    className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-40"
                  >
                    Прив&apos;язати
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Autofill panel */}
          {showAutofill && autofillEnabled && tab && (
            <div className="space-y-3 rounded-xl border border-violet-500/40 bg-violet-500/10 p-4">
              <div className="text-sm font-semibold text-violet-100">✨ Авторозставляння за декілька занять</div>
              <div className="text-[11px] text-violet-200/80">
                Бал кожного учня — його середній бал у цій вкладці (або 5, якщо оцінок ще немає). Нічого не пишеться в
                таблицю, доки ви не натиснете «Зберегти».
              </div>
              <div className="flex flex-wrap gap-1.5">
                {pastLessons.length === 0 && <span className="text-xs text-slate-400">Немає минулих занять.</span>}
                {pastLessons.map((l) => {
                  const iso = l.date_iso as string;
                  const on = afDates.has(iso);
                  return (
                    <label
                      key={l.class_col}
                      className={`inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2 py-1 text-[11px] ${
                        on ? 'border-violet-400 bg-violet-500/25 text-white' : 'border-slate-700 text-slate-300'
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={on}
                        onChange={() =>
                          setAfDates((prev) => {
                            const n = new Set(prev);
                            if (n.has(iso)) n.delete(iso);
                            else n.add(iso);
                            return n;
                          })
                        }
                        className="h-3 w-3"
                      />
                      {l.date_label}
                      {debtsByCol.has(l.class_col) && <span className="text-amber-300">•</span>}
                    </label>
                  );
                })}
              </div>
              <div className="space-y-1.5 text-xs text-slate-200">
                <label className="flex items-start gap-2">
                  <input type="checkbox" checked={afMarkAll} onChange={(e) => setAfMarkAll(e.target.checked)} className="mt-0.5" />
                  Якщо на вибраній даті присутність ще не відмічена — відмітити всіх присутніми (зелений + оцінка)
                </label>
                <label className="flex items-start gap-2">
                  <input type="checkbox" checked={afExtra} onChange={(e) => setAfExtra(e.target.checked)} className="mt-0.5" />
                  Також заповнити extra присутнім учням
                </label>
                <label className="flex items-start gap-2">
                  <input type="checkbox" checked={afTopics} onChange={(e) => setAfTopics(e.target.checked)} className="mt-0.5" />
                  Автоматично підтягнути порожні теми з LMS
                </label>
              </div>
              <button
                type="button"
                disabled={busy || afDates.size === 0}
                onClick={() => void generatePreview()}
                className="rounded-lg bg-violet-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-violet-500 disabled:opacity-40"
              >
                {afBusy ? 'Генерую…' : "Згенерувати прев'ю"}
              </button>
            </div>
          )}

          {tab && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    aria-label="Попередні заняття"
                    disabled={start === 0}
                    onClick={() => shiftWindow(-1)}
                    className="rounded-lg border border-slate-700 p-1 text-slate-300 hover:bg-slate-800 disabled:opacity-30"
                  >
                    <ChevronLeft className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    aria-label="Наступні заняття"
                    disabled={start + WINDOW >= lessons.length}
                    onClick={() => shiftWindow(1)}
                    className="rounded-lg border border-slate-700 p-1 text-slate-300 hover:bg-slate-800 disabled:opacity-30"
                  >
                    <ChevronRight className="h-4 w-4" />
                  </button>
                  <span className="text-[11px] text-slate-400">
                    Заняття {lessons.length ? start + 1 : 0}–{Math.min(start + WINDOW, lessons.length)} з {lessons.length}
                  </span>
                </div>
                {lessonsWithSuggestion.length > 0 && (
                  <button
                    type="button"
                    onClick={() => lessonsWithSuggestion.forEach((l) => setTopic(l, suggestion(l) as string, 'autofill'))}
                    className="inline-flex items-center gap-1 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-2.5 py-1 text-[11px] text-indigo-200 hover:bg-indigo-500/25"
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    Теми з LMS ({lessonsWithSuggestion.length})
                  </button>
                )}
              </div>

              {lessons.length === 0 && (
                <div className="rounded-xl border border-slate-800 p-4 text-xs text-slate-400">
                  У вкладці не знайдено колонок «class» / «extra».
                </div>
              )}

              {/* The grid: one focusable element, cells are driven by the keyboard */}
              <div
                ref={gridRef}
                role="grid"
                tabIndex={0}
                aria-label="Оцінки учнів"
                onKeyDown={onGridKey}
                className="overflow-x-auto rounded-xl border border-slate-800 outline-none focus:ring-2 focus:ring-indigo-500/50"
              >
                <table className="w-full border-collapse text-xs">
                  <thead>
                    <tr className="bg-slate-950/80">
                      <th rowSpan={3} className="w-8 border-b border-slate-800 px-2 text-slate-400">
                        №
                      </th>
                      <th rowSpan={3} className="min-w-[180px] border-b border-slate-800 px-2 text-left text-slate-300">
                        ПІБ учня
                      </th>
                      <th rowSpan={3} className="w-16 border-b border-slate-800 px-2 text-slate-400" title="Загальний бал (формула в таблиці)">
                        Бал
                      </th>
                      {visible.map((l) => {
                        const isIgnored = ignored.has(lessonKey(l));
                        const future = Boolean(l.date_iso && today && l.date_iso > today);
                        const debt = debtsByCol.get(l.class_col);
                        return (
                          <th
                            key={l.class_col}
                            colSpan={l.extra_col != null ? 2 : 1}
                            className={`border-b border-l border-slate-800 px-1.5 pt-1.5 ${future ? 'opacity-60' : ''}`}
                          >
                            <div className="flex items-center justify-center gap-1">
                              <span
                                className={`font-mono font-semibold ${
                                  l.date_iso === target.target_date ? 'text-indigo-300' : 'text-slate-100'
                                } ${isIgnored ? 'line-through opacity-60' : ''}`}
                                title={formatIsoDate(l.date_iso)}
                              >
                                {l.date_label}
                              </span>
                              {debt && !isIgnored && (
                                <span className="h-2 w-2 rounded-full bg-amber-400" title={`Борг: ${debt}`} />
                              )}
                              {!future && (
                                <button
                                  type="button"
                                  onClick={() => void toggleIgnore(l)}
                                  title={isIgnored ? 'Повернути урок у перевірку' : 'Урок не проводився (скасовано / вихідний)'}
                                  aria-label={isIgnored ? `Повернути урок ${l.date_label}` : `Урок ${l.date_label} не проводився`}
                                  className={`rounded p-0.5 ${isIgnored ? 'text-amber-300' : 'text-slate-500 hover:text-slate-200'}`}
                                >
                                  <Ban className="h-3 w-3" />
                                </button>
                              )}
                            </div>
                          </th>
                        );
                      })}
                    </tr>
                    <tr className="bg-slate-950/80">
                      {visible.map((l) => {
                        const te = topicEdits[l.class_col];
                        const sug = suggestion(l);
                        return (
                          <th
                            key={l.class_col}
                            colSpan={l.extra_col != null ? 2 : 1}
                            className="border-l border-slate-800 px-1.5 pb-1.5 font-normal"
                          >
                            <input
                              aria-label={`Тема уроку ${l.date_label}`}
                              value={topicValue(l)}
                              readOnly={busy}
                              placeholder={sug ? `LMS: ${sug}` : 'Тема уроку'}
                              onChange={(e) => setTopic(l, e.target.value)}
                              className={`w-full min-w-[120px] rounded-md border bg-slate-950 px-1.5 py-1 text-[11px] text-white ${
                                te && topicValue(l).trim() !== l.topic.trim()
                                  ? te.source === 'manual'
                                    ? 'border-sky-400'
                                    : 'border-violet-400'
                                  : 'border-slate-700'
                              }`}
                            />
                            {!topicValue(l).trim() && sug && (
                              <button
                                type="button"
                                onClick={() => setTopic(l, sug, 'autofill')}
                                className="mt-0.5 text-[10px] text-indigo-300 hover:text-indigo-200"
                              >
                                ✨ З LMS
                              </button>
                            )}
                          </th>
                        );
                      })}
                    </tr>
                    <tr className="bg-slate-950/80 text-[10px] uppercase text-slate-500">
                      {visibleSub.map((s) => (
                        <th
                          key={`${s.lesson.class_col}-${s.kind}`}
                          className={`border-b border-slate-800 px-1 pb-1 ${s.kind === 'class' ? 'border-l' : ''}`}
                        >
                          {s.kind}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {students.map((st) => (
                      <tr key={st.row_idx} className="border-b border-slate-800/60 hover:bg-slate-800/20">
                        <td className="px-2 py-1 text-center text-slate-500">{st.number}</td>
                        <td className="truncate px-2 py-1 text-slate-100" title={st.name}>
                          {st.name}
                        </td>
                        <td className="px-2 py-1 text-center font-mono text-slate-300" title={st.average != null ? `Середній бал: ${st.average}` : undefined}>
                          {st.total_score}
                        </td>
                        {visibleSub.map((s) => {
                          const eff = effective(st, s.lesson.class_col);
                          const focused =
                            cursor?.row === st.row_idx && cursor.col === s.lesson.class_col && cursor.kind === s.kind;
                          const isClass = s.kind === 'class';
                          const text = isClass ? gradeText(eff.class_grade, eff.class_raw) : gradeText(eff.extra_grade, eff.extra_raw);
                          const fieldEdited = eff.edit && (isClass ? eff.edit.attended !== undefined || 'class_grade' in eff.edit : 'extra_grade' in eff.edit);
                          return (
                            <td
                              key={`${s.lesson.class_col}-${s.kind}`}
                              className={`p-0.5 text-center ${isClass ? 'border-l border-slate-800' : ''}`}
                            >
                              <button
                                type="button"
                                tabIndex={-1}
                                onClick={() => focusCell(st, s.lesson.class_col, s.kind)}
                                onDoubleClick={() => isClass && patchCell(st, s.lesson.class_col, { attended: !eff.attended })}
                                title={
                                  eff.edit?.comment ||
                                  (isClass ? 'Пробіл / подвійний клік — присутність; 1–5 — оцінка' : 'extra (ДЗ): 1–5')
                                }
                                className={`h-7 w-10 rounded-md border font-mono text-xs ${
                                  isClass && eff.attended
                                    ? 'border-emerald-500/60 bg-emerald-600/35 text-white'
                                    : 'border-slate-800 bg-slate-950/60 text-slate-200'
                                } ${(isClass ? eff.class_raw : eff.extra_raw) ? 'italic text-amber-300' : ''} ${
                                  fieldEdited ? ring(eff.edit) : ''
                                } ${focused ? 'outline outline-2 outline-offset-1 outline-white' : ''}`}
                              >
                                {text}
                              </button>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {students.length === 0 && lessons.length > 0 && (
                <div className="text-xs text-slate-400">У вкладці немає учнів (колонка C «ПІБ учня» порожня).</div>
              )}
            </>
          )}
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 px-5 py-3">
          <div className="text-[11px] leading-relaxed text-slate-500">
            <kbd className="text-slate-300">← → ↑ ↓</kbd> / <kbd className="text-slate-300">Tab</kbd> — рух ·{' '}
            <kbd className="text-slate-300">1–5</kbd> — оцінка · <kbd className="text-slate-300">Пробіл</kbd> — присутність ·{' '}
            <kbd className="text-slate-300">Del / 0</kbd> — очистити · <kbd className="text-slate-300">Enter</kbd> — вниз
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={close}
              className="rounded-xl border border-slate-700 px-3.5 py-2 text-xs text-slate-200 hover:bg-slate-800"
            >
              Закрити
            </button>
            <button
              type="button"
              disabled={busy || dirtyCount === 0}
              onClick={() => void save()}
              className="rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-40"
            >
              {saving ? 'Зберігаю…' : `Зберегти зміни (${dirtyCount})`}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
