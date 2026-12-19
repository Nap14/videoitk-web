import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import { Search, X } from 'lucide-react';
import { apiFetch } from '../lib/api';

export interface LmsLesson {
  id: number;
  name: string;
  section: string;
}

interface Props {
  recordId: number;
  /** "Python 16.12.2026" — what the video is, so the teacher knows which lesson to look for */
  videoLabel: string;
  onClose: () => void;
  /** The teacher picked a lesson: add the video to it */
  onPick: (lesson: LmsLesson) => void;
}

/** When no LMS lesson has the lesson date in its name, the teacher picks the lesson from the course list. */
export const LmsLessonPicker: React.FC<Props> = ({ recordId, videoLabel, onClose, onPick }) => {
  const uid = useId();
  const [lessons, setLessons] = useState<LmsLesson[] | null>(null);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const searchRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let alive = true;
    apiFetch<{ lessons: LmsLesson[] }>(`/api/lms/sync-record/${recordId}/lessons`)
      .then((res) => alive && setLessons(res.lessons))
      .catch((err: unknown) => alive && setError(err instanceof Error ? err.message : 'Не вдалося завантажити уроки'));
    return () => {
      alive = false;
    };
  }, [recordId]);

  useEffect(() => {
    searchRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const shown = useMemo(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const all = lessons || [];
    // the newest lessons are at the end of a course: show them first
    return [...all].reverse().filter((l) => words.every((w) => `${l.name} ${l.section}`.toLowerCase().includes(w)));
  }, [lessons, query]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-3 backdrop-blur-sm sm:p-5">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${uid}-title`}
        className="flex max-h-[85vh] w-full max-w-xl flex-col rounded-2xl border border-slate-800 bg-slate-900 shadow-2xl"
      >
        <div className="relative border-b border-slate-800 py-3.5 pl-5 pr-14">
          <h2 id={`${uid}-title`} className="text-base font-bold text-white">
            Оберіть урок у LMS
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            У курсі немає уроку з датою відео в назві. Виберіть, до якого уроку додати відео «{videoLabel}».
          </p>
          <button
            type="button"
            onClick={onClose}
            aria-label="Закрити"
            className="absolute right-4 top-3.5 rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="border-b border-slate-800 px-5 py-3">
          <label className="flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2">
            <Search className="h-4 w-4 text-slate-500" />
            <input
              ref={searchRef}
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Пошук за назвою уроку"
              aria-label="Пошук за назвою уроку"
              className="w-full bg-transparent text-sm text-white placeholder:text-slate-500 focus:outline-none"
            />
          </label>
        </div>

        <div className="min-h-[8rem] overflow-y-auto px-2 py-2">
          {error ? (
            <p role="alert" className="px-3 py-4 text-sm text-rose-300">
              {error}
            </p>
          ) : lessons === null ? (
            <p className="px-3 py-4 text-sm text-slate-400">Завантажую уроки курсу…</p>
          ) : shown.length === 0 ? (
            <p className="px-3 py-4 text-sm text-slate-400">
              {lessons.length ? 'Нічого не знайдено' : 'У цьому курсі ще немає уроків'}
            </p>
          ) : (
            <ul aria-label="Уроки курсу" className="space-y-0.5">
              {shown.map((l) => (
                <li key={l.id}>
                  <button
                    type="button"
                    onClick={() => onPick(l)}
                    className="w-full rounded-lg px-3 py-2 text-left hover:bg-slate-800 focus:bg-slate-800 focus:outline-none"
                  >
                    <span className="block text-sm text-slate-100">{l.name}</span>
                    {l.section && <span className="block text-[11px] text-slate-500">{l.section}</span>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
};
