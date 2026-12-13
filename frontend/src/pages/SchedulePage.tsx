import React, { useEffect, useRef, useState } from 'react';
import {
  BookmarkCheck,
  Calendar,
  Download,
  Plus,
  RefreshCw,
  Upload,
} from 'lucide-react';
import { AliasesModal } from '../components/AliasesModal';
import { GradebookModal } from '../components/GradebookModal';
import { LessonModal } from '../components/LessonModal';
import { DAYS, SaveCancelledError, saveSlotWithConflictPrompt } from '../lib/lessonSlots';
import { CalendarSyncModal } from '../components/CalendarSyncModal';
import { apiFetch, getStoredToken } from '../lib/api';
import { lastDateForWeekday } from '../lib/gradebook';
import type {
  CalendarStatus,
  LmsCourseOption,
  ScheduleSlotItem,
  ThumbnailItem,
} from '../lib/types';

const START_HOUR = 8;
const END_HOUR = 23;
const HOUR_HEIGHT = 72; // px per 60 minutes
const HOURS = Array.from({ length: END_HOUR - START_HOUR + 1 }, (_, i) => `${String(i + START_HOUR).padStart(2, '0')}:00`);

interface SchedulePageProps {
  activeTimezone: string;
  calendarStatus?: CalendarStatus;
  onNavigateSettings?: () => void;
  /** Gradebook connected: a click on a lesson opens its gradebook instead of the slot settings */
  gradebookEnabled?: boolean;
  gradebookAutofillEnabled?: boolean;
  gradebookDebtsByCourse?: Record<string, number>;
  onGradebookChanged?: () => void;
}

export const SchedulePage: React.FC<SchedulePageProps> = ({
  activeTimezone,
  calendarStatus,
  onNavigateSettings,
  gradebookEnabled = false,
  gradebookAutofillEnabled = false,
  gradebookDebtsByCourse = {},
  onGradebookChanged,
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
  const [gradebookSlot, setGradebookSlot] = useState<ScheduleSlotItem | null>(null);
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
                      // Mouse shortcut on an empty hour; the «Додати урок» button is the keyboard path
                      // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions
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
                      <React.Fragment key={slot.id}>
                      <button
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
                          if (gradebookEnabled) setGradebookSlot(slot);
                          else setEditing({ slot });
                        }}
                        onContextMenu={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          setEditing({ slot });
                        }}
                        style={{
                          top: `${top}px`,
                          height: `${height}px`,
                          borderLeftColor: slot.color || '#3b82f6',
                        }}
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
                      {gradebookEnabled && (gradebookDebtsByCourse[slot.course_name] || 0) > 0 && (
                        <span
                          style={{ top: `${top + height - 18}px` }}
                          className="pointer-events-none absolute right-2 z-20 rounded bg-amber-500/20 px-1 text-[9px] font-semibold text-amber-300"
                          title="Минулі заняття без оцінок, присутності або теми"
                        >
                          Борг: {gradebookDebtsByCourse[slot.course_name]}
                        </span>
                      )}
                      </React.Fragment>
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
          gradebookEnabled={gradebookEnabled}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            setEditing(null);
            if (gradebookEnabled) onGradebookChanged?.();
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

      {gradebookSlot && (
        <GradebookModal
          target={{
            course_name: gradebookSlot.course_name,
            target_date: lastDateForWeekday(gradebookSlot.source_day_of_week, gradebookSlot.source_timezone),
          }}
          autofillEnabled={gradebookAutofillEnabled}
          onClose={() => setGradebookSlot(null)}
          onSaved={onGradebookChanged}
          onOpenSlotSettings={() => {
            setEditing({ slot: gradebookSlot });
            setGradebookSlot(null);
          }}
        />
      )}

      {showAliases && (
        <AliasesModal thumbnails={thumbnails} onClose={() => setShowAliases(false)} />
      )}
    </div>
  );
};
