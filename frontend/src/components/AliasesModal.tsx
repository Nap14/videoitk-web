import React, { useEffect, useState } from 'react';
import { Ban, BookmarkCheck, Plus, Trash2, X } from 'lucide-react';
import { apiFetch } from '../lib/api';
import type { CourseAliasItem, LmsCourseOption, ThumbnailItem } from '../lib/types';

interface AliasesModalProps {
  thumbnails: ThumbnailItem[];
  onClose: () => void;
}

export const AliasesModal: React.FC<AliasesModalProps> = ({ thumbnails, onClose }) => {
  const [aliases, setAliases] = useState<CourseAliasItem[]>([]);
  const [lmsCourses, setLmsCourses] = useState<LmsCourseOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Quick-add form state
  const [rawTitle, setRawTitle] = useState('');
  const [courseName, setCourseName] = useState('');
  const [lmsCourseId, setLmsCourseId] = useState('');
  const [thumbnailId, setThumbnailId] = useState<number | null>(null);
  const [isIgnored, setIsIgnored] = useState(false);
  const [saving, setSaving] = useState(false);

  const loadAliases = async () => {
    setLoading(true);
    try {
      const [alRes, lmsRes] = await Promise.all([
        apiFetch<{ aliases: CourseAliasItem[] }>('/api/calendar/aliases'),
        apiFetch<{ courses: LmsCourseOption[] }>('/api/lms/courses').catch(() => ({
          courses: [],
        })),
      ]);
      setAliases(alRes.aliases || []);
      setLmsCourses(lmsRes.courses || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не вдалося завантажити еліаси');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAliases();
  }, []);

  const handleAddOrUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rawTitle.trim()) return;
    setError('');
    setSaving(true);
    try {
      await apiFetch('/api/calendar/aliases', {
        method: 'POST',
        body: JSON.stringify({
          raw_title: rawTitle.trim(),
          is_ignored: isIgnored,
          course_name: isIgnored ? '' : courseName.trim(),
          lms_course_id: isIgnored ? '' : lmsCourseId.trim(),
          thumbnail_id: isIgnored ? null : thumbnailId,
        }),
      });
      setRawTitle('');
      setCourseName('');
      setLmsCourseId('');
      setThumbnailId(null);
      setIsIgnored(false);
      await loadAliases();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Помилка збереження еліасу');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await apiFetch(`/api/calendar/aliases/${id}`, { method: 'DELETE' });
      setAliases((prev) => prev.filter((a) => a.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Помилка видалення еліасу');
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[88vh] w-full max-w-4xl flex-col rounded-2xl border border-slate-800 bg-slate-900 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4">
          <div className="flex items-center gap-2">
            <BookmarkCheck className="h-5 w-5 text-indigo-400" />
            <div>
              <h3 className="text-lg font-bold text-white">База еліасів та ігнор-список</h3>
              <p className="text-xs text-slate-400">
                Відповідності між назвами подій у Google Calendar, форматом YouTube та курсами LMS
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4">
          {/* Quick Add / Override Form */}
          <form
            onSubmit={handleAddOrUpdate}
            className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold text-slate-200">
                Додати або оновити правило вручну
              </span>
              <label className="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={isIgnored}
                  onChange={(e) => setIsIgnored(e.target.checked)}
                  className="rounded border-slate-700 bg-slate-900"
                />
                Ігнорувати (особиста подія, не урок)
              </label>
            </div>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-4">
              <input
                type="text"
                required
                value={rawTitle}
                onChange={(e) => setRawTitle(e.target.value)}
                placeholder="Назва в календарі (напр. інд.Коваленко...)"
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white placeholder-slate-500"
              />
              <input
                type="text"
                disabled={isIgnored}
                required={!isIgnored}
                value={courseName}
                onChange={(e) => setCourseName(e.target.value)}
                placeholder="Назва YouTube (Коваленко/GameSpace/...)"
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white placeholder-slate-500 disabled:opacity-40"
              />
              {lmsCourses.length > 0 ? (
                <select
                  disabled={isIgnored}
                  value={lmsCourseId}
                  onChange={(e) => setLmsCourseId(e.target.value)}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 disabled:opacity-40"
                >
                  <option value="">— LMS курс (опційно) —</option>
                  {lmsCourses.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({c.id})
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="text"
                  disabled={isIgnored}
                  value={lmsCourseId}
                  onChange={(e) => setLmsCourseId(e.target.value)}
                  placeholder="LMS Course ID (напр. 10203)"
                  className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 font-mono text-xs text-white placeholder-slate-500 disabled:opacity-40"
                />
              )}
              <div className="flex items-center gap-2">
                <select
                  disabled={isIgnored}
                  value={thumbnailId ?? ''}
                  onChange={(e) =>
                    setThumbnailId(e.target.value ? Number(e.target.value) : null)
                  }
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-slate-200 disabled:opacity-40"
                >
                  <option value="">Обкладинка</option>
                  {thumbnails.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  disabled={saving}
                  className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-40"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Додати
                </button>
              </div>
            </div>
          </form>

          {error && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
              {error}
            </div>
          )}

          {loading ? (
            <div className="py-10 text-center text-xs text-slate-400">Завантаження еліасів...</div>
          ) : aliases.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-800 py-10 text-center text-xs text-slate-400">
              У вас ще немає збережених еліасів. Вони створюються автоматично під час синхронізації з
              Google Calendar або через форму вище.
            </div>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-800">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 bg-slate-950 text-[11px] uppercase text-slate-400">
                  <tr>
                    <th className="px-3 py-2.5">Подія в Google Calendar</th>
                    <th className="px-3 py-2.5">Відповідність (YouTube / Ігнор)</th>
                    <th className="px-3 py-2.5">LMS ID</th>
                    <th className="px-3 py-2.5">Обкладинка</th>
                    <th className="px-3 py-2.5 w-12"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {aliases.map((a) => (
                    <tr key={a.id} className="hover:bg-slate-800/30">
                      <td className="px-3 py-2.5 font-medium text-slate-200">{a.raw_title}</td>
                      <td className="px-3 py-2.5">
                        {a.is_ignored ? (
                          <span className="inline-flex items-center gap-1 rounded-full border border-rose-500/40 bg-rose-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-rose-300">
                            <Ban className="h-3 w-3" />
                            Ігнорується (не урок)
                          </span>
                        ) : (
                          <span className="font-semibold text-indigo-300">{a.course_name}</span>
                        )}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-slate-300">
                        {a.lms_course_id || '—'}
                      </td>
                      <td className="px-3 py-2.5 text-slate-400">
                        {a.thumbnail_name ? `🖼 ${a.thumbnail_name}` : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        <button
                          type="button"
                          onClick={() => void handleDelete(a.id)}
                          title="Видалити еліас"
                          className="rounded-lg p-1 text-slate-400 hover:bg-rose-500/15 hover:text-rose-300"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
