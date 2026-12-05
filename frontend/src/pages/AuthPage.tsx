import React, { useEffect, useState } from 'react';
import { Video, Mail, Lock, User as UserIcon } from 'lucide-react';
import { apiFetch, setStoredToken } from '../lib/api';
import { detectBrowserTimezone } from '../lib/timezones';
import type { UserProfile } from '../lib/types';

interface AuthPageProps {
  onAuthenticated: (user: UserProfile) => void;
}

function readInviteToken(): string {
  return new URLSearchParams(window.location.search).get('invite')?.trim() || '';
}

function clearInviteFromUrl(): void {
  const url = new URL(window.location.href);
  url.searchParams.delete('invite');
  window.history.replaceState(null, '', url.pathname + url.search + url.hash);
}

export const AuthPage: React.FC<AuthPageProps> = ({ onAuthenticated }) => {
  const [inviteToken] = useState(readInviteToken);
  const [inviteState, setInviteState] = useState<'none' | 'checking' | 'valid' | 'invalid'>(
    inviteToken ? 'checking' : 'none'
  );
  const [inviteEmail, setInviteEmail] = useState<string | null>(null);
  const [mode, setMode] = useState<'login' | 'register'>(inviteToken ? 'register' : 'login');
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const detectedTz = detectBrowserTimezone();

  useEffect(() => {
    if (!inviteToken) return;
    (async () => {
      try {
        const res = await apiFetch<{ valid: boolean; email: string | null }>(
          `/api/auth/invites/${encodeURIComponent(inviteToken)}`
        );
        setInviteState('valid');
        if (res.email) {
          setInviteEmail(res.email);
          setEmail(res.email);
        }
      } catch {
        setInviteState('invalid');
        setMode('login');
      }
    })();
  }, [inviteToken]);

  const canRegister = inviteState === 'valid';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const endpoint = mode === 'login' ? '/api/auth/login' : '/api/auth/register';
      const payload =
        mode === 'login'
          ? { email, password }
          : { email, name, password, timezone: detectedTz, invite_token: inviteToken };

      const res = await apiFetch<{ access_token: string; user: UserProfile }>(endpoint, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      setStoredToken(res.access_token);
      if (inviteToken) clearInviteFromUrl();
      onAuthenticated(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Помилка авторизації');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-950 px-4 py-12">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900/90 p-8 shadow-2xl">
        <div className="mb-6 flex flex-col items-center text-center">
          <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-600/20 border border-indigo-500/40 text-indigo-400">
            <Video className="h-6 w-6" />
          </div>
          <h1 className="text-2xl font-bold text-white">VideoITK Web</h1>
          <p className="mt-1 text-sm text-slate-400">
            Особистий кабінет викладача: автоматизація записів Zoom → YouTube → SendPulse LMS
          </p>
        </div>

        <div className="mb-6 grid grid-cols-2 rounded-xl bg-slate-950 p-1 border border-slate-800">
          <button
            type="button"
            onClick={() => {
              setMode('login');
              setError('');
            }}
            className={`rounded-lg py-2 text-sm font-medium transition ${
              mode === 'login'
                ? 'bg-indigo-600 text-white shadow'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            Вхід
          </button>
          <button
            type="button"
            disabled={!canRegister}
            title={canRegister ? undefined : 'Реєстрація — лише за посиланням-запрошенням від адміністратора'}
            onClick={() => {
              setMode('register');
              setError('');
            }}
            className={`rounded-lg py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${
              mode === 'register'
                ? 'bg-indigo-600 text-white shadow'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            Реєстрація
          </button>
        </div>

        {inviteState === 'invalid' && (
          <div className="mb-4 rounded-xl border border-amber-500/40 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200">
            Це запрошення недійсне, вже використане або прострочене. Попросіть адміністратора надіслати нове.
          </div>
        )}
        {inviteState === 'none' && (
          <p className="mb-4 text-center text-[11px] text-slate-500">
            Немає акаунта? Реєстрація відбувається за посиланням-запрошенням від адміністратора школи.
          </p>
        )}
        {inviteState === 'valid' && mode === 'register' && (
          <div className="mb-4 rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-200">
            Вас запросили до VideoITK. Створіть акаунт викладача.
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === 'register' && (
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Ваше ім&apos;я та прізвище
              </label>
              <div className="relative">
                <UserIcon className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Наприклад: Іван Николенко"
                  className="w-full rounded-xl border border-slate-700 bg-slate-950 py-2.5 pl-10 pr-3.5 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">
              Робоча / особиста пошта (Email)
            </label>
            <div className="relative">
              <Mail className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input
                type="email"
                required
                value={email}
                readOnly={mode === 'register' && Boolean(inviteEmail)}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="teacher@gmail.com"
                className="w-full rounded-xl border border-slate-700 bg-slate-950 py-2.5 pl-10 pr-3.5 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Пароль</label>
            <div className="relative">
              <Lock className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input
                type="password"
                required
                minLength={mode === 'register' ? 8 : undefined}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === 'register' ? 'Мінімум 8 символів, літери та цифри' : 'Ваш пароль'}
                className="w-full rounded-xl border border-slate-700 bg-slate-950 py-2.5 pl-10 pr-3.5 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>

          {mode === 'register' && (
            <div className="rounded-xl border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs text-slate-400">
              Визначений часовий пояс:{' '}
              <span className="font-mono text-indigo-300">{detectedTz}</span> (зможете змінити у
              шапці сайту в будь-який момент)
            </div>
          )}

          {error && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading || (mode === 'register' && !canRegister)}
            className="w-full rounded-xl bg-indigo-600 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-500 disabled:opacity-50"
          >
            {loading
              ? 'Зачекайте...'
              : mode === 'login'
              ? 'Увійти в кабінет'
              : 'Створити акаунт викладача'}
          </button>
        </form>
      </div>
    </div>
  );
};
