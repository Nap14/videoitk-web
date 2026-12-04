import React, { useRef, useState } from 'react';
import {
  CalendarClock,
  CheckCircle2,
  ExternalLink,
  Settings,
  Upload,
  Youtube,
} from 'lucide-react';
import { apiFetch, getStoredToken } from '../lib/api';
import type { UserProfile, YoutubeStatus } from '../lib/types';

interface SettingsPageProps {
  user: UserProfile;
  onUserUpdated: (user: UserProfile) => void;
  onYoutubeUpdated: (yt: YoutubeStatus) => void;
}

export const SettingsPage: React.FC<SettingsPageProps> = ({
  user,
  onUserUpdated,
  onYoutubeUpdated,
}) => {
  const [name, setName] = useState(user.name);
  const [schoolId, setSchoolId] = useState(user.lms_school_id);
  const [savingProfile, setSavingProfile] = useState(false);
  const [msg, setMsg] = useState('');

  const secretRef = useRef<HTMLInputElement | null>(null);
  const tokenRef = useRef<HTMLInputElement | null>(null);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    setMsg('');
    try {
      const payload: Record<string, string> = { name: name.trim() };
      if (user.is_admin) {
        payload.lms_school_id = schoolId.trim();
      }
      const res = await apiFetch<{ user: UserProfile }>('/api/auth/profile', {
        method: 'PATCH',
        body: JSON.stringify(payload),
      });
      onUserUpdated(res.user);
      setMsg('Налаштування профілю збережено');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Помилка збереження');
    } finally {
      setSavingProfile(false);
    }
  };

  const uploadJsonToEndpoint = async (file: File, endpoint: string, label: string) => {
    setMsg('');
    const fd = new FormData();
    fd.append('file', file);
    const tok = getStoredToken();
    const res = await fetch(endpoint, {
      method: 'POST',
      headers: tok ? { Authorization: `Bearer ${tok}` } : {},
      body: fd,
    });
    const data = await res.json();
    if (!res.ok) {
      setMsg(data.detail || `Помилка завантаження ${label}`);
      return;
    }
    onYoutubeUpdated(data as YoutubeStatus);
    setMsg(`${label} успішно оновлено!`);
  };

  const handleStartBrowserOauth = async () => {
    try {
      const returnUrl = window.location.origin;
      const res = await apiFetch<{ auth_url: string; redirect_uri: string }>(
        `/api/youtube/oauth/start?frontend_return_url=${encodeURIComponent(returnUrl)}`
      );
      window.location.href = res.auth_url;
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Помилка запуску Google OAuth');
    }
  };

  const handleDisconnectYoutube = async () => {
    const res = await apiFetch<YoutubeStatus>('/api/youtube/disconnect', { method: 'DELETE' });
    onYoutubeUpdated(res);
    setMsg('Персональний токен YouTube відключено');
  };

  const handleShareYoutubeToSchool = async () => {
    try {
      const res = await apiFetch<YoutubeStatus>('/api/youtube/share-current', { method: 'POST' });
      onYoutubeUpdated(res);
      setMsg('Канал збережено як спільний для всіх викладачів! Іншим викладачам більше не потрібно входити в Google-акаунт школи.');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Помилка збереження спільного каналу');
    }
  };

  return (
    <div className="space-y-6 max-w-3xl">
      {/* Teacher Profile */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
        <div className="mb-4 flex items-center gap-2.5">
          <Settings className="h-5 w-5 text-indigo-400" />
          <h2 className="text-lg font-bold text-white">Профіль викладача</h2>
        </div>

        <form onSubmit={handleSaveProfile} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Ім&apos;я</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-sm text-white"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Пошта акаунту (для входу та майбутньої синхронізації подій)
              </label>
              <input
                type="email"
                disabled
                value={user.email}
                className="w-full rounded-xl border border-slate-800 bg-slate-950/60 px-3.5 py-2 text-sm text-slate-400"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">
              SendPulse LMS School ID (спільний для школи)
            </label>
            <input
              type="text"
              disabled={!user.is_admin}
              value={schoolId}
              onChange={(e) => setSchoolId(e.target.value)}
              placeholder={user.is_admin ? 'Наприклад: 12345' : 'Встановлюється адміністратором'}
              className={`w-full max-w-xs rounded-xl border px-3.5 py-2 font-mono text-sm ${
                user.is_admin
                  ? 'border-slate-700 bg-slate-950 text-white'
                  : 'border-slate-800 bg-slate-950/60 text-slate-400 cursor-not-allowed'
              }`}
            />
            <p className="mt-1 text-[11px] text-slate-500">
              {user.is_admin
                ? 'Ви адміністратор: це значення автоматично застосовується для всіх викладачів школи.'
                : 'Змінювати School ID школи може лише адміністратор. Особистий Bearer-токен оновлюйте через індикатор у шапці сайту.'}
            </p>
          </div>

          <button
            type="submit"
            disabled={savingProfile}
            className="rounded-xl bg-indigo-600 px-5 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
          >
            {savingProfile ? 'Збереження...' : 'Зберегти профіль'}
          </button>
        </form>
      </div>

      {/* YouTube Connection */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <Youtube className="h-5 w-5 text-red-500" />
            <h2 className="text-lg font-bold text-white">Підключення YouTube API</h2>
          </div>

          {user.youtube.connected ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/15 border border-emerald-500/40 px-3 py-1 text-xs font-semibold text-emerald-300">
              <CheckCircle2 className="h-3.5 w-3.5" />
              {user.youtube.channel_title || 'Підключено'}
            </span>
          ) : (
            <span className="rounded-full bg-rose-500/15 border border-rose-500/40 px-3 py-1 text-xs font-semibold text-rose-300">
              Не підключено
            </span>
          )}
        </div>

        <p className="text-xs text-slate-400 leading-relaxed">
          Ви можете завантажити <code>client_secret.json</code> з Google Cloud Console і увійти через браузер,{' '}
          <b>або</b> одразу імпортувати вже готовий <code>token.json</code> із папки <code>configs/</code> вашої
          десктопної програми.
        </p>

        <div className="flex flex-wrap gap-3">
          {user.is_admin && (
            <>
              <input
                ref={secretRef}
                type="file"
                accept=".json"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void uploadJsonToEndpoint(f, '/api/youtube/client-secret?shared=true', 'client_secret.json');
                  e.target.value = '';
                }}
                className="hidden"
              />
              <button
                type="button"
                onClick={() => secretRef.current?.click()}
                className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-950 px-4 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-800"
              >
                <Upload className="h-4 w-4 text-indigo-400" />
                1. Завантажити client_secret.json (для школи) {user.youtube.has_client_secret ? '✓' : ''}
              </button>
            </>
          )}

          <button
            type="button"
            disabled={!user.youtube.has_client_secret}
            onClick={handleStartBrowserOauth}
            className="inline-flex items-center gap-2 rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-500 disabled:opacity-40"
          >
            <ExternalLink className="h-4 w-4" />
            Авторизувати власний YouTube у браузері
          </button>

          <input
            ref={tokenRef}
            type="file"
            accept=".json"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void uploadJsonToEndpoint(f, '/api/youtube/token-file', 'token.json');
              e.target.value = '';
            }}
            className="hidden"
          />
          <button
            type="button"
            onClick={() => tokenRef.current?.click()}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-950 px-4 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
          >
            <Upload className="h-4 w-4 text-emerald-400" />
            Імпортувати готовий token.json
          </button>

          {user.youtube.connected && user.youtube.source === 'personal' && (
            <>
              {user.is_admin && (
                <button
                  type="button"
                  onClick={handleShareYoutubeToSchool}
                  className="rounded-xl border border-indigo-500/40 bg-indigo-500/10 px-3.5 py-2 text-xs font-semibold text-indigo-300 hover:bg-indigo-500/20"
                >
                  Зробити спільним для всієї школи
                </button>
              )}
              <button
                type="button"
                onClick={handleDisconnectYoutube}
                className="rounded-xl border border-rose-500/40 px-3 py-2 text-xs text-rose-300 hover:bg-rose-500/15"
              >
                Відключити
              </button>
            </>
          )}
        </div>
      </div>

      {/* Roadmap v2 Note */}
      <div className="rounded-2xl border border-slate-800/80 bg-slate-900/40 p-5">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-300">
          <CalendarClock className="h-4 w-4 text-indigo-400" />
          Підготовлено до v2: Google Calendar & Адмін-панель
        </div>
        <p className="mt-1 text-xs text-slate-400">
          Ваш профіль вже прив&apos;язаний до пошти <span className="text-slate-200">{user.email}</span> — у наступній
          версії сюди можна буде в один клік підключити автоматичне підтягування занять із Google Calendar за подіями
          від адмінів.
        </p>
      </div>

      {msg && (
        <div className="rounded-xl border border-indigo-500/40 bg-indigo-500/10 px-4 py-2.5 text-xs text-indigo-200">
          {msg}
        </div>
      )}
    </div>
  );
};
