import React, { useEffect, useRef, useState } from 'react';
import { Calendar, Download, Plus, Trash2, Upload, X } from 'lucide-react';
import { apiFetch, getStoredToken, thumbnailImageUrl } from '../lib/api';
import type { ScheduleSlotItem, ThumbnailItem } from '../lib/types';

const DAYS = [
  { key: 'Monday', label: 'Понеділок', short: 'Пн' },
  { key: 'Tuesday', label: 'Вівторок', short: 'Вт' },
  { key: 'Wednesday', label: 'Середа', short: 'Ср' },
  { key: 'Thursday', label: 'Четвер', short: 'Чт' },
  { key: 'Friday', label: "П'ятниця", short: 'Пт' },
  { key: 'Saturday', label: 'Субота', short: 'Сб' },
  { key: 'Sunday', label: 'Неділя', short: 'Нд' },
];

const HOURS = Array.from({ length: 16 }, (_, i) => `${String(i + 8).padStart(2, '0')}:00`);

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

export const SchedulePage: React.FC = () => {
  const [slots, setSlots] = useState<ScheduleSlotItem[]>([]);
  const [thumbnails, setThumbnails] = useState<ThumbnailItem[]>([]);
  const [scheduleTz, setScheduleTz] = useState('Europe/Kyiv');
  const [editing, setEditing] = useState<{
    slot?: ScheduleSlotItem;
    defaultDay?: string;
    defaultTime?: string;
  } | null>(null);
  const [message, setMessage] = useState('');
  const importRef = useRef<HTMLInputElement | null>(null);

  const loadData = async () => {
    const [schedRes, thumbRes] = await Promise.all([
      apiFetch<{ timezone: string; slots: ScheduleSlotItem[] }>('/api/schedule'),
      apiFetch<{ thumbnails: ThumbnailItem[] }>('/api/thumbnails'),
    ]);
    setSlots(schedRes.slots || []);
    setScheduleTz(schedRes.timezone || 'Europe/Kyiv');
    setThumbnails(thumbRes.thumbnails || []);
  };

  useEffect(() => {
    void loadData();
  }, []);

  const handleImportJson = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    const token = getStoredToken();
    const res = await fetch('/api/schedule/import?replace=false', {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: fd,
    });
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

  // Group slots by day + hour bucket so lessons at e.g. 16:10 still appear in the 16:00 row!
  const getSlotsInHourCell = (dayKey: string, hourStr: string) => {
    const hourPrefix = hourStr.slice(0, 2);
    return slots.filter(
      (s) => s.day_of_week === dayKey && s.start_time.slice(0, 2) === hourPrefix
    );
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
            Імпорт schedule.json
          </button>

          <button
            type="button"
            onClick={handleExportJson}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <Download className="h-3.5 w-3.5 text-slate-400" />
            Експорт JSON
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

      {/* Weekly Visual Grid */}
      <div className="overflow-x-auto rounded-2xl border border-slate-800 bg-slate-900/70">
        <table className="w-full min-w-[900px] border-collapse text-xs">
          <thead>
            <tr className="border-b border-slate-800 bg-slate-950/90">
              <th className="w-16 px-3 py-3 text-center font-mono text-slate-400">Час</th>
              {DAYS.map((d) => (
                <th key={d.key} className="px-2 py-3 text-center font-semibold text-slate-200">
                  {d.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60">
            {HOURS.map((hourStr) => (
              <tr key={hourStr} className="hover:bg-slate-900/40">
                <td className="border-r border-slate-800/60 px-2 py-2.5 text-center font-mono text-[11px] text-slate-400">
                  {hourStr}
                </td>
                {DAYS.map((day) => {
                  const cellSlots = getSlotsInHourCell(day.key, hourStr);
                  return (
                    <td
                      key={day.key}
                      onClick={() => {
                        if (cellSlots.length === 0) {
                          setEditing({ defaultDay: day.key, defaultTime: hourStr });
                        }
                      }}
                      className="h-14 border-r border-slate-800/40 p-1 align-top cursor-pointer hover:bg-slate-800/30"
                    >
                      <div className="space-y-1">
                        {cellSlots.map((slot) => (
                          <button
                            key={slot.id}
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setEditing({ slot });
                            }}
                            style={{
                              borderLeftColor: slot.color || '#3b82f6',
                            }}
                            className="w-full rounded-lg border border-slate-700/70 border-l-4 bg-slate-950/90 p-2 text-left shadow transition hover:border-slate-500"
                          >
                            <div className="flex items-center justify-between gap-1 text-[10px] text-slate-400">
                              <span className="font-mono font-semibold text-slate-200">
                                {slot.start_time}
                              </span>
                              {slot.lms_course_id && (
                                <span className="rounded bg-slate-800 px-1 text-[10px] text-indigo-300">
                                  ID:{slot.lms_course_id}
                                </span>
                              )}
                            </div>
                            <div className="mt-0.5 line-clamp-2 font-semibold text-slate-100 leading-tight">
                              {slot.course_name}
                            </div>
                            {slot.thumbnail_name && (
                              <div className="mt-0.5 truncate text-[10px] text-slate-400">
                                🖼 {slot.thumbnail_name}
                              </div>
                            )}
                          </button>
                        ))}
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {editing && (
        <LessonModal
          slot={editing.slot}
          defaultDay={editing.defaultDay}
          defaultTime={editing.defaultTime}
          thumbnails={thumbnails}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            setEditing(null);
            await loadData();
          }}
        />
      )}
    </div>
  );
};

const LessonModal: React.FC<{
  slot?: ScheduleSlotItem;
  defaultDay?: string;
  defaultTime?: string;
  thumbnails: ThumbnailItem[];
  onClose: () => void;
  onSaved: () => Promise<void>;
}> = ({ slot, defaultDay = 'Monday', defaultTime = '18:00', thumbnails, onClose, onSaved }) => {
  const [day, setDay] = useState(slot?.day_of_week || defaultDay);
  const [startTime, setStartTime] = useState(slot?.start_time || defaultTime);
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
        duration_minutes: Number(duration) || 50,
        course_name: courseName.trim(),
        lms_course_id: lmsCourseId.trim(),
        thumbnail_id: thumbnailId,
        color,
      };
      if (slot) {
        await apiFetch(`/api/schedule/${slot.id}`, {
          method: 'PUT',
          body: JSON.stringify(payload),
        });
      } else {
        await apiFetch('/api/schedule', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
      }
      await onSaved();
    } catch (err) {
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
                placeholder="Напр: Roblox/пн-ср/Николенко"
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
                placeholder="Напр: 51771"
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm text-white placeholder-slate-500"
              />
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
                      src={thumbnailImageUrl(t.id)}
                      alt={t.name}
                      className="h-14 w-full rounded object-cover"
                    />
                    <div className="mt-1 truncate text-[11px] font-medium text-slate-200">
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
