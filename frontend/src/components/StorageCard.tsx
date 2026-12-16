import React, { useEffect, useState } from 'react';
import { HardDrive, RefreshCw } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { formatBytes } from '../lib/timezones';

type Part = 'covers' | 'database' | 'backups' | 'app' | 'other';

interface StorageResponse {
  measured_at: string;
  used_bytes: number;
  /** null = the plan's limit is not configured */
  limit_bytes: number | null;
  parts: Record<Part, number>;
  covers_by_teacher: { name: string; count: number; bytes: number }[];
}

const PARTS: { key: Part; label: string; color: string }[] = [
  { key: 'app', label: 'Програма', color: 'bg-indigo-500' },
  { key: 'backups', label: 'Бекапи', color: 'bg-sky-500' },
  { key: 'database', label: 'База даних', color: 'bg-violet-500' },
  { key: 'covers', label: 'Обкладинки', color: 'bg-emerald-500' },
  { key: 'other', label: 'Інше', color: 'bg-slate-500' },
];

/** Superadmin only: how full the hosting plan's disk is. */
export const StorageCard: React.FC = () => {
  const [data, setData] = useState<StorageResponse | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const load = async (refresh: boolean) => {
    setLoading(true);
    setError('');
    try {
      setData(await apiFetch<StorageResponse>(`/api/admin/storage${refresh ? '?refresh=true' : ''}`));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не вдалося порахувати місце на диску');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load(false);
  }, []);

  const percent = data?.limit_bytes ? Math.round((data.used_bytes / data.limit_bytes) * 100) : null;
  const scale = data ? Math.max(data.limit_bytes || 0, data.used_bytes, 1) : 1;
  const warning =
    percent === null || percent < 80
      ? null
      : percent < 90
        ? { text: 'Місця залишається мало.', cls: 'text-amber-300' }
        : { text: 'Місце майже закінчилося: нові обкладинки й записи можуть не зберегтися.', cls: 'text-rose-300' };

  return (
    <section aria-labelledby="storage-title" className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <HardDrive className="h-5 w-5 text-indigo-400" />
          <h3 id="storage-title" className="font-bold text-white">Місце на диску</h3>
        </div>
        <button
          type="button"
          onClick={() => void load(true)}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:border-indigo-500/60 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Перерахувати
        </button>
      </div>

      {error && <div role="alert" className="mt-3 text-sm text-rose-200">{error}</div>}
      {!data && !error && <div className="mt-3 text-sm text-slate-400">Рахую…</div>}

      {data && (
        <>
          <div className="mt-3 text-sm text-slate-200">
            Зайнято <b className="text-white">{formatBytes(data.used_bytes)}</b>
            {data.limit_bytes && ` з ${formatBytes(data.limit_bytes)} (${percent}%)`}
            {warning && <span className={`ml-2 font-semibold ${warning.cls}`}>{warning.text}</span>}
          </div>
          <div aria-hidden className="mt-2 flex h-3 overflow-hidden rounded-full bg-slate-800">
            {PARTS.map((p) => (
              <div key={p.key} className={p.color} style={{ width: `${(data.parts[p.key] / scale) * 100}%` }} />
            ))}
          </div>
          <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5 text-xs text-slate-300">
            {PARTS.filter((p) => data.parts[p.key] > 0).map((p) => (
              <li key={p.key} className="inline-flex items-center gap-1.5">
                <span aria-hidden className={`h-2.5 w-2.5 rounded-full ${p.color}`} />
                {p.label}: <span className="tabular-nums text-white">{formatBytes(data.parts[p.key])}</span>
              </li>
            ))}
          </ul>
          {data.covers_by_teacher.length > 0 && (
            <p className="mt-3 text-xs text-slate-400">
              Обкладинки за викладачами:{' '}
              {data.covers_by_teacher.map((t) => `${t.name}: ${t.count} шт., ${formatBytes(t.bytes)}`).join(' · ')}
            </p>
          )}
          <p className="mt-2 text-[11px] text-slate-500">
            Пораховано {new Date(data.measured_at).toLocaleString('uk-UA', { dateStyle: 'short', timeStyle: 'short' })}.
            Пошта хостингу сюди не входить, точна цифра є в панелі хостингу.
          </p>
        </>
      )}
    </section>
  );
};
