import React, { useEffect, useRef, useState } from 'react';
import { BookmarkCheck, Calendar, Download, Plus, RefreshCw, Trash2, Upload, X } from 'lucide-react';
import { AliasesModal } from '../components/AliasesModal';
import { CalendarSyncModal } from '../components/CalendarSyncModal';
import { ApiError, apiFetch, getStoredToken } from '../lib/api';
import type {
  CalendarStatus,
  LmsCourseOption,
  ScheduleSlotItem,
  ThumbnailItem,
} from '../lib/types';

const DAYS = [
  { key: 'Monday', label: 'Понеділок', short: 'Пн' },
  { key: 'Tuesday', label: 'Вівторок', short: 'Вт' },
  { key: 'Wednesday', label: 'Середа', short: 'Ср' },
  { key: 'Thursday', label: 'Четвер', short: 'Чт' },
  { key: 'Friday', label: "П'ятниця", short: 'Пт' },
  { key: 'Saturday', label: 'Субота', short: 'Сб' },
  { key: 'Sunday', label: 'Неділя', short: 'Нд' },
];

const START_HOUR = 8;
const END_HOUR = 23;
const HOUR_HEIGHT = 72; // px per 60 minutes
const HOURS = Array.from({ length: END_HOUR - START_HOUR + 1 }, (_, i) => `${String(i + START_HOUR).padStart(2, '0')}:00`);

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

interface SchedulePageProps {
  activeTimezone: string;
  calendarStatus?: CalendarStatus;
  onNavigateSettings?: () => void;
}

