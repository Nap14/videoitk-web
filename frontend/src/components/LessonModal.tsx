import React, { useEffect, useState, useId } from 'react';
import { Trash2, X } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { DAYS, SaveCancelledError, saveSlotWithConflictPrompt } from '../lib/lessonSlots';
import type { GradebookTabsResponse, LmsCourseOption, ScheduleSlotItem, ThumbnailItem } from '../lib/types';

const COLOR_SWATCHES = [
  '#3b82f6',
  '#009f9f',
  '#f1c40f',
  '#eb8621',
  '#db31ca',
  '#10b981',
  '#8b5cf6',
  '#ef4444',
];

export const LessonModal: React.FC<{
  slot?: ScheduleSlotItem;
  defaultDay?: string;
  defaultTime?: string;
  /** Prefill for a new slot (e.g. a lesson found in a video file name) */
  defaults?: {
    courseName?: string;
    lmsCourseId?: string;
    thumbnailId?: number | null;
    color?: string;
    duration?: number;
  };
  /** File-name words this slot is created from; the backend remembers them as an alias of the course */
  nameHint?: string;
  /** Short context line under the title (which videos the lesson was found in) */
  note?: string;
  activeTimezone: string;
  thumbnails: ThumbnailItem[];
  lmsCourses: LmsCourseOption[];
  /** Gradebook connected: pick the Google Sheets tab of this course (saved on all its slots) */
  gradebookEnabled?: boolean;
  onClose: () => void;
  onSaved: () => Promise<void>;
}> = ({
  slot,
  defaultDay = 'Monday',
  defaultTime = '18:00',
  defaults,
  nameHint,
  note,
  activeTimezone,
  thumbnails,
  lmsCourses,
  gradebookEnabled = false,
  onClose,
  onSaved,
}) => {
  const uid = useId();
  const [day, setDay] = useState(slot?.day_of_week || defaultDay);
  const [startTime, setStartTime] = useState(slot?.start_time || defaultTime);
  const [inputTimezone, setInputTimezone] = useState<string>(activeTimezone || 'Europe/Kyiv');
  const [duration, setDuration] = useState(slot?.duration_minutes ?? defaults?.duration ?? 50);
  const [courseName, setCourseName] = useState(slot?.course_name || defaults?.courseName || '');
  const [lmsCourseId, setLmsCourseId] = useState(slot?.lms_course_id || defaults?.lmsCourseId || '');
  const [thumbnailId, setThumbnailId] = useState<number | null>(
    slot ? slot.thumbnail_id ?? null : defaults?.thumbnailId ?? null
  );
  const [color, setColor] = useState(slot?.color || defaults?.color || '#3b82f6');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  // LMS course: a dropdown of the teacher's LMS courses by default, a text field on request
  const [manualLms, setManualLms] = useState(false);
  // Gradebook tab picked here; null = not touched, the course keeps its binding
  const [gbChoice, setGbChoice] = useState<string | null>(null);
  // null until the spreadsheet's tabs are loaded: the binding is only sent once the teacher could see it
  const [gbInfo, setGbInfo] = useState<GradebookTabsResponse | null>(null);

  useEffect(() => {
    if (!gradebookEnabled) return;
    apiFetch<GradebookTabsResponse>('/api/gradebook/tabs')
      .then(setGbInfo)
      .catch(() => setGbInfo(null));
  }, [gradebookEnabled]);

  const gbTabs = (gbInfo?.tabs || []).filter((t) => !t.is_service).map((t) => t.title);
  const gbCourse = gbInfo?.courses.find((c) => c.course_name === courseName.trim());
  const gbSuggested = gbCourse?.suggested_tab || null;
  // The binding belongs to the course: show the tab of the course typed above. A name that is not in the
  // schedule yet is a rename, and the server keeps this slot's tab for it
  const gbTab = gbChoice ?? (gbCourse ? gbCourse.sheet_tab : slot?.gradebook_sheet_tab || '');

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      const payload = {
        day_of_week: day,
        start_time: startTime,
        input_timezone: inputTimezone,
        duration_minutes: Number(duration) || 50,
        course_name: courseName.trim(),
        lms_course_id: lmsCourseId.trim(),
        thumbnail_id: thumbnailId,
        color,
        ...(!slot && nameHint ? { name_hint: nameHint } : {}),
        ...(gbChoice !== null ? { gradebook_sheet_tab: gbChoice } : {}),
      };
      if (slot) {
        await saveSlotWithConflictPrompt(`/api/schedule/${slot.id}`, 'PUT', payload);
      } else {
        await saveSlotWithConflictPrompt('/api/schedule', 'POST', payload);
      }
      await onSaved();
    } catch (err) {
      if (err instanceof SaveCancelledError) return;
      setError(err instanceof Error ? err.message : 'Помилка збереження');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!slot) return;
    setSaving(true);
    try {
      await apiFetch(`/api/schedule/${slot.id}`, { method: 'DELETE' });
      await onSaved();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-xl rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-2xl max-h-[90vh] overflow-y-auto">
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-bold text-white">
            {slot ? 'Редагувати заняття' : 'Додати заняття у розклад'}
          </h3>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        {note && (
          <div className="-mt-2 mb-4 rounded-xl border border-indigo-500/30 bg-indigo-500/10 px-3 py-2 text-xs text-indigo-200">
            {note}
          </div>
        )}

        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor={`${uid}-day`} className="mb-1 block text-xs font-medium text-slate-300">День тижня</label>
              <select id={`${uid}-day`}
                value={day}
                onChange={(e) => setDay(e.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              >
                {DAYS.map((d) => (
                  <option key={d.key} value={d.key}>
                    {d.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor={`${uid}-start-time`} className="mb-1 block text-xs font-medium text-slate-300">Час початку</label>
              <input id={`${uid}-start-time`}
                type="time"
                required
                value={startTime}
                onChange={(e) => setStartTime(e.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>

            <div>
              <label htmlFor={`${uid}-duration`} className="mb-1 block text-xs font-medium text-slate-300">
                Тривалість (хв)
              </label>
              <input id={`${uid}-duration`}
                type="number"
                min={15}
                max={240}
                value={duration}
                onChange={(e) => setDuration(Number(e.target.value))}
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
          </div>

          {activeTimezone !== 'Europe/Kyiv' && (
            <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs">
              <span className="text-slate-400">Час вище вказано за поясом:</span>
              <button
                type="button"
                onClick={() => {
                  if (slot && inputTimezone !== activeTimezone) {
                    setDay(slot.day_of_week);
                    setStartTime(slot.start_time);
                  }
                  setInputTimezone(activeTimezone);
                }}
                className={`rounded-lg px-2.5 py-1 font-semibold transition ${
                  inputTimezone === activeTimezone
                    ? 'bg-indigo-600 text-white'
                    : 'bg-slate-900 text-slate-400 hover:text-white'
                }`}
              >
                Мій пояс ({activeTimezone})
              </button>
              <button
                type="button"
                onClick={() => {
                  if (slot && inputTimezone !== 'Europe/Kyiv') {
                    // show the canonical school time of this lesson instead of re-interpreting the numbers
                    setDay(slot.source_day_of_week);
                    setStartTime(slot.source_start_time);
                  }
                  setInputTimezone('Europe/Kyiv');
                }}
                className={`rounded-lg px-2.5 py-1 font-semibold transition ${
                  inputTimezone === 'Europe/Kyiv'
                    ? 'bg-indigo-600 text-white'
                    : 'bg-slate-900 text-slate-400 hover:text-white'
                }`}
              >
                Україна (Europe/Kyiv)
              </button>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 sm:items-end">
            <div>
              <label htmlFor={`${uid}-course-name`} className="mb-1 block text-xs font-medium text-slate-300">
                Назва курсу / групи (для YouTube та Плейлиста) *
              </label>
              <input id={`${uid}-course-name`}
                type="text"
                required
                value={courseName}
                onChange={(e) => setCourseName(e.target.value)}
                placeholder="Напр: Roblox/пн-ср/Шевченко"
                className="h-10 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 text-sm text-white placeholder-slate-500"
              />
            </div>

            <div>
              <label htmlFor={`${uid}-lms-course-id`} className="mb-1 block text-xs font-medium text-slate-300">
                Курс у SendPulse LMS
              </label>
              {lmsCourses.length > 0 && !manualLms ? (
                (() => {
                  const current = lmsCourses.find((c) => c.id === lmsCourseId);
                  return (
                    <select
                      id={`${uid}-lms-course-id`}
                      value={lmsCourseId}
                      title={current ? `${current.name} (${current.id})` : lmsCourseId || 'Курс у LMS'}
                      onChange={(e) => {
                        if (e.target.value === '__MANUAL__') setManualLms(true);
                        else setLmsCourseId(e.target.value);
                      }}
                      className={`h-10 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 text-sm ${
                        lmsCourseId ? 'text-white' : 'text-slate-500'
                      }`}
                    >
                      <option value="">— Курс у LMS —</option>
                      {lmsCourseId && !current && <option value={lmsCourseId}>ID {lmsCourseId} (немає в списку)</option>}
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
                <div className="flex items-center gap-1.5">
                  <input
                    id={`${uid}-lms-course-id`}
                    type="text"
                    value={lmsCourseId}
                    onChange={(e) => setLmsCourseId(e.target.value)}
                    placeholder="Напр: 10203"
                    className="h-10 min-w-0 flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 font-mono text-sm text-white placeholder-slate-500"
                  />
                  {lmsCourses.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setManualLms(false)}
                      title="Обрати зі списку курсів LMS"
                      className="h-10 rounded-xl border border-slate-700 bg-slate-950 px-2.5 text-xs text-slate-300 hover:text-white"
                    >
                      Список
                    </button>
                  )}
                </div>
              )}
            </div>
          </div>

          {gradebookEnabled && gbInfo && (
            <div>
              <label htmlFor={`${uid}-gbtab`} className="mb-1 block text-xs font-medium text-slate-300">
                Вкладка журналу оцінок (Google Sheets)
              </label>
              <select
                id={`${uid}-gbtab`}
                value={gbTab}
                onChange={(e) => setGbChoice(e.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              >
                <option value="">{gbSuggested ? `— не прив'язано (схоже: ${gbSuggested})` : "— не прив'язано"}</option>
                {gbTab && !gbTabs.includes(gbTab) && <option value={gbTab}>{gbTab} (немає в таблиці)</option>}
                {gbTabs.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
              <p className="mt-1 text-[11px] text-slate-500">
                Застосовується до всіх занять курсу «{courseName.trim() || '…'}» (напр. пн і ср однієї групи).
              </p>
            </div>
          )}

          {/* Visual Thumbnail Picker from teacher's dynamic gallery */}
          <div>
            <div id={`${uid}-thumbnail`} className="mb-1.5 block text-xs font-medium text-slate-300">
              Обкладинка з вашої галереї
            </div>
            {thumbnails.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-700 bg-slate-950/60 p-3 text-xs text-slate-400">
                У вас ще немає завантажених обкладинок — додайте їх у вкладці «Мої обкладинки».
              </div>
            ) : (
              <div role="group" aria-labelledby={`${uid}-thumbnail`} className="grid grid-cols-3 gap-2 sm:grid-cols-4 max-h-44 overflow-y-auto p-1">
                <button
                  type="button"
                  onClick={() => setThumbnailId(null)}
                  className={`flex flex-col items-center justify-center rounded-xl border p-2 text-xs transition ${
                    thumbnailId === null
                      ? 'border-indigo-500 bg-indigo-500/20 text-white'
                      : 'border-slate-800 bg-slate-950 text-slate-400 hover:border-slate-700'
                  }`}
                >
                  Без обкладинки
                </button>
                {thumbnails.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setThumbnailId(t.id)}
                    className={`overflow-hidden rounded-xl border p-1.5 text-left transition ${
                      thumbnailId === t.id
                        ? 'border-indigo-500 bg-indigo-500/20 ring-1 ring-indigo-500'
                        : 'border-slate-800 bg-slate-950 hover:border-slate-700'
                    }`}
                  >
                    <img
                      src={t.image_url}
                      alt={t.name}
                      className="h-14 w-full rounded object-cover"
                    />
                    <div className="mt-1 truncate text-[11px] font-medium text-slate-200">
                      {t.is_shared ? '🌐 ' : ''}
                      {t.name}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div>
            <div id={`${uid}-color`} className="mb-1.5 block text-xs font-medium text-slate-300">Колір картки</div>
            <div role="group" aria-labelledby={`${uid}-color`} className="flex flex-wrap gap-2">
              {COLOR_SWATCHES.map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() => setColor(c)}
                  style={{ backgroundColor: c }}
                  className={`h-7 w-7 rounded-full transition ${
                    color === c ? 'ring-2 ring-white ring-offset-2 ring-offset-slate-900' : ''
                  }`}
                />
              ))}
            </div>
          </div>

          {error && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
              {error}
            </div>
          )}

          <div className="flex items-center justify-between pt-2">
            {slot ? (
              <button
                type="button"
                disabled={saving}
                onClick={handleDelete}
                className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2 text-xs font-semibold text-rose-300 hover:bg-rose-500/20"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Видалити
              </button>
            ) : (
              <div />
            )}

            <div className="flex gap-2.5">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
              >
                Скасувати
              </button>
              <button
                type="submit"
                disabled={saving}
                className="rounded-xl bg-indigo-600 px-5 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
              >
                {saving ? 'Збереження...' : 'Зберегти'}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};
