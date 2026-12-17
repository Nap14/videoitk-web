import React, { useEffect, useRef, useState } from 'react';
import { BookOpen, Pencil, Plus, Trash2 } from 'lucide-react';
import { apiFetch } from '../lib/api';
import type { ErrorGuide } from '../lib/types';

interface Draft {
  /** null = a new guide */
  id: number | null;
  title: string;
  phrases: string;
  steps: string;
}

interface Props {
  /** Opens a new guide with this error's text already filled in */
  newFor: { text: string } | null;
  onChanged: () => Promise<void>;
}

const FIELD = 'mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100';
const message = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);

/** Superadmin only: the steps teachers see under «Що робити?». */
export const ErrorGuidesCard: React.FC<Props> = ({ newFor, onChanged }) => {
  const [guides, setGuides] = useState<ErrorGuide[] | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const titleInput = useRef<HTMLInputElement>(null);

  const load = async () => {
    try {
      setGuides((await apiFetch<{ guides: ErrorGuide[] }>('/api/admin/error-guides')).guides);
    } catch (e) {
      setError(message(e, 'Не вдалося завантажити інструкції'));
    }
  };

  useEffect(() => {
    void load();
  }, []);

  useEffect(() => {
    if (newFor) setDraft({ id: null, title: '', phrases: newFor.text, steps: '' });
  }, [newFor]);

  const draftKey = draft && `${draft.id}`;
  useEffect(() => {
    if (draftKey) titleInput.current?.focus(); // also scrolls to the form
  }, [draftKey, newFor]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft) return;
    setSaving(true);
    setError('');
    try {
      await apiFetch(`/api/admin/error-guides${draft.id === null ? '' : `/${draft.id}`}`, {
        method: draft.id === null ? 'POST' : 'PUT',
        body: JSON.stringify({
          title: draft.title,
          phrases: draft.phrases.split('\n'),
          steps: draft.steps.split('\n'),
        }),
      });
      setDraft(null);
      await Promise.all([load(), onChanged()]);
    } catch (err) {
      setError(message(err, 'Не вдалося зберегти інструкцію'));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (g: ErrorGuide) => {
    if (!window.confirm(`Видалити інструкцію «${g.title}»?`)) return;
    setError('');
    try {
      await apiFetch(`/api/admin/error-guides/${g.id}`, { method: 'DELETE' });
      if (draft?.id === g.id) setDraft(null);
      await Promise.all([load(), onChanged()]);
    } catch (err) {
      setError(message(err, 'Не вдалося видалити інструкцію'));
    }
  };

  return (
    <section aria-labelledby="guides-title" className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <BookOpen className="h-5 w-5 text-indigo-400" />
          <div>
            <h2 id="guides-title" className="font-bold text-white">Інструкції для викладачів</h2>
            <p className="text-xs text-slate-400">
              Викладач бачить їх біля помилки за кнопкою «Що робити?». Зміни діють одразу.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setDraft({ id: null, title: '', phrases: '', steps: '' })}
          className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500"
        >
          <Plus className="h-3.5 w-3.5" /> Нова інструкція
        </button>
      </div>

      {error && <div role="alert" className="mt-3 text-sm text-rose-200">{error}</div>}

      {draft && (
        <form
          aria-label={draft.id === null ? 'Нова інструкція' : 'Редагування інструкції'}
          onSubmit={(e) => void save(e)}
          className="mt-4 space-y-3 rounded-xl border border-indigo-500/40 bg-slate-950/50 p-4 text-xs text-slate-300"
        >
          <label className="block">
            Назва
            <input
              ref={titleInput}
              required
              maxLength={120}
              value={draft.title}
              onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              className={FIELD}
            />
          </label>
          <label className="block">
            Фраза з тексту помилки (кожна з нового рядка)
            <textarea
              required
              rows={3}
              aria-describedby="phrases-hint"
              value={draft.phrases}
              onChange={(e) => setDraft({ ...draft, phrases: e.target.value })}
              className={FIELD}
            />
          </label>
          <p id="phrases-hint" className="text-slate-500">
            Залиште лише ту частину, яка щоразу однакова: без дат, номерів курсів і назв. Наприклад, «не знайдено в курсі».
          </p>
          <label className="block">
            Кроки (кожен з нового рядка)
            <textarea
              required
              rows={5}
              value={draft.steps}
              onChange={(e) => setDraft({ ...draft, steps: e.target.value })}
              className={FIELD}
            />
          </label>
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={saving}
              className="rounded-xl bg-indigo-600 px-4 py-1.5 font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              Зберегти
            </button>
            <button
              type="button"
              onClick={() => setDraft(null)}
              className="rounded-xl border border-slate-700 px-4 py-1.5 font-semibold text-slate-200 hover:bg-slate-800"
            >
              Скасувати
            </button>
          </div>
        </form>
      )}

      <ul className="mt-4 divide-y divide-slate-800 border-t border-slate-800">
        {guides?.map((g) => (
          <li key={g.id} className="flex items-start justify-between gap-3 py-3">
            <details className="min-w-0 flex-1">
              <summary className="cursor-pointer text-sm font-semibold text-slate-100">{g.title}</summary>
              <div className="mt-2 break-words text-xs text-slate-500">
                Фрази: {g.phrases.map((p) => `«${p}»`).join(', ')}
              </div>
              <ol className="ml-4 mt-1.5 list-decimal space-y-1 text-xs text-slate-300">
                {g.steps.map((step) => <li key={step}>{step}</li>)}
              </ol>
            </details>
            <div className="flex shrink-0 gap-1">
              <button
                type="button"
                aria-label={`Редагувати «${g.title}»`}
                onClick={() =>
                  setDraft({ id: g.id, title: g.title, phrases: g.phrases.join('\n'), steps: g.steps.join('\n') })
                }
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <Pencil className="h-4 w-4" />
              </button>
              <button
                type="button"
                aria-label={`Видалити «${g.title}»`}
                onClick={() => void remove(g)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-500/15 hover:text-rose-400"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
};