export const SchedulePage: React.FC<SchedulePageProps> = ({
  activeTimezone,
  calendarStatus,
  onNavigateSettings,
}) => {
  const [slots, setSlots] = useState<ScheduleSlotItem[]>([]);
  const [thumbnails, setThumbnails] = useState<ThumbnailItem[]>([]);
  const [lmsCourses, setLmsCourses] = useState<LmsCourseOption[]>([]);
  const [scheduleTz, setScheduleTz] = useState(activeTimezone || 'Europe/Kyiv');
  const [editing, setEditing] = useState<{
    slot?: ScheduleSlotItem;
    defaultDay?: string;
    defaultTime?: string;
  } | null>(null);
  const [showCalendarSync, setShowCalendarSync] = useState(false);
  // Events of the current week that are new or changed in Google Calendar (red badge on the sync button)
  const [calendarPending, setCalendarPending] = useState(0);
  const [showAliases, setShowAliases] = useState(false);
  const [message, setMessage] = useState('');
  const [draggingSlotId, setDraggingSlotId] = useState<number | null>(null);
  const [dragTarget, setDragTarget] = useState<{ day: string; hour: string } | null>(null);
  const importRef = useRef<HTMLInputElement | null>(null);

  const loadData = async () => {
    const [schedRes, thumbRes, lmsRes] = await Promise.all([
      apiFetch<{ timezone: string; slots: ScheduleSlotItem[] }>(
        `/api/schedule?tz=${encodeURIComponent(activeTimezone)}`
      ),
      apiFetch<{ thumbnails: ThumbnailItem[] }>('/api/thumbnails'),
      apiFetch<{ courses: LmsCourseOption[] }>('/api/lms/courses').catch(() => ({
        courses: [],
      })),
    ]);
    setSlots(schedRes.slots || []);
    setScheduleTz(schedRes.timezone || activeTimezone);
    setThumbnails(thumbRes.thumbnails || []);
    setLmsCourses(lmsRes.courses || []);
  };

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTimezone]);

  const loadCalendarPending = async () => {
    if (!calendarStatus?.connected) {
      setCalendarPending(0);
      return;
    }
    try {
      const res = await apiFetch<{ pending: number }>('/api/calendar/pending');
      setCalendarPending(res.pending || 0);
    } catch {
      setCalendarPending(0);
    }
  };

  useEffect(() => {
    void loadCalendarPending();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [calendarStatus?.connected]);

  const handleImportJson = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    const token = getStoredToken();
    const res = await fetch(
      // schedule.json is interpreted in school time (Europe/Kyiv) — same as the desktop app
      '/api/schedule/import?replace=false',
      {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: fd,
      }
    );
    const data = await res.json();
    if (res.ok) {
      setMessage(`Імпортовано уроків із schedule.json: ${data.imported}`);
      await loadData();
    } else {
      setMessage(data.detail || 'Помилка імпорту');
    }
    e.target.value = '';
  };

  const handleExportJson = async () => {
    const data = await apiFetch<Record<string, unknown>>('/api/schedule/export');
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'schedule.json';
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleMoveSlot = async (slotId: number, targetDay: string, targetHourStr: string) => {
    const slot = slots.find((s) => s.id === slotId);
    if (!slot) return;
    if (slot.day_of_week === targetDay && slot.start_time.slice(0, 2) === targetHourStr.slice(0, 2)) {
      return;
    }

    const oldMins = slot.start_time.split(':')[1] || '00';
    const newStartTime = `${targetHourStr.slice(0, 2)}:${oldMins}`;

    // Optimistic UI update
    setSlots((prev) =>
      prev.map((s) =>
        s.id === slotId ? { ...s, day_of_week: targetDay, start_time: newStartTime } : s
      )
    );

    const body = {
      day_of_week: targetDay,
      start_time: newStartTime,
      input_timezone: activeTimezone,
      duration_minutes: slot.duration_minutes,
      course_name: slot.course_name,
      lms_course_id: slot.lms_course_id,
      thumbnail_id: slot.thumbnail_id,
      color: slot.color,
    };
    try {
      await saveSlotWithConflictPrompt(`/api/schedule/${slotId}`, 'PUT', body);
    } catch (err) {
      if (!(err instanceof SaveCancelledError)) {
        setMessage(err instanceof Error ? err.message : 'Не вдалося перемістити урок');
      }
    } finally {
      await loadData();
    }
  };

  const getSlotTopPx = (startTime: string) => {
    const [hStr, mStr] = startTime.split(':');
    const h = Number(hStr) || START_HOUR;
    const m = Number(mStr) || 0;
    return Math.max(0, ((h - START_HOUR) + m / 60) * HOUR_HEIGHT);
  };

  const getSlotHeightPx = (durationMinutes: number) => {
    return Math.max(44, (durationMinutes / 60) * HOUR_HEIGHT - 4);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
        <div>
          <div className="flex items-center gap-2">
            <Calendar className="h-5 w-5 text-indigo-400" />
            <h2 className="text-xl font-bold text-white">Мій тижневий розклад</h2>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Налаштуйте свої групи та індивідуальні заняття, ID курсів у SendPulse LMS та власні обкладинки (час розкладу:{' '}
            <span className="font-mono text-indigo-300">{scheduleTz}</span>).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {calendarStatus?.feature_enabled && (
            <>
          <button
            type="button"
            onClick={() => {
              if (calendarStatus?.connected) {
                setShowCalendarSync(true);
              } else if (onNavigateSettings) {
                onNavigateSettings();
              }
            }}
            className="relative inline-flex items-center gap-2 rounded-xl border border-indigo-500/40 bg-indigo-500/15 px-3.5 py-2 text-xs font-semibold text-indigo-200 hover:bg-indigo-500/25"
            title={
              calendarStatus?.connected
                ? calendarPending > 0
                  ? `У календарі є нові або змінені події цього тижня: ${calendarPending}`
                  : `Підключено календар: ${calendarStatus.calendar_name || 'Основний'}`
                : 'Перейти в Налаштування для підключення Google Calendar'
            }
          >
            {calendarStatus?.connected && calendarPending > 0 && (
              <span
                className="absolute -right-1.5 -top-1.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-bold leading-none text-white ring-2 ring-slate-950"
                aria-label={`Несинхронізованих подій: ${calendarPending}`}
              >
                {calendarPending > 9 ? '9+' : calendarPending}
              </span>
            )}
            <RefreshCw className="h-3.5 w-3.5 text-indigo-300" />
            {calendarStatus?.connected ? 'Синхронізувати з Календарем' : 'Підключити Google Calendar'}
          </button>

          <button
            type="button"
            onClick={() => setShowAliases(true)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
            title="Переглянути збережені еліаси та ігноровані події"
          >
            <BookmarkCheck className="h-3.5 w-3.5 text-emerald-400" />
            Еліаси
          </button>
            </>
          )}

          <input
            ref={importRef}
            type="file"
            accept=".json"
            onChange={handleImportJson}
            className="hidden"
          />
          <button
            type="button"
            onClick={() => importRef.current?.click()}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <Upload className="h-3.5 w-3.5 text-indigo-400" />
            Імпорт JSON
          </button>

          <button
            type="button"
            onClick={handleExportJson}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <Download className="h-3.5 w-3.5 text-slate-400" />
            Експорт
          </button>

          <button
            type="button"
            onClick={() => setEditing({ defaultDay: 'Monday', defaultTime: '18:00' })}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
          >
            <Plus className="h-4 w-4" />
            Додати заняття
          </button>
        </div>
      </div>

      {message && (
        <div className="rounded-xl border border-indigo-500/40 bg-indigo-500/10 px-4 py-2.5 text-xs text-indigo-200">
          {message}
        </div>
      )}

      {/* Weekly Proportional Time-Grid with Drag & Drop */}
      <div className="overflow-x-auto rounded-2xl border border-slate-800 bg-slate-900/70">
        <div className="min-w-[960px]">
          {/* Sticky Day Headers */}
          <div className="grid grid-cols-[64px_repeat(7,minmax(0,1fr))] border-b border-slate-800 bg-slate-950/90 text-xs">
            <div className="px-2 py-3 text-center font-mono text-slate-400">Час</div>
            {DAYS.map((d) => (
              <div key={d.key} className="border-l border-slate-800/60 px-2 py-3 text-center font-semibold text-slate-200">
                {d.label}
              </div>
            ))}
          </div>

          {/* Time Grid Body */}
          <div className="relative grid grid-cols-[64px_repeat(7,minmax(0,1fr))]">
            {/* Left Hours Column */}
            <div>
              {HOURS.map((hourStr) => (
                <div
                  key={hourStr}
                  style={{ height: `${HOUR_HEIGHT}px` }}
                  className="flex items-start justify-center border-b border-slate-800/60 pt-1.5 font-mono text-[11px] text-slate-400"
                >
                  {hourStr}
                </div>
              ))}
            </div>

            {/* 7 Day Columns */}
            {DAYS.map((day) => {
              const daySlots = slots.filter((s) => s.day_of_week === day.key);
              return (
                <div
                  key={day.key}
                  className="relative border-l border-slate-800/60"
                  style={{ height: `${HOURS.length * HOUR_HEIGHT}px` }}
                >
                  {/* Background Hour Drop Targets */}
                  {HOURS.map((hourStr) => {
                    const isOver =
                      dragTarget?.day === day.key && dragTarget?.hour === hourStr;
                    return (
                      <div
                        key={hourStr}
                        style={{ height: `${HOUR_HEIGHT}px` }}
                        onClick={() => setEditing({ defaultDay: day.key, defaultTime: hourStr })}
                        onDragOver={(e) => {
                          e.preventDefault();
                          if (dragTarget?.day !== day.key || dragTarget?.hour !== hourStr) {
                            setDragTarget({ day: day.key, hour: hourStr });
                          }
                        }}
                        onDragLeave={() => {
                          if (dragTarget?.day === day.key && dragTarget?.hour === hourStr) {
                            setDragTarget(null);
                          }
                        }}
                        onDrop={(e) => {
                          e.preventDefault();
                          setDragTarget(null);
                          const droppedId = Number(e.dataTransfer.getData('text/plain')) || draggingSlotId;
                          setDraggingSlotId(null);
                          if (droppedId) {
                            void handleMoveSlot(droppedId, day.key, hourStr);
                          }
                        }}
                        className={`border-b border-slate-800/50 transition cursor-pointer ${
                          isOver ? 'bg-indigo-500/20' : 'hover:bg-slate-800/25'
                        }`}
                      />
                    );
                  })}

                  {/* Positioned Lesson Cards (proportional to duration_minutes!) */}
                  {daySlots.map((slot) => {
                    const top = getSlotTopPx(slot.start_time) + 2;
                    const height = getSlotHeightPx(slot.duration_minutes);
                    const isDragging = draggingSlotId === slot.id;
                    return (
                      <button
                        key={slot.id}
                        type="button"
                        draggable
                        onDragStart={(e) => {
                          setDraggingSlotId(slot.id);
                          e.dataTransfer.setData('text/plain', String(slot.id));
                          e.dataTransfer.effectAllowed = 'move';
                        }}
                        onDragEnd={() => {
                          setDraggingSlotId(null);
                          setDragTarget(null);
                        }}
                        onClick={(e) => {
                          e.stopPropagation();
                          setEditing({ slot });
                        }}
                        style={{
                          top: `${top}px`,
                          height: `${height}px`,
                          borderLeftColor: slot.color || '#3b82f6',
                        }}
                        title={`${slot.course_name} (${slot.duration_minutes} хв)${
                          slot.source_timezone !== scheduleTz
                            ? ` · за Києвом: ${slot.source_start_time}`
                            : ''
                        } — перетягніть для зміни часу`}
                        className={`absolute left-1 right-1 z-10 flex flex-col justify-between overflow-hidden rounded-lg border border-slate-700/80 border-l-4 bg-slate-950/95 px-2 py-1.5 text-left shadow-md transition hover:border-slate-500 hover:z-20 cursor-grab active:cursor-grabbing ${
                          isDragging ? 'opacity-40' : ''
                        }`}
                      >
                        <div>
                          <div className="flex items-center justify-between gap-1 text-[10px] text-slate-400">
                            <span className="font-mono font-semibold text-slate-200">
                              {slot.start_time}
                              {slot.duration_minutes >= 90 && (
                                <span className="ml-1 text-indigo-300">({slot.duration_minutes}хв)</span>
                              )}
                            </span>
                            {slot.lms_course_id && (
                              <span className="rounded bg-slate-800 px-1 text-[10px] text-indigo-300">
                                {slot.lms_course_id}
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 truncate text-[11px] font-semibold text-slate-100 leading-tight">
                            {slot.course_name}
                          </div>
                        </div>

                        {slot.thumbnail_name && (
                          <div className="truncate text-[10px] text-slate-400">
                            🖼 {slot.thumbnail_name}
                          </div>
                        )}
                      </button>
                    );
                  })}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {editing && (
        <LessonModal
          slot={editing.slot}
          defaultDay={editing.defaultDay}
          defaultTime={editing.defaultTime}
          activeTimezone={activeTimezone}
          thumbnails={thumbnails}
          lmsCourses={lmsCourses}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            setEditing(null);
            await loadData();
          }}
        />
      )}

      {showCalendarSync && (
        <CalendarSyncModal
          thumbnails={thumbnails}
          onClose={() => setShowCalendarSync(false)}
          onApplied={async (summaryMsg) => {
            setShowCalendarSync(false);
            setMessage(summaryMsg);
            await loadData();
            await loadCalendarPending();
          }}
        />
      )}

      {showAliases && (
        <AliasesModal thumbnails={thumbnails} onClose={() => setShowAliases(false)} />
      )}
    </div>
  );
};

class SaveCancelledError extends Error {}

/**
 * Saves a slot; if another lesson already occupies that exact day/time the backend answers 409
 * and we ask the teacher whether to replace it.
 */
async function saveSlotWithConflictPrompt(
  url: string,
  method: 'POST' | 'PUT',
  body: Record<string, unknown>
): Promise<void> {
  try {
    await apiFetch(url, { method, body: JSON.stringify(body) });
  } catch (err) {
    if (err instanceof ApiError && err.code === 'slot_conflict') {
      if (!window.confirm(`${err.message}\n\nСтарий урок буде видалено з розкладу.`)) {
        throw new SaveCancelledError('cancelled');
      }
      await apiFetch(url, { method, body: JSON.stringify({ ...body, overwrite: true }) });
      return;
    }
    throw err;
  }
}

const LessonModal: React.FC<{
  slot?: ScheduleSlotItem;
  defaultDay?: string;
  defaultTime?: string;
  activeTimezone: string;
  thumbnails: ThumbnailItem[];
  lmsCourses: LmsCourseOption[];
  onClose: () => void;
  onSaved: () => Promise<void>;
}> = ({
  slot,
  defaultDay = 'Monday',
  defaultTime = '18:00',
  activeTimezone,
  thumbnails,
  lmsCourses,
  onClose,
  onSaved,
}) => {
  const [day, setDay] = useState(slot?.day_of_week || defaultDay);
  const [startTime, setStartTime] = useState(slot?.start_time || defaultTime);
  const [inputTimezone, setInputTimezone] = useState<string>(activeTimezone || 'Europe/Kyiv');
  const [duration, setDuration] = useState(slot?.duration_minutes ?? 50);
  const [courseName, setCourseName] = useState(slot?.course_name || '');
  const [lmsCourseId, setLmsCourseId] = useState(slot?.lms_course_id || '');
  const [thumbnailId, setThumbnailId] = useState<number | null>(slot?.thumbnail_id ?? null);
  const [color, setColor] = useState(slot?.color || '#3b82f6');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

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

        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">День тижня</label>
              <select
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
              <label className="mb-1 block text-xs font-medium text-slate-300">Час початку</label>
              <input
                type="time"
                required
                value={startTime}
                onChange={(e) => setStartTime(e.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Тривалість (хв)
              </label>
              <input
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

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Назва курсу / групи (для YouTube та Плейлиста) *
              </label>
              <input
                type="text"
                required
                value={courseName}
                onChange={(e) => setCourseName(e.target.value)}
                placeholder="Напр: Roblox/пн-ср/Шевченко"
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                ID курсу в SendPulse LMS
              </label>
              <input
                type="text"
                value={lmsCourseId}
                onChange={(e) => setLmsCourseId(e.target.value)}
                placeholder="Напр: 10203"
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm text-white placeholder-slate-500"
              />
              {lmsCourses.length > 0 && (
                <select
                  value={lmsCourses.some((c) => c.id === lmsCourseId) ? lmsCourseId : ''}
                  onChange={(e) => setLmsCourseId(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-slate-800 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-300"
                >
                  <option value="">— Або оберіть зі списку курсів LMS ({lmsCourses.length}) —</option>
                  {lmsCourses.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({c.id})
                    </option>
                  ))}
                </select>
              )}
            </div>
          </div>

          {/* Visual Thumbnail Picker from teacher's dynamic gallery */}
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Обкладинка з вашої галереї
            </label>
            {thumbnails.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-700 bg-slate-950/60 p-3 text-xs text-slate-400">
                У вас ще немає завантажених обкладинок — додайте їх у вкладці «Мої обкладинки».
              </div>
            ) : (
              <div className="grid grid-cols-3 gap-2 sm:grid-cols-4 max-h-44 overflow-y-auto p-1">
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
            <label className="mb-1.5 block text-xs font-medium text-slate-300">Колір картки</label>
            <div className="flex flex-wrap gap-2">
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
