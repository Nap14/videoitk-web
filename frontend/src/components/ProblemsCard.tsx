import React, { useState } from 'react';
import { AlertTriangle, Check, CheckCircle2, ExternalLink, RefreshCw } from 'lucide-react';

import { ErrorGuidesCard } from './ErrorGuidesCard';
import { apiFetch } from '../lib/api';
import type { ErrorGuide } from '../lib/types';

type Kind = 'youtube' | 'lms' | 'channel';

interface Problem {
  id: number;
  kind: Kind;
  teacher: string;
  course: string;
  lesson_date: string;
  lesson_name: string | null;
  youtube_url: string | null;
  happened_at: string;
  details: string;
  guide: ErrorGuide | null;
}

export interface ProblemsResponse {
  days: number;
  problems: Problem[];
}

const KIND: Record<Kind, { label: string; cls: string }> = {
  youtube: { label: 'Відео не завантажено', cls: 'border-rose-500/40 bg-rose-950/40 text-rose-200' },
  lms: { label: 'Не додано в LMS', cls: 'border-amber-500/40 bg-amber-950/40 text-amber-200' },
  channel: { label: 'Обкладинка або плейлист', cls: 'border-slate-600 bg-slate-800 text-slate-200' },
};

interface Props {
  data: ProblemsResponse | null;
  error: string;
  onReload: () => Promise<void>;
}

/** Superadmin only: uploads of every teacher that went wrong and are not fixed yet. */
export const ProblemsCard: React.FC<Props> = ({ data, error, onReload }) => {
  const [loading, setLoading] = useState(false);
  /** An error without a guide, to write one for it */
  const [busyId, setBusyId] = useState<number | null>(null);
  const [actionError, setActionError] = useState('');
  /** Just marked as solved: can be taken back */
  const [solved, setSolved] = useState<Problem | null>(null);
  const [newFor, setNewFor] = useState<{ text: string } | null>(null);

  const reload = async () => {
    setLoading(true);
    await onReload();
    setLoading(false);
  };

  const setResolved = async (p: Problem, resolved: boolean) => {
    setBusyId(p.id);
    setActionError('');
    try {
      await apiFetch(`/api/admin/problems/${p.id}/resolved`, { method: 'PUT', body: JSON.stringify({ resolved }) });
      setSolved(resolved ? p : null);
      await onReload();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : 'Не вдалося зберегти');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-5">
      <section aria-labelledby="problems-title" className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <AlertTriangle className="h-5 w-5 text-amber-400" />
            <div>
              <h2 id="problems-title" className="font-bold text-white">Помилки завантажень</h2>
              <p className="text-xs text-slate-400">
                Усі викладачі, останні {data?.days ?? 14} днів. Виправлені помилки LMS і завантаження зникають самі, решту позначте «Вирішено».
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => void reload()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:border-indigo-500/60 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Оновити
          </button>
        </div>

        {error && <div role="alert" className="mt-3 text-sm text-rose-200">{error}</div>}
        {actionError && <div role="alert" className="mt-3 text-sm text-rose-200">{actionError}</div>}
        {solved && (
          <div role="status" className="mt-3 flex flex-wrap items-center gap-3 text-sm text-emerald-300">
            Прибрано зі списку: {solved.teacher}, {solved.course}
            <button
              type="button"
              disabled={busyId !== null}
              onClick={() => void setResolved(solved, false)}
              className="text-xs font-semibold text-indigo-300 hover:underline disabled:opacity-50"
            >
              Повернути
            </button>
          </div>
        )}
        {!data && !error && <div className="mt-3 text-sm text-slate-400">Завантажую…</div>}
        {data?.problems.length === 0 && (
          <div className="mt-4 flex items-center gap-2 text-sm text-emerald-300">
            <CheckCircle2 className="h-4 w-4" /> Помилок немає
          </div>
        )}

        {!!data?.problems.length && (
          <ul className="mt-4 divide-y divide-slate-800 border-t border-slate-800">
            {data.problems.map((p) => (
              <li key={p.id} className="space-y-1.5 py-4">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-sm">
                  <span className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${KIND[p.kind].cls}`}>
                    {KIND[p.kind].label}
                  </span>
                  <span className="font-semibold text-white">{p.teacher}</span>
                  <span className="text-xs tabular-nums text-slate-400">
                    {new Date(p.happened_at).toLocaleString('uk-UA', { dateStyle: 'short', timeStyle: 'short' })}
                  </span>
                  <button
                    type="button"
                    disabled={busyId !== null}
                    onClick={() => void setResolved(p, true)}
                    className="ml-auto inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 px-2 py-1 text-[11px] font-semibold text-emerald-300 hover:bg-emerald-500/10 disabled:opacity-50"
                  >
                    <Check className="h-3 w-3" /> Вирішено
                  </button>
                </div>
                <div className="text-sm text-slate-300">
                  {p.course}, урок {p.lesson_date}
                  {p.lesson_name && <> · «{p.lesson_name}»</>}
                  {p.youtube_url && (
                    <a
                      href={p.youtube_url}
                      target="_blank"
                      rel="noreferrer"
                      className="ml-2 inline-flex items-center gap-1 text-xs text-indigo-300 hover:underline"
                    >
                      відео <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                </div>
                <div className="break-words text-sm text-rose-200">{p.details}</div>
                {p.guide ? (
                  <div className="text-xs text-slate-400">
                    <b className="text-slate-300">Що зробити викладачу:</b>
                    <ol className="ml-4 mt-1 list-decimal space-y-0.5">
                      {p.guide.steps.map((step) => <li key={step}>{step}</li>)}
                    </ol>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => setNewFor({ text: p.details })}
                    className="text-xs font-semibold text-indigo-300 hover:underline"
                  >
                    Інструкції ще немає. Написати
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
      <ErrorGuidesCard newFor={newFor} onChanged={onReload} />
    </div>
  );
};
