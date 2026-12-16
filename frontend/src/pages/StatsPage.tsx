import React, { useEffect, useState } from 'react';
import { BarChart3, CheckCircle2, Info, RefreshCw, XCircle } from 'lucide-react';
import { StorageCard } from '../components/StorageCard';
import { apiFetch } from '../lib/api';

interface TeacherStats {
  id: number;
  name: string;
  email: string;
  role: string;
  joined_at: string | null;
  youtube: 'personal' | 'shared' | 'none';
  lms_token_set: boolean;
  lms_token_ok: boolean | null;
  lms_checked_at: string | null;
  lms_synced: number;
  last_lms_sync_at: string | null;
  videos_total: number;
  videos_recent: number;
  videos_failed: number;
  last_upload_at: string | null;
  schedule_slots: number;
  calendar_sync: boolean;
  own_thumbnails: number;
  active_recently: boolean;
}

interface StatsResponse {
  active_days: number;
  generated_at: string;
  totals: {
    users: number;
    active_recently: number;
    with_schedule: number;
    using_lms: number;
    videos_total: number;
    videos_recent: number;
    lms_synced: number;
  };
  teachers: TeacherStats[];
}

const ROLE_LABEL: Record<string, string> = { teacher: 'викладач', admin: 'адмін', superadmin: 'суперадмін' };

function fmtDate(iso: string | null): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleDateString('uk-UA', { day: '2-digit', month: '2-digit', year: '2-digit' });
}

function ago(iso: string | null): string {
  if (!iso) return '';
  // calendar days in the viewer's zone, not 24h blocks ("yesterday evening" is not "today")
  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((startOfDay(new Date()) - startOfDay(new Date(iso))) / 86400000);
  if (days <= 0) return 'сьогодні';
  if (days === 1) return 'вчора';
  return `${days} дн. тому`;
}

const Yes: React.FC<{ title?: string }> = ({ title }) => (
  <span title={title}>
    <CheckCircle2 className="inline h-4 w-4 text-emerald-400" aria-label="так" />
  </span>
);
const No: React.FC = () => <XCircle className="inline h-4 w-4 text-slate-600" aria-label="ні" />;

const Tile: React.FC<{ label: string; value: React.ReactNode; hint?: string }> = ({ label, value, hint }) => (
  <div className="rounded-2xl border border-slate-800 bg-slate-900/70 px-4 py-3">
    <div className="text-[11px] uppercase tracking-wide text-slate-400">{label}</div>
    <div className="mt-1 text-2xl font-bold tabular-nums text-white">{value}</div>
    {hint && <div className="text-[11px] text-slate-500">{hint}</div>}
  </div>
);

export const StatsPage: React.FC = () => {
  const [data, setData] = useState<StatsResponse | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    setError('');
    try {
      setData(await apiFetch<StatsResponse>('/api/admin/stats'));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не вдалося завантажити статистику');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const t = data?.totals;
  const days = data?.active_days ?? 30;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
        <div className="flex items-center gap-3">
          <BarChart3 className="h-6 w-6 text-indigo-400" />
          <div>
            <h2 className="text-lg font-bold text-white">Статистика використання</h2>
            <p className="text-xs text-slate-400">Видно лише суперадміну. Лише лічильники й дати, без вмісту відео й токенів.</p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:border-indigo-500/60 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Оновити
        </button>
      </div>

      {error && <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 px-4 py-3 text-sm text-rose-200">{error}</div>}

      {t && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <Tile label="Користувачів" value={t.users} />
          <Tile label={`Активні (${days} дн.)`} value={t.active_recently} hint="завантажували відео" />
          <Tile label="Мають розклад" value={t.with_schedule} />
          <Tile label="Синхронізують LMS" value={t.using_lms} />
          <Tile label="Відео всього" value={t.videos_total} hint={`${t.videos_recent} за ${days} дн.`} />
          <Tile label="Синхронізовано в LMS" value={t.lms_synced} />
        </div>
      )}

      <StorageCard />

      {data && (
        <div className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/70">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-slate-950/80 uppercase text-slate-400">
                <tr>
                  <th className="px-4 py-3">Користувач</th>
                  <th className="px-4 py-3">Приєднався</th>
                  <th className="px-4 py-3">YouTube</th>
                  <th className="px-4 py-3 text-right">Відео</th>
                  <th className="px-4 py-3">Останнє відео</th>
                  <th className="px-4 py-3">Токен LMS</th>
                  <th className="px-4 py-3 text-right">В LMS</th>
                  <th className="px-4 py-3 text-right">Слотів</th>
                  <th className="px-4 py-3 text-center">Календар</th>
                  <th className="px-4 py-3 text-right">Обкладинок</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {data.teachers.map((u) => (
                  <tr key={u.id} className={u.active_recently ? '' : 'text-slate-400'}>
                    <td className="px-4 py-3">
                      <div className="font-semibold text-slate-100">{u.name}</div>
                      <div className="text-[11px] text-slate-500">
                        {u.email} · {ROLE_LABEL[u.role] || u.role}
                      </div>
                    </td>
                    <td className="px-4 py-3 tabular-nums">{fmtDate(u.joined_at)}</td>
                    <td className="px-4 py-3">
                      {u.youtube === 'personal' ? 'власний канал' : u.youtube === 'shared' ? 'спільний' : <No />}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      <span className="font-semibold text-slate-100">{u.videos_total}</span>
                      {u.videos_recent > 0 && <span className="text-emerald-400"> +{u.videos_recent}</span>}
                      {u.videos_failed > 0 && (
                        <div className="text-[11px] text-rose-300" title="Завантаження з помилкою (могли повторити пізніше)">
                          {u.videos_failed} з помилкою
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3 tabular-nums">
                      {fmtDate(u.last_upload_at)}
                      {u.last_upload_at && <div className="text-[11px] text-slate-500">{ago(u.last_upload_at)}</div>}
                    </td>
                    <td className="px-4 py-3">
                      {!u.lms_token_set ? (
                        <No />
                      ) : u.lms_token_ok === false ? (
                        <span className="text-amber-300" title={`Перевірено ${fmtDate(u.lms_checked_at)}`}>
                          недійсний
                        </span>
                      ) : (
                        <Yes title={u.lms_checked_at ? `Перевірено ${fmtDate(u.lms_checked_at)}` : undefined} />
                      )}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      {u.lms_synced}
                      {u.last_lms_sync_at && <div className="text-[11px] text-slate-500">{ago(u.last_lms_sync_at)}</div>}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">{u.schedule_slots}</td>
                    <td className="px-4 py-3 text-center">{u.calendar_sync ? <Yes /> : <No />}</td>
                    <td className="px-4 py-3 text-right tabular-nums">{u.own_thumbnails}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-start gap-2 border-t border-slate-800 px-4 py-3 text-[11px] text-slate-500">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>
              «+N» означає відео за останні {days} дн. Активність рахується лише за завантаженнями: входи на сайт не
              відстежуються. Сірим позначено тих, хто за цей час нічого не завантажував.
            </span>
          </div>
        </div>
      )}
    </div>
  );
};
