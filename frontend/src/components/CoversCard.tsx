import React, { useEffect, useState } from 'react';
import { Combine, Globe, Image as ImageIcon, Lock, Trash2 } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { formatBytes } from '../lib/timezones';
import type { SchoolCover } from '../lib/types';

type Filter = 'all' | 'copies' | 'unused';

const errorText = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);

/** The most used cover, so that a merge changes as little as possible. */
const bestToKeep = (covers: SchoolCover[]) =>
  covers.reduce((best, c) => (c.used_by.length > best.used_by.length ? c : best), covers[0]);

/** «Керування» → «Обкладинки»: covers of every teacher. Join copies, delete unused ones, share. */
export const CoversCard: React.FC = () => {
  const [covers, setCovers] = useState<SchoolCover[] | null>(null);
  const [filter, setFilter] = useState<Filter>('all');
  const [selected, setSelected] = useState<number[]>([]);
  /** Merge in progress: the cover that stays */
  const [keepId, setKeepId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState('');

  const load = async () => {
    try {
      setCovers((await apiFetch<{ covers: SchoolCover[] }>('/api/admin/covers')).covers);
    } catch (e) {
      setError(errorText(e, 'Не вдалося завантажити обкладинки'));
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const all = covers || [];
  const lists: Record<Filter, SchoolCover[]> = {
    all,
    // copies side by side
    copies: all.filter((c) => c.copy_group !== null).sort((a, b) => (a.copy_group || 0) - (b.copy_group || 0)),
    unused: all.filter((c) => c.used_by.length === 0),
  };
  const shown = lists[filter];
  const chosen = all.filter((c) => selected.includes(c.id));
  const chosenInUse = chosen.some((c) => c.used_by.length > 0);

  const select = (ids: number[]) => {
    setSelected(ids);
    setKeepId(null);
    setDone('');
  };

  const run = async (action: () => Promise<string>) => {
    setBusy(true);
    setError('');
    setDone('');
    try {
      const message = await action();
      setSelected([]);
      setKeepId(null);
      setDone(message);
    } catch (e) {
      setError(errorText(e, 'Не вдалося виконати дію'));
    } finally {
      await load(); // after an error too: the list may be out of date
      setBusy(false);
    }
  };

  const merge = () =>
    run(async () => {
      const res = await apiFetch<{ freed_bytes: number }>('/api/admin/covers/merge', {
        method: 'POST',
        body: JSON.stringify({ keep_id: keepId, remove_ids: selected.filter((id) => id !== keepId) }),
      });
      return `Обкладинки об'єднано, звільнено ${formatBytes(res.freed_bytes)}.`;
    });

  const remove = () => {
    if (!window.confirm(`Видалити обкладинки (${chosen.length})? Повернути їх не можна.`)) return;
    void run(async () => {
      const res = await apiFetch<{ freed_bytes: number }>('/api/admin/covers/delete', {
        method: 'POST',
        body: JSON.stringify({ ids: selected }),
      });
      return `Видалено обкладинок: ${chosen.length}, звільнено ${formatBytes(res.freed_bytes)}.`;
    });
  };

  const toggleShare = (c: SchoolCover) =>
    run(async () => {
      await apiFetch(`/api/thumbnails/${c.id}/share`, {
        method: 'PATCH',
        body: JSON.stringify({ is_shared: !c.is_shared }),
      });
      return c.is_shared ? `«${c.name}» тепер бачить лише власник.` : `«${c.name}» тепер бачать усі викладачі.`;
    });

  const btn =
    'inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition disabled:cursor-not-allowed disabled:opacity-40';

  return (
    <section aria-labelledby="covers-title" className="space-y-4">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
        <div className="flex items-center gap-2.5">
          <ImageIcon className="h-5 w-5 text-indigo-400" />
          <h2 id="covers-title" className="text-lg font-bold text-white">Обкладинки викладачів</h2>
        </div>
        <p className="mt-1 text-xs text-slate-400">
          Об&apos;єднання залишає одну обкладинку й підставляє її всюди, де були інші вибрані. Видалити можна лише ту,
          якої немає в жодному розкладі чи календарі і з якою 60 днів не завантажували відео. Обкладинки відео, які
          вже на YouTube, не змінюються.
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          {(
            [
              ['all', 'Усі'],
              ['copies', 'Однакові'],
              ['unused', 'Без використання'],
            ] as [Filter, string][]
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              aria-pressed={filter === id}
              onClick={() => {
                setFilter(id);
                select([]);
              }}
              className={`${btn} ${filter === id ? 'border-indigo-500 bg-indigo-600 text-white' : 'border-slate-700 text-slate-300 hover:border-slate-600'}`}
            >
              {label} ({lists[id].length})
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-500/40 bg-rose-950/30 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}
      {done && (
        <div role="status" className="rounded-xl border border-emerald-500/40 bg-emerald-950/30 px-4 py-3 text-sm text-emerald-200">
          {done}
        </div>
      )}

      {shown.length > 0 && (
        <div className="sticky top-2 z-10 rounded-2xl border border-slate-700 bg-slate-900 p-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="mr-1 text-xs text-slate-300">Вибрано: {chosen.length}</span>
            <button
              type="button"
              disabled={busy}
              onClick={() => select(chosen.length ? [] : shown.map((c) => c.id))}
              className={`${btn} border-slate-700 text-slate-300 hover:border-slate-600`}
            >
              {chosen.length ? 'Зняти вибір' : 'Вибрати всі показані'}
            </button>
            <button
              type="button"
              disabled={busy || chosen.length < 2 || keepId !== null}
              onClick={() => setKeepId(bestToKeep(chosen).id)}
              className={`${btn} border-indigo-500/50 text-indigo-200 hover:bg-indigo-500/15`}
            >
              <Combine className="h-3.5 w-3.5" /> Об&apos;єднати
            </button>
            <button
              type="button"
              disabled={busy || chosen.length === 0 || chosenInUse}
              onClick={remove}
              className={`${btn} border-rose-500/50 text-rose-200 hover:bg-rose-500/15`}
            >
              <Trash2 className="h-3.5 w-3.5" /> Видалити
            </button>
            {chosenInUse && <span className="text-[11px] text-slate-500">Серед вибраних є ті, якими користуються: їх не видалити.</span>}
          </div>

          {keepId !== null && (
            <fieldset className="mt-3 border-t border-slate-800 pt-3">
              <legend className="float-left mb-2 w-full text-xs font-semibold text-slate-200">
                Яку обкладинку залишити? Інші вибрані буде видалено.
              </legend>
              <div className="clear-both flex max-h-72 flex-wrap gap-3 overflow-y-auto">
                {chosen.map((c) => (
                  <label
                    key={c.id}
                    className={`flex w-40 cursor-pointer flex-wrap items-center gap-1.5 rounded-xl border p-2 text-[11px] ${keepId === c.id ? 'border-indigo-500 bg-indigo-500/10 text-white' : 'border-slate-700 text-slate-400'}`}
                  >
                    <img src={c.image_url} alt="" className="aspect-video w-full rounded-lg object-cover" />
                    <input type="radio" name="keep-cover" checked={keepId === c.id} onChange={() => setKeepId(c.id)} />
                    <span className="min-w-0 flex-1 truncate">{c.name} · {c.owner_name}</span>
                  </label>
                ))}
              </div>
              <div className="mt-3 flex gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void merge()}
                  className={`${btn} border-indigo-500 bg-indigo-600 text-white hover:bg-indigo-500`}
                >
                  Залишити вибрану, інші видалити
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setKeepId(null)}
                  className={`${btn} border-slate-700 text-slate-300`}
                >
                  Скасувати
                </button>
              </div>
            </fieldset>
          )}
        </div>
      )}

      {!covers && !error && <div className="text-sm text-slate-400">Завантаження…</div>}
      {covers && shown.length === 0 && (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">
          {filter === 'copies' ? 'Однакових обкладинок немає.' : filter === 'unused' ? 'Усі обкладинки використовуються.' : 'Обкладинок ще немає.'}
        </div>
      )}

      <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
        {shown.map((c) => {
          const on = selected.includes(c.id);
          return (
            <li key={c.id} className={`overflow-hidden rounded-2xl border bg-slate-900/80 ${on ? 'border-indigo-500' : 'border-slate-800'}`}>
              <label className="block cursor-pointer">
                <img src={c.image_url} alt="" loading="lazy" className="aspect-video w-full bg-slate-950 object-cover" />
                <span className="flex items-center gap-2 px-3 pt-3 text-sm font-semibold text-white">
                  <input
                    type="checkbox"
                    aria-label={`Вибрати: ${c.name}, ${c.owner_name}`}
                    checked={on}
                    disabled={busy}
                    onChange={() => select(on ? selected.filter((id) => id !== c.id) : [...selected, c.id])}
                  />
                  <span className="truncate" title={c.name}>{c.name}</span>
                </span>
              </label>
              <div className="flex items-end justify-between gap-2 p-3 pt-1 text-[11px] text-slate-400">
                <div className="min-w-0">
                  <div>{c.owner_name} · {c.width}×{c.height} · {formatBytes(c.size_bytes)}</div>
                  <div className={c.used_by.length ? 'text-slate-300' : 'text-amber-300'}>
                    {c.used_by.length ? `Використовують: ${c.used_by.join(', ')}` : 'Ніхто не використовує'}
                  </div>
                  {c.copy_group !== null && <div className="text-sky-300">Є така сама</div>}
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void toggleShare(c)}
                  aria-label={`${c.is_shared ? 'Зробити приватною' : 'Зробити спільною'}: ${c.name}`}
                  title={c.is_shared ? 'Бачать усі викладачі. Зробити приватною' : 'Бачить лише власник. Зробити спільною'}
                  className={`shrink-0 rounded-lg p-1.5 ${c.is_shared ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:bg-slate-800'}`}
                >
                  {c.is_shared ? <Globe className="h-4 w-4" /> : <Lock className="h-4 w-4" />}
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
};
