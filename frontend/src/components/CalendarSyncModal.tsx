import React, { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Ban,
  Calendar,
  Check,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  Sparkles,
  X,
} from 'lucide-react';
import { apiFetch } from '../lib/api';
import type {
  CalendarRemovedSlot,
  CalendarSyncPreviewItem,
  CalendarSyncPreviewResponse,
  LmsCourseOption,
  ThumbnailItem,
} from '../lib/types';

const DAY_LABELS_UK: Record<string, string> = {
  Monday: 'Пн',
  Tuesday: 'Вт',
  Wednesday: 'Ср',
  Thursday: 'Чт',
  Friday: 'Пт',
  Saturday: 'Сб',
  Sunday: 'Нд',
};

interface EditableSyncRow extends CalendarSyncPreviewItem {
  include_in_schedule: boolean;
}

interface CalendarSyncModalProps {
  thumbnails: ThumbnailItem[];
  onClose: () => void;
  onApplied: (summaryMsg: string) => Promise<void>;
}

export const CalendarSyncModal: React.FC<CalendarSyncModalProps> = ({
  thumbnails,
  onClose,
  onApplied,
}) => {
  const [weekOffset, setWeekOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState('');
  const [previewMeta, setPreviewMeta] = useState<Omit<CalendarSyncPreviewResponse, 'items' | 'removed_slots'> | null>(
    null
  );
  const [rows, setRows] = useState<EditableSyncRow[]>([]);
  const [lmsCourses, setLmsCourses] = useState<LmsCourseOption[]>([]);
  const [showUnchanged, setShowUnchanged] = useState(false);
  // Slots whose calendar series has ended; `remove` = the teacher agrees to delete it on apply
  const [removedSlots, setRemovedSlots] = useState<(CalendarRemovedSlot & { remove: boolean })[]>([]);

  // Paging weeks quickly starts several requests: only the latest one may fill the table
  const latestRequest = useRef(0);
  const fetchPreview = async (offset: number, useAi = true) => {
    const requestId = ++latestRequest.current;
    setLoading(true);
    setError('');
    try {
      const res = await apiFetch<CalendarSyncPreviewResponse>('/api/calendar/sync-preview', {
        method: 'POST',
        body: JSON.stringify({ week_offset: offset, use_ai: useAi }),
      });
      if (requestId !== latestRequest.current) return;
      const { items, removed_slots, ...meta } = res;
      setPreviewMeta(meta);
      setRemovedSlots((removed_slots || []).map((s) => ({ ...s, remove: true })));
      setLmsCourses(res.lms_courses || []);
      setRows(
        (items || []).map((it) => ({
          ...it,
          include_in_schedule: !it.is_ignored && !it.is_moved_once,
        }))
      );
    } catch (err) {
      if (requestId !== latestRequest.current) return;
      setError(err instanceof Error ? err.message : 'Помилка завантаження подій із Google Calendar');
    } finally {
      if (requestId === latestRequest.current) setLoading(false);
    }
  };

  useEffect(() => {
    void fetchPreview(weekOffset, true);
  }, [weekOffset]);

  /**
   * Updates course mapping fields across ALL occurrences in the week with the same `alias_key`
   * (e.g. editing Monday's "Roblox Studio 1.0" automatically updates Wednesday's too!).
   */
  const updateSharedAliasField = <
    K extends 'course_name' | 'lms_course_id' | 'thumbnail_id' | 'color' | 'is_ignored'
  >(
    aliasKey: string,
    field: K,
    value: EditableSyncRow[K]
  ) => {
    setRows((prev) =>
      prev.map((r) => {
        if (r.alias_key !== aliasKey) return r;
        const next: EditableSyncRow = { ...r, [field]: value, unchanged: false };
        if (field === 'is_ignored') {
          next.include_in_schedule = !value;
        }
        if (field === 'lms_course_id') {
          const found = lmsCourses.find((c) => c.id === String(value));
          next.lms_course_name = found ? found.name : null;
        }
        return next;
      })
    );
  };

  const toggleSingleSlotInclude = (idx: number, checked: boolean) => {
    setRows((prev) =>
      prev.map((r, i) => (i === idx ? { ...r, include_in_schedule: checked } : r))
    );
  };

  const handleApply = async () => {
    setApplying(true);
    setError('');
    try {
      const res = await apiFetch<{
        aliases_saved: number;
        slots_created: number;
        slots_updated: number;
        slots_deleted: number;
        ignored: number;
      }>('/api/calendar/sync-apply', {
        method: 'POST',
        body: JSON.stringify({
          delete_slot_ids: removedSlots.filter((s) => s.remove).map((s) => s.slot_id),
          items: rows.map((r) => ({
            raw_title: r.raw_title,
            series_id: r.series_id,
            school_day_of_week: r.school_day_of_week,
            school_start_time: r.school_start_time,
            duration_minutes: r.duration_minutes,
            is_ignored: r.is_ignored,
            include_in_schedule: r.include_in_schedule,
            is_moved_once: r.is_moved_once,
            course_name: r.course_name.trim(),
            lms_course_id: r.lms_course_id.trim(),
            thumbnail_id: r.thumbnail_id,
            color: r.color,
          })),
        }),
      });
      await onApplied(
        `Синхронізовано з Google Calendar: створено уроків — ${res.slots_created}, оновлено — ${res.slots_updated}, видалено — ${res.slots_deleted}, збережено еліасів — ${res.aliases_saved}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Помилка збереження розкладу');
    } finally {
      setApplying(false);
    }
  };

  const renderMethodBadge = (method: CalendarSyncPreviewItem['match_method']) => {
    switch (method) {
      case 'alias':
        return (
          <span className="rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
            Еліас ✓
          </span>
        );
      case 'existing_slot':
        return (
          <span className="rounded-full border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 text-[10px] font-semibold text-sky-300">
            З розкладу ✓
          </span>
        );
      case 'ai':
        return (
          <span className="inline-flex items-center gap-1 rounded-full border border-violet-500/40 bg-violet-500/15 px-2 py-0.5 text-[10px] font-semibold text-violet-300">
            <Sparkles className="h-2.5 w-2.5" />
            Gemini AI
          </span>
        );
      default:
        return (
          <span className="rounded-full border border-slate-700 bg-slate-800 px-2 py-0.5 text-[10px] font-medium text-slate-300">
            Авто-парсер
          </span>
        );
    }
  };

  // Unchanged rows stay in `rows` and are still sent on apply (a no-op for them); they are only hidden.
  const unchangedCount = rows.filter((r) => r.unchanged).length;
  const deleteCount = removedSlots.filter((s) => s.remove).length;
  const activeLessonCount = rows.filter((r) => !r.is_ignored && r.include_in_schedule && !r.unchanged).length;
  const ignoredCount = rows.filter((r) => r.is_ignored && !r.unchanged).length;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-3 sm:p-5 backdrop-blur-sm">
      <div className="flex max-h-[92vh] w-full max-w-6xl flex-col rounded-2xl border border-slate-800 bg-slate-900 shadow-2xl">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 px-6 py-4">
          <div>
            <div className="flex items-center gap-2">
              <Calendar className="h-5 w-5 text-indigo-400" />
              <h3 className="text-lg font-bold text-white">
                Синхронізація з Google Calendar
                {previewMeta?.calendar_name ? (
                  <span className="ml-2 rounded-lg bg-indigo-500/15 px-2.5 py-0.5 text-xs font-semibold text-indigo-300">
                    {previewMeta.calendar_name}
                  </span>
                ) : null}
              </h3>
            </div>
            <p className="mt-0.5 text-xs text-slate-400">
              Перевірте підібрані назви для YouTube та курси з SendPulse LMS. Збережені відповідності
              запам&apos;ятаються в базі еліасів і працюватимуть автоматично (зокрема для переносів!).
            </p>
          </div>

          <div className="flex items-center gap-2">
            {/* Week switcher */}
            <div className="inline-flex items-center rounded-xl border border-slate-800 bg-slate-950 p-1 text-xs">
              <button
                type="button"
                disabled={loading}
                onClick={() => setWeekOffset((w) => w - 1)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white disabled:opacity-40"
                title="Попередній тиждень"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={() => setWeekOffset(0)}
                className="px-2.5 py-1 font-mono text-xs text-slate-200 hover:text-white"
              >
                {previewMeta ? `${previewMeta.week_start} – ${previewMeta.week_end}` : 'Цей тиждень'}
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={() => setWeekOffset((w) => w + 1)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white disabled:opacity-40"
                title="Наступний тиждень"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>

            <button
              type="button"
              disabled={loading}
              onClick={() => void fetchPreview(weekOffset, true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-40"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Оновити
            </button>

            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-6 py-4 space-y-3">
          {previewMeta && !loading && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/70 px-4 py-2.5 text-xs">
              <div className="flex flex-wrap items-center gap-3 text-slate-300">
                <span>
                  Уроків до імпорту: <strong className="text-white">{activeLessonCount}</strong>
                </span>
                <span>·</span>
                <span>
                  Ігнорується: <strong className="text-slate-200">{ignoredCount}</strong>
                </span>
                {unchangedCount > 0 && (
                  <>
                    <span>·</span>
                    <span>
                      Без змін: <strong className="text-slate-200">{unchangedCount}</strong>{' '}
                      <button
                        type="button"
                        onClick={() => setShowUnchanged((v) => !v)}
                        className="text-indigo-300 underline hover:text-indigo-200"
                      >
                        {showUnchanged ? 'сховати' : 'показати'}
                      </button>
                    </span>
                  </>
                )}
                <span>·</span>
                <span>
                  Курсів знайдено в LMS:{' '}
                  <strong className="text-indigo-300">{lmsCourses.length}</strong>
                </span>
              </div>

              {previewMeta.ai_used ? (
                <span className="inline-flex items-center gap-1 text-violet-300 font-medium">
                  <Sparkles className="h-3.5 w-3.5" />
                  Нові назви розпізнано за допомогою Gemini AI
                </span>
              ) : !previewMeta.ai_available ? (
                <span className="text-slate-400">
                  Працює локальний парсер (ключ Gemini AI можна додати в Налаштуваннях)
                </span>
              ) : null}
            </div>
          )}

          {previewMeta?.lms_warning && !loading && (
            <div className="flex items-center gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2 text-xs text-amber-200">
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
              <span>{previewMeta.lms_warning}</span>
            </div>
          )}

          {error && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
              {error}
            </div>
          )}

          {loading ? (
            <div className="flex flex-col items-center justify-center py-16 text-center">
              <RefreshCw className="h-7 w-7 animate-spin text-indigo-400" />
              <div className="mt-3 text-sm font-semibold text-slate-200">
                Аналізуємо календар та курси з SendPulse LMS...
              </div>
              <div className="mt-1 text-xs text-slate-400">
                Звіряємо збережені еліаси, розпізнаємо прізвища й напрямки
              </div>
            </div>
          ) : rows.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-800 py-14 text-center text-sm text-slate-400">
              На обраному тижні в цьому календарі не знайдено жодної події з часом початку.
            </div>
          ) : unchangedCount === rows.length && !showUnchanged ? (
            <div className="rounded-xl border border-dashed border-slate-800 py-14 text-center text-sm text-slate-400">
              Усі події цього тижня вже є у вашому розкладі без змін.
              <div className="mt-3">
                <button
                  type="button"
                  onClick={() => setShowUnchanged(true)}
                  className="text-xs text-indigo-300 underline hover:text-indigo-200"
                >
                  Показати їх ({unchangedCount})
                </button>
              </div>
            </div>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-800">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 bg-slate-950 text-[11px] uppercase text-slate-400">
                  <tr>
                    <th className="px-3 py-2.5 w-28">Статус</th>
                    <th className="px-3 py-2.5 w-32">День і час</th>
                    <th className="px-3 py-2.5">Подія в Google Calendar</th>
                    <th className="px-3 py-2.5 min-w-[230px]">Назва для YouTube / Плейлиста</th>
                    <th className="px-3 py-2.5 min-w-[240px]">Курс у SendPulse LMS</th>
                    <th className="px-3 py-2.5 w-40">Обкладинка</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {rows.map((row, idx) => (showUnchanged || !row.unchanged) && (
                    <tr
                      key={`${row.event_id}-${row.school_day_of_week}-${row.school_start_time}`}
                      className={`transition ${
                        row.is_ignored
                          ? 'bg-slate-950/60 opacity-55'
                          : 'hover:bg-slate-800/30'
                      }`}
                    >
                      {/* Lesson vs Ignored toggle */}
                      <td className="px-3 py-2.5 align-top">
                        <div className="flex flex-col gap-1.5">
                          <button
                            type="button"
                            onClick={() =>
                              updateSharedAliasField(row.alias_key, 'is_ignored', !row.is_ignored)
                            }
                            className={`inline-flex items-center justify-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-semibold transition ${
                              row.is_ignored
                                ? 'border-rose-500/40 bg-rose-500/10 text-rose-300 hover:bg-rose-500/20'
                                : 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25'
                            }`}
                            title={
                              row.is_ignored
                                ? 'Ця назва додана в ігнор-список. Натисніть, щоб зробити уроком'
                                : 'Натисніть, якщо це особиста подія (не урок школи)'
                            }
                          >
                            {row.is_ignored ? (
                              <>
                                <Ban className="h-3 w-3" />
                                Ігнор
                              </>
                            ) : (
                              <>
                                <Check className="h-3 w-3" />
                                Урок
                              </>
                            )}
                          </button>

                          {!row.is_ignored && !row.is_moved_once && (
                            <label className="flex items-center gap-1.5 text-[10px] text-slate-400 cursor-pointer">
                              <input
                                type="checkbox"
                                checked={row.include_in_schedule}
                                onChange={(e) => toggleSingleSlotInclude(idx, e.target.checked)}
                                className="rounded border-slate-700 bg-slate-950"
                              />
                              У сітку
                            </label>
                          )}
                        </div>
                      </td>

                      {/* Day & Time */}
                      <td className="px-3 py-2.5 align-top">
                        <div className="font-mono font-semibold text-slate-100">
                          {DAY_LABELS_UK[row.day_of_week] || row.day_of_week} {row.start_time}
                        </div>
                        <div className="text-[11px] text-slate-400">
                          {row.duration_minutes} хв · {row.event_date.slice(0, 5)}
                        </div>
                        {!row.is_ignored && row.is_moved_once && (
                          <div
                            className="mt-1 rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] text-sky-300"
                            title="Разове перенесення: у постійну сітку не додається, запис зіставиться з подією календаря"
                          >
                            разово, зазвичай{' '}
                            {DAY_LABELS_UK[row.original_school_day_of_week] || row.original_school_day_of_week}{' '}
                            {row.original_school_start_time}
                          </div>
                        )}
                        {!row.is_ignored && row.conflict_course_name && (
                          <div
                            className="mt-1 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-300"
                            title={`Замінить поточний слот «${row.conflict_course_name}»`}
                          >
                            ↻ замість {row.conflict_course_name.split('/')[0]}
                          </div>
                        )}
                      </td>

                      {/* Raw Calendar Title & Source Badge */}
                      <td className="px-3 py-2.5 align-top">
                        <div className="font-semibold text-slate-100">{row.raw_title}</div>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          {renderMethodBadge(row.match_method)}
                          {row.creator_email && (
                            <span className="truncate max-w-[170px] text-[10px] text-slate-500">
                              {row.creator_email}
                            </span>
                          )}
                        </div>
                      </td>

                      {/* Canonical YouTube Course Name */}
                      <td className="px-3 py-2.5 align-top">
                        <input
                          type="text"
                          disabled={row.is_ignored}
                          value={row.course_name}
                          onChange={(e) =>
                            updateSharedAliasField(row.alias_key, 'course_name', e.target.value)
                          }
                          placeholder="Напр: Коваленко/GameSpace/Шевченко"
                          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white placeholder-slate-500 disabled:opacity-40"
                        />
                      </td>

                      {/* LMS Course Picker + Direct ID */}
                      <td className="px-3 py-2.5 align-top">
                        <div className="flex flex-col gap-1">
                          {lmsCourses.length > 0 && (
                            <select
                              disabled={row.is_ignored}
                              value={
                                lmsCourses.some((c) => c.id === row.lms_course_id)
                                  ? row.lms_course_id
                                  : ''
                              }
                              onChange={(e) =>
                                updateSharedAliasField(
                                  row.alias_key,
                                  'lms_course_id',
                                  e.target.value
                                )
                              }
                              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] text-slate-200 disabled:opacity-40"
                            >
                              <option value="">— Обрати зі списку LMS —</option>
                              {lmsCourses.map((c) => (
                                <option key={c.id} value={c.id}>
                                  {c.name} ({c.id})
                                </option>
                              ))}
                            </select>
                          )}
                          <input
                            type="text"
                            disabled={row.is_ignored}
                            value={row.lms_course_id}
                            onChange={(e) =>
                              updateSharedAliasField(
                                row.alias_key,
                                'lms_course_id',
                                e.target.value
                              )
                            }
                            placeholder="ID курсу в LMS (напр. 10203)"
                            className="w-full rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 font-mono text-[11px] text-indigo-200 placeholder-slate-500 disabled:opacity-40"
                          />
                        </div>
                      </td>

                      {/* Thumbnail */}
                      <td className="px-3 py-2.5 align-top">
                        <select
                          disabled={row.is_ignored}
                          value={row.thumbnail_id ?? ''}
                          onChange={(e) =>
                            updateSharedAliasField(
                              row.alias_key,
                              'thumbnail_id',
                              e.target.value ? Number(e.target.value) : null
                            )
                          }
                          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-slate-200 disabled:opacity-40"
                        >
                          <option value="">Без обкладинки</option>
                          {thumbnails.map((t) => (
                            <option key={t.id} value={t.id}>
                              {t.name}
                            </option>
                          ))}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {!loading && removedSlots.length > 0 && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/5">
              <div className="flex items-center gap-2 border-b border-rose-500/30 px-4 py-2.5 text-xs font-semibold text-rose-200">
                <AlertTriangle className="h-4 w-4 text-rose-400" />
                Більше немає в Google Calendar: {removedSlots.length}
                <span className="font-normal text-rose-200/70">
                  (серія закінчилася або подію видалено; разові пропуски сюди не потрапляють)
                </span>
              </div>
              <ul className="divide-y divide-rose-500/15">
                {removedSlots.map((s) => (
                  <li key={s.slot_id} className="flex flex-wrap items-center gap-3 px-4 py-2.5 text-xs">
                    <label className="flex items-center gap-2 text-rose-200 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={s.remove}
                        onChange={(e) =>
                          setRemovedSlots((prev) =>
                            prev.map((x) => (x.slot_id === s.slot_id ? { ...x, remove: e.target.checked } : x))
                          )
                        }
                        className="rounded border-rose-500/50 bg-slate-950 text-rose-500"
                      />
                      Видалити
                    </label>
                    <span className="font-mono text-slate-200">
                      {DAY_LABELS_UK[s.school_day_of_week] || s.school_day_of_week} {s.school_start_time}
                    </span>
                    <span className={s.remove ? 'text-white line-through decoration-rose-400' : 'text-white'}>
                      {s.course_name}
                    </span>
                    <span className="text-slate-400">{s.reason}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-end gap-3 border-t border-slate-800 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-700 px-4 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
            >
              Скасувати
            </button>
            <button
              type="button"
              disabled={loading || applying || (rows.length === 0 && deleteCount === 0)}
              onClick={handleApply}
              className="rounded-xl bg-indigo-600 px-5 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-40"
            >
              {applying
                ? 'Збереження...'
                : `Застосувати (${activeLessonCount})${deleteCount ? ` · видалити ${deleteCount}` : ''} та зберегти еліаси`}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
