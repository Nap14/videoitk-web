import React, { useEffect, useState } from 'react';
import { Copy, Link2, Trash2, UserPlus } from 'lucide-react';
import { apiFetch } from '../lib/api';
import type { InviteItem } from '../lib/types';

const STATUS_LABEL: Record<InviteItem['status'], { text: string; cls: string }> = {
  active: { text: 'Активне', cls: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300' },
  used: { text: 'Використане', cls: 'border-slate-600 bg-slate-800 text-slate-300' },
  expired: { text: 'Прострочене', cls: 'border-amber-500/40 bg-amber-500/10 text-amber-300' },
  revoked: { text: 'Скасоване', cls: 'border-rose-500/40 bg-rose-500/10 text-rose-300' },
};

function formatDate(iso: string | null): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('uk-UA', { dateStyle: 'short', timeStyle: 'short' });
}

/** Admin-only: create single-use registration links for new teachers. */
export const InvitesCard: React.FC = () => {
  const [invites, setInvites] = useState<InviteItem[]>([]);
  const [email, setEmail] = useState('');
  const [days, setDays] = useState(7);
  const [newLink, setNewLink] = useState('');
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = async () => {
    try {
      const res = await apiFetch<{ invites: InviteItem[] }>('/api/auth/invites');
      setInvites(res.invites);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не вдалося завантажити запрошення');
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setCopied(false);
    setBusy(true);
    try {
      const res = await apiFetch<{ invite: InviteItem; token: string }>('/api/auth/invites', {
        method: 'POST',
        body: JSON.stringify({ email: email.trim() || null, expires_in_days: days }),
      });
      setNewLink(`${window.location.origin}/?invite=${encodeURIComponent(res.token)}`);
      setEmail('');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не вдалося створити запрошення');
    } finally {
      setBusy(false);
    }
  };

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(newLink);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  const handleRevoke = async (id: number) => {
    if (!window.confirm('Скасувати це запрошення? Посилання перестане працювати.')) return;
    await apiFetch(`/api/auth/invites/${id}`, { method: 'DELETE' });
    await load();
  };

  return (
    <div className="flex flex-col rounded-2xl border border-indigo-500/30 bg-slate-900/80 p-6">
      <div className="mb-3 flex items-center gap-2.5">
        <UserPlus className="h-5 w-5 text-indigo-400" />
        <h2 className="text-lg font-bold text-white">Запросити викладача</h2>
      </div>
      <p className="mb-4 text-xs leading-relaxed text-slate-400">
        Реєстрація відкрита лише за посиланням. Кожне посилання одноразове. Можна прив&apos;язати його до
        конкретної пошти — тоді зареєструватися зможе тільки власник цієї адреси.
      </p>

      <form onSubmit={handleCreate} className="flex flex-wrap items-end gap-2.5">
        <div className="min-w-[200px] flex-1">
          <label className="mb-1 block text-xs font-medium text-slate-300">Пошта викладача (необов&apos;язково)</label>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="teacher@gmail.com"
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-sm text-white placeholder-slate-500"
          />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-300">Дійсне</label>
          <select
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          >
            {[1, 3, 7, 14, 30].map((d) => (
              <option key={d} value={d}>
                {d} дн.
              </option>
            ))}
          </select>
        </div>
        <button
          type="submit"
          disabled={busy}
          className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          <Link2 className="h-3.5 w-3.5" />
          {busy ? 'Створення...' : 'Створити посилання'}
        </button>
      </form>

      {error && (
        <div className="mt-3 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">{error}</div>
      )}

      {newLink && (
        <div className="mt-4 rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-3">
          <div className="mb-1.5 text-[11px] text-emerald-200">
            Скопіюйте та надішліть викладачу. Посилання показується лише один раз.
          </div>
          <div className="flex items-center gap-2">
            <input
              readOnly
              value={newLink}
              onFocus={(e) => e.target.select()}
              className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-[11px] text-slate-200"
            />
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
            >
              <Copy className="h-3.5 w-3.5" />
              {copied ? 'Скопійовано' : 'Копіювати'}
            </button>
          </div>
        </div>
      )}

      {invites.length > 0 && (
        <div className="mt-5 max-h-64 overflow-y-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-slate-500">
              <tr>
                <th className="pb-2 font-medium">Пошта</th>
                <th className="pb-2 font-medium">Статус</th>
                <th className="pb-2 font-medium">Дійсне до</th>
                <th className="pb-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {invites.map((inv) => (
                <tr key={inv.id}>
                  <td className="py-2 pr-2 text-slate-300">{inv.email || <span className="text-slate-500">будь-яка</span>}</td>
                  <td className="py-2 pr-2">
                    <span className={`rounded-full border px-2 py-0.5 text-[11px] ${STATUS_LABEL[inv.status].cls}`}>
                      {STATUS_LABEL[inv.status].text}
                    </span>
                  </td>
                  <td className="py-2 pr-2 text-slate-400">
                    {inv.status === 'used' ? formatDate(inv.used_at) : formatDate(inv.expires_at)}
                  </td>
                  <td className="py-2 text-right">
                    {inv.status === 'active' && (
                      <button
                        type="button"
                        onClick={() => handleRevoke(inv.id)}
                        title="Скасувати"
                        className="rounded-lg p-1 text-slate-500 hover:bg-rose-500/15 hover:text-rose-300"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
