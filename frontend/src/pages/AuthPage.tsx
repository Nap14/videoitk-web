import React, { useEffect, useState } from 'react';
import { Video, Mail, Lock, User as UserIcon } from 'lucide-react';
import { apiFetch, setStoredToken } from '../lib/api';
import { detectBrowserTimezone } from '../lib/timezones';
import type { UserProfile } from '../lib/types';

interface AuthPageProps {
  onAuthenticated: (user: UserProfile) => void;
  /** Shown above the form, e.g. "the preview link is no longer valid" */
  notice?: string;
}

function readInviteToken(): string {
  return new URLSearchParams(window.location.search).get('invite')?.trim() || '';
}

function clearInviteFromUrl(): void {
  const url = new URL(window.location.href);
  url.searchParams.delete('invite');
  window.history.replaceState(null, '', url.pathname + url.search + url.hash);
}

export const AuthPage: React.FC<AuthPageProps> = ({ onAuthenticated, notice }) => {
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
        const res = await apiFetch<{ valid: boolean; email: string | null; role?: string }>(
          `/api/auth/invites/${encodeURIComponent(inviteToken)}`
        );
        if (res.role === 'preview') {
          // a preview link sent as ?invite=...: open the demo instead of registration
          window.location.replace(`${window.location.pathname}?preview=${encodeURIComponent(inviteToken)}`);
          return;
        }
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

        <h2 className="mb-4 text-center text-lg font-semibold text-white">
          {mode === 'login' ? 'Вхід у кабінет' : 'Реєстрація за запрошенням'}
        </h2>

        {notice && (
          <div role="alert" className="mb-4 rounded-xl border border-amber-500/40 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200">
            {notice}
          </div>
        )}
        {inviteState === 'invalid' && (
          <div className="mb-4 rounded-xl border border-amber-500/40 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200">
            Це запрошення недійсне, вже використане або прострочене. Попросіть адміністратора надіслати нове.
          </div>
        )}
        {inviteState === 'valid' && mode === 'register' && (
          <div className="mb-4 rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-200">
            Вас запросили до VideoITK. Створіть акаунт викладача.
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === 'register' && (
            <div>
              <label htmlFor="auth-name" className="mb-1 block text-xs font-medium text-slate-300">
                Ваше ім&apos;я та прізвище
              </label>
              <div className="relative">
                <UserIcon className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
                <input
                  id="auth-name"
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Наприклад: Іван Шевченко"
                  className="w-full rounded-xl border border-slate-700 bg-slate-950 py-2.5 pl-10 pr-3.5 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </div>
          )}

          <div>
            <label htmlFor="auth-email" className="mb-1 block text-xs font-medium text-slate-300">
              Робоча / особиста пошта (Email)
            </label>
            <div className="relative">
              <Mail className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input
                id="auth-email"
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
            <label htmlFor="auth-password" className="mb-1 block text-xs font-medium text-slate-300">Пароль</label>
            <div className="relative">
              <Lock className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input
                id="auth-password"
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

        <div className="mt-5 text-center text-[11px] text-slate-500">
          {mode === 'register' ? (
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setError('');
              }}
              className="hover:text-slate-300"
            >
              Вже маєте акаунт? <span className="text-indigo-400">Увійти</span>
            </button>
          ) : canRegister ? (
            <button
              type="button"
              onClick={() => {
                setMode('register');
                setError('');
              }}
              className="hover:text-slate-300"
            >
              У вас є запрошення — <span className="text-indigo-400">створити акаунт</span>
            </button>
          ) : (
            <>Немає акаунта? Попросіть в адміністратора школи посилання-запрошення.</>
          )}
        </div>
      </div>
    </div>
  );
};
