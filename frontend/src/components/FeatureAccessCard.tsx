import React, { useEffect, useState } from 'react';
import { Search } from 'lucide-react';
import { apiFetch } from '../lib/api';

interface FeatureInfo {
  key: string;
  label: string;
  description: string;
  /** Works only together with this feature */
  requires: string | null;
}

interface Account {
  id: number;
  name: string;
  email: string;
  role: string;
  features: Record<string, boolean>;
  /** The superadmin has everything: nothing to switch */
  locked: boolean;
}

const ROLE_LABEL: Record<string, string> = { teacher: 'викладач', admin: 'адмін', superadmin: 'суперадмін' };

/** Which account has which feature. A switch is saved at once. */
export const FeatureAccessCard: React.FC = () => {
  const [features, setFeatures] = useState<FeatureInfo[]>([]);
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [search, setSearch] = useState('');
  /** "accountId:feature" being saved */
  const [saving, setSaving] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    apiFetch<{ features: FeatureInfo[]; accounts: Account[] }>('/api/admin/features')
      .then((res) => {
        setFeatures(res.features);
        setAccounts(res.accounts);
      })
      .catch((e) => setError(e instanceof Error ? e.message : 'Не вдалося завантажити акаунти'));
  }, []);

  const toggle = async (a: Account, f: FeatureInfo) => {
    setSaving(`${a.id}:${f.key}`);
    setError('');
    try {
      const res = await apiFetch<{ account: Account }>(`/api/admin/users/${a.id}/features/${f.key}`, {
        method: 'PUT',
        body: JSON.stringify({ enabled: !a.features[f.key] }),
      });
      setAccounts((prev) => (prev || []).map((x) => (x.id === a.id ? res.account : x)));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Не вдалося змінити доступ');
    } finally {
      setSaving('');
    }
  };

  const q = search.trim().toLowerCase();
  const shown = (accounts || []).filter((a) => !q || `${a.name} ${a.email}`.toLowerCase().includes(q));
  const labelOf = (key: string | null) => features.find((f) => f.key === key)?.label || '';

  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/70">
      <div className="flex flex-wrap items-center justify-between gap-3 p-5">
        <div>
          <h2 className="text-lg font-bold text-white">Доступ до фіч</h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Зберігається одразу, викладач побачить зміну після оновлення сторінки. Вимкнення лише ховає фічу:
            підключення й налаштування викладача лишаються.
          </p>
        </div>
        <div className="relative">
          <Search className="absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
          <input
            type="search"
            aria-label="Пошук акаунта"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Ім'я або пошта"
            className="w-60 rounded-xl border border-slate-700 bg-slate-950 py-2 pl-9 pr-3 text-xs text-white placeholder-slate-500"
          />
        </div>
      </div>

      {error && (
        <div role="alert" className="mx-5 mb-4 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}
      {!accounts && !error && <div className="px-5 pb-5 text-sm text-slate-400">Завантаження…</div>}

      {accounts && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-y border-slate-800 bg-slate-950/60 text-left align-top">
                <th className="px-5 py-3 text-xs font-semibold text-slate-300">Акаунт</th>
                {features.map((f) => (
                  <th key={f.key} className="w-52 px-4 py-3">
                    <div className="text-xs font-semibold text-slate-200">{f.label}</div>
                    <div className="mt-0.5 text-[11px] font-normal text-slate-500">{f.description}</div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {shown.map((a) => (
                <tr key={a.id}>
                  <td className="px-5 py-3">
                    <div className="font-semibold text-slate-100">{a.name}</div>
                    <div className="text-[11px] text-slate-500">
                      {a.email} · {ROLE_LABEL[a.role] || a.role}
                    </div>
                  </td>
                  {features.map((f) => {
                    const on = a.features[f.key];
                    const blocked = Boolean(f.requires && !a.features[f.requires]);
                    return (
                      <td key={f.key} className="px-4 py-3">
                        {a.locked ? (
                          <span className="text-[11px] text-slate-500">завжди</span>
                        ) : (
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              role="switch"
                              aria-checked={on}
                              aria-label={`${f.label}: ${a.name}`}
                              disabled={blocked || saving !== ''}
                              onClick={() => void toggle(a, f)}
                              className={`relative h-5 w-9 shrink-0 rounded-full transition disabled:cursor-not-allowed ${
                                on ? 'bg-emerald-500' : 'bg-slate-700'
                              } ${blocked || saving === `${a.id}:${f.key}` ? 'opacity-40' : ''}`}
                            >
                              <span
                                className={`absolute left-0.5 top-0.5 h-4 w-4 rounded-full bg-white transition-transform ${
                                  on ? 'translate-x-4' : ''
                                }`}
                              />
                            </button>
                            {blocked && <span className="text-[11px] text-slate-500">потрібен «{labelOf(f.requires)}»</span>}
                          </div>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
              {shown.length === 0 && (
                <tr>
                  <td colSpan={features.length + 1} className="px-5 py-6 text-center text-xs text-slate-500">
                    Нікого не знайдено
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
