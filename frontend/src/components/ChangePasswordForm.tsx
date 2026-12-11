import React, { useState } from 'react';
import { KeyRound } from 'lucide-react';
import { apiFetch } from '../lib/api';

/** Collapsed by default: a small "Змінити пароль" button that expands into the form. */
export const ChangePasswordForm: React.FC = () => {
  const [open, setOpen] = useState(false);
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [repeat, setRepeat] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    if (next !== repeat) {
      setMsg({ ok: false, text: 'Нові паролі не збігаються' });
      return;
    }
    setBusy(true);
    try {
      await apiFetch('/api/auth/change-password', {
        method: 'POST',
        body: JSON.stringify({ current_password: current, new_password: next }),
      });
      setCurrent('');
      setNext('');
      setRepeat('');
      setOpen(false);
      setMsg({ ok: true, text: 'Пароль змінено' });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : 'Не вдалося змінити пароль' });
    } finally {
      setBusy(false);
    }
  };

  const inputCls =
    'w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-sm text-white placeholder-slate-500';

  const close = () => {
    setOpen(false);
    setCurrent('');
    setNext('');
    setRepeat('');
    setMsg(null);
  };

  if (!open) {
    return (
      <div className="flex items-center gap-3 border-t border-slate-800 pt-4">
        <button
          type="button"
          onClick={() => {
            setMsg(null);
            setOpen(true);
          }}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-400 hover:text-white"
        >
          <KeyRound className="h-3.5 w-3.5" />
          Змінити пароль
        </button>
        {msg?.ok && <span className="text-xs text-emerald-300">{msg.text}</span>}
      </div>
    );
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-2.5 border-t border-slate-800 pt-4">
      <div className="text-xs font-semibold text-slate-200">Змінити пароль</div>
      <input
        type="password"
        // eslint-disable-next-line jsx-a11y/no-autofocus -- the form opens on the user's click, focus follows it
        autoFocus
        autoComplete="current-password"
        required
        value={current}
        onChange={(e) => setCurrent(e.target.value)}
        placeholder="Поточний пароль"
        className={inputCls}
      />
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        <input
          type="password"
          autoComplete="new-password"
          required
          minLength={8}
          value={next}
          onChange={(e) => setNext(e.target.value)}
          placeholder="Новий (8+, літери й цифри)"
          className={inputCls}
        />
        <input
          type="password"
          autoComplete="new-password"
          required
          value={repeat}
          onChange={(e) => setRepeat(e.target.value)}
          placeholder="Повторіть новий"
          className={inputCls}
        />
      </div>
      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={busy}
          className="rounded-xl border border-slate-700 bg-slate-950 px-4 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-800 disabled:opacity-50"
        >
          {busy ? 'Збереження...' : 'Змінити пароль'}
        </button>
        <button type="button" onClick={close} className="text-xs text-slate-400 hover:text-white">
          Скасувати
        </button>
        {msg && <span className={`text-xs ${msg.ok ? 'text-emerald-300' : 'text-rose-300'}`}>{msg.text}</span>}
      </div>
    </form>
  );
};
