import React, { useEffect, useRef, useState } from 'react';
import {
  CalendarClock,
  CheckCircle2,
  ExternalLink,
  Eye,
  EyeOff,
  KeyRound,
  RefreshCw,
  Settings,
  ShieldCheck,
  Sparkles,
  Upload,
  Youtube,
} from 'lucide-react';
import { apiFetch, getStoredToken } from '../lib/api';
import { ChangePasswordForm } from '../components/ChangePasswordForm';
import { InvitesCard } from '../components/InvitesCard';
import { LmsBookmarkletHelp } from '../components/LmsBookmarkletHelp';
import type {
  CalendarStatus,
  GoogleCalendarOption,
  LmsHealth,
  UserProfile,
  YoutubeStatus,
} from '../lib/types';

interface SettingsPageProps {
  user: UserProfile;
  onUserUpdated: (user: UserProfile) => void;
  onYoutubeUpdated: (yt: YoutubeStatus) => void;
  onCalendarUpdated: (cal: CalendarStatus) => void;
  onLmsHealthUpdated: (health: LmsHealth, newSchoolId?: string) => void;
}

export const SettingsPage: React.FC<SettingsPageProps> = ({
  user,
  onUserUpdated,
  onYoutubeUpdated,
  onCalendarUpdated,
  onLmsHealthUpdated,
}) => {
  const [name, setName] = useState(user.name);
  const [schoolId, setSchoolId] = useState(user.lms_school_id);
  const [tokenPageUrl, setTokenPageUrl] = useState(user.lms_token_page_url);
  const [savingTokenPage, setSavingTokenPage] = useState(false);
  const [tokenPageMsg, setTokenPageMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [lmsTokenInput, setLmsTokenInput] = useState('');
  const [showLmsToken, setShowLmsToken] = useState(false);

  const [calendars, setCalendars] = useState<GoogleCalendarOption[]>([]);
  const [loadingCalendars, setLoadingCalendars] = useState(false);
  // Feature flag from the server (superadmin-only while Google Calendar sync is being tested)
  const calendarEnabled = Boolean(user.calendar?.feature_enabled);
  const [calendarAdminEmail, setCalendarAdminEmail] = useState<string>(
    user.calendar?.school_admin_email || ''
  );
  const [savingAdminEmail, setSavingAdminEmail] = useState(false);
  const [geminiKeyInput, setGeminiKeyInput] = useState('');
  const [showGeminiKey, setShowGeminiKey] = useState(false);
  const [savingGeminiKey, setSavingGeminiKey] = useState(false);

  const [savingProfile, setSavingProfile] = useState(false);
  const [savingLmsToken, setSavingLmsToken] = useState(false);
  const [checkingLms, setCheckingLms] = useState(false);
  const [savingSchoolId, setSavingSchoolId] = useState(false);
  const [msg, setMsg] = useState('');
  const [errMsg, setErrMsg] = useState('');

  const tokenRef = useRef<HTMLInputElement | null>(null);

  const clearAlerts = () => {
    setMsg('');
    setErrMsg('');
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    clearAlerts();
    setSavingProfile(true);
    try {
      const res = await apiFetch<{ user: UserProfile }>('/api/auth/profile', {
        method: 'PATCH',
        body: JSON.stringify({ name: name.trim() }),
      });
      onUserUpdated(res.user);
      setMsg('Профіль збережено');
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка збереження профілю');
    } finally {
      setSavingProfile(false);
    }
  };

  const handleSaveTokenPage = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingTokenPage(true);
    setTokenPageMsg(null);
    try {
      const res = await apiFetch<{ lms_token_page_url: string; custom: boolean }>('/api/lms/token-page', {
        method: 'PUT',
        body: JSON.stringify({ url: tokenPageUrl.trim() }),
      });
      setTokenPageUrl(res.lms_token_page_url);
      onUserUpdated({ ...user, lms_token_page_url: res.lms_token_page_url });
      setTokenPageMsg({ ok: true, text: res.custom ? 'Збережено ✓' : 'Повернуто стандартну сторінку входу ✓' });
    } catch (err) {
      setTokenPageMsg({ ok: false, text: err instanceof Error ? err.message : 'Не вдалося зберегти' });
    } finally {
      setSavingTokenPage(false);
    }
  };

  const handleSaveSchoolId = async (e: React.FormEvent) => {
    e.preventDefault();
    clearAlerts();
    setSavingSchoolId(true);
    try {
      const res = await apiFetch<{ user: UserProfile }>('/api/auth/profile', {
        method: 'PATCH',
        body: JSON.stringify({ lms_school_id: schoolId.trim() }),
      });
      onUserUpdated(res.user);
      onLmsHealthUpdated(res.user.lms_health, res.user.lms_school_id);
      setMsg('LMS School ID школи оновлено для всіх викладачів');
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка збереження School ID');
    } finally {
      setSavingSchoolId(false);
    }
  };

  const handleSaveLmsToken = async (e: React.FormEvent) => {
    e.preventDefault();
    clearAlerts();
    if (!lmsTokenInput.trim()) {
      setErrMsg('Вставте Bearer токен із SendPulse');
      return;
    }
    setSavingLmsToken(true);
    try {
      const res = await apiFetch<LmsHealth>('/api/lms/token', {
        method: 'PUT',
        body: JSON.stringify({
          lms_token: lmsTokenInput.trim(),
          verify_online: true,
        }),
      });
      onLmsHealthUpdated(res);
      setLmsTokenInput('');
      setMsg('Токен SendPulse LMS перевірено та збережено');
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка збереження токена LMS');
    } finally {
      setSavingLmsToken(false);
    }
  };

  const handleVerifyLms = async () => {
    clearAlerts();
    setCheckingLms(true);
    try {
      const res = await apiFetch<LmsHealth>('/api/lms/status?verify=true');
      onLmsHealthUpdated(res);
      setMsg(`Статус токена LMS: ${res.label}`);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка перевірки токена');
    } finally {
      setCheckingLms(false);
    }
  };

  const uploadJsonToEndpoint = async (file: File, endpoint: string, label: string) => {
    clearAlerts();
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
      setErrMsg(data.detail || `Помилка завантаження ${label}`);
      return;
    }
    onYoutubeUpdated(data as YoutubeStatus);
    try {
      const calSt = await apiFetch<CalendarStatus>('/api/calendar/status');
      onCalendarUpdated(calSt);
    } catch {
      // ignore
    }
    setMsg(`${label} успішно оновлено!`);
  };

  const handleStartBrowserOauth = async () => {
    clearAlerts();
    try {
      const returnUrl = window.location.origin;
      const res = await apiFetch<{ auth_url: string; redirect_uri: string }>(
        `/api/youtube/oauth/start?frontend_return_url=${encodeURIComponent(returnUrl)}`
      );
      window.location.href = res.auth_url;
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка запуску Google OAuth');
    }
  };

  const handleDisconnectYoutube = async () => {
    clearAlerts();
    const res = await apiFetch<YoutubeStatus>('/api/youtube/disconnect', { method: 'DELETE' });
    onYoutubeUpdated(res);
    setMsg('Персональний токен YouTube відключено');
  };

  const handleShareYoutubeToSchool = async () => {
    clearAlerts();
    try {
      const res = await apiFetch<YoutubeStatus>('/api/youtube/share-current', { method: 'POST' });
      onYoutubeUpdated(res);
      setMsg(
        'Канал збережено як спільний для всієї школи! Іншим викладачам більше не потрібно входити в Google-акаунт школи.'
      );
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка збереження спільного каналу');
    }
  };

  const loadCalendarList = async () => {
    if (!user.calendar?.connected) return;
    setLoadingCalendars(true);
    try {
      const res = await apiFetch<{ calendars: GoogleCalendarOption[] }>('/api/calendar/calendars');
      setCalendars(res.calendars || []);
    } catch {
      // ignore initial calendar list load failure
    } finally {
      setLoadingCalendars(false);
    }
  };

  useEffect(() => {
    (async () => {
      try {
        const st = await apiFetch<CalendarStatus>('/api/calendar/status');
        onCalendarUpdated(st);
        setCalendarAdminEmail(st.school_admin_email || '');
      } catch {
        // ignore
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (user.calendar?.connected) {
      void loadCalendarList();
    } else {
      setCalendars([]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user.calendar?.connected]);

  const handleStartCalendarOauth = async () => {
    clearAlerts();
    try {
      const returnUrl = window.location.origin;
      const res = await apiFetch<{ auth_url: string; redirect_uri: string }>(
        `/api/calendar/oauth/start?frontend_return_url=${encodeURIComponent(returnUrl)}`
      );
      window.location.href = res.auth_url;
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка запуску авторизації Google Calendar');
    }
  };

  const handleDisconnectCalendar = async () => {
    clearAlerts();
    try {
      const res = await apiFetch<CalendarStatus>('/api/calendar/disconnect', { method: 'DELETE' });
      onCalendarUpdated(res);
      setMsg('Google Calendar відключено');
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка відключення календаря');
    }
  };

  const handleSelectCalendar = async (calendarId: string) => {
    clearAlerts();
    const chosen = calendars.find((c) => c.id === calendarId);
    try {
      const res = await apiFetch<CalendarStatus>('/api/calendar/settings', {
        method: 'PATCH',
        body: JSON.stringify({
          calendar_id: calendarId,
          calendar_name: chosen ? chosen.summary : calendarId,
        }),
      });
      onCalendarUpdated(res);
      setMsg(`Обрано календар «${chosen ? chosen.summary : calendarId}»`);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Не вдалося змінити календар');
    }
  };

  const handleToggleCalendarSync = async (enabled: boolean) => {
    clearAlerts();
    try {
      const res = await apiFetch<CalendarStatus>('/api/calendar/settings', {
        method: 'PATCH',
        body: JSON.stringify({ sync_enabled: enabled }),
      });
      onCalendarUpdated(res);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка оновлення налаштування календаря');
    }
  };

  const handleSaveCalendarAdminEmail = async (e: React.FormEvent) => {
    e.preventDefault();
    clearAlerts();
    setSavingAdminEmail(true);
    try {
      const res = await apiFetch<CalendarStatus>('/api/calendar/admin-email', {
        method: 'PUT',
        body: JSON.stringify({ calendar_admin_email: calendarAdminEmail.trim() }),
      });
      onCalendarUpdated(res);
      setCalendarAdminEmail(res.school_admin_email || '');
      setMsg('Головну адмін-пошту календарів школи збережено');
      if (user.calendar?.connected) {
        void loadCalendarList();
      }
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка збереження адмін-пошти календарів');
    } finally {
      setSavingAdminEmail(false);
    }
  };

  const handleSaveGeminiKey = async (e: React.FormEvent) => {
    e.preventDefault();
    clearAlerts();
    if (!geminiKeyInput.trim()) return;
    setSavingGeminiKey(true);
    try {
      const res = await apiFetch<CalendarStatus>('/api/calendar/gemini-key', {
        method: 'PUT',
        body: JSON.stringify({ api_key: geminiKeyInput.trim() }),
      });
      onCalendarUpdated(res);
      setGeminiKeyInput('');
      setMsg('Спільний ключ Gemini AI збережено');
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка збереження ключа Gemini AI');
    } finally {
      setSavingGeminiKey(false);
    }
  };

  const handleDeleteGeminiKey = async () => {
    clearAlerts();
    try {
      const res = await apiFetch<CalendarStatus>('/api/calendar/gemini-key', { method: 'DELETE' });
      onCalendarUpdated(res);
      setMsg('Ключ Gemini AI видалено');
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка видалення ключа Gemini AI');
    }
  };

  const lmsBadgeClass = {
    green: 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300',
    yellow: 'bg-amber-500/15 border-amber-500/40 text-amber-200',
    red: 'bg-rose-500/15 border-rose-500/40 text-rose-300',
  }[user.lms_health.color];

  return (
    <div className="space-y-6">
      {(msg || errMsg) && (
        <div
          className={`rounded-xl border px-4 py-2.5 text-xs ${
            errMsg
              ? 'border-rose-500/40 bg-rose-500/10 text-rose-200'
              : 'border-indigo-500/40 bg-indigo-500/10 text-indigo-200'
          }`}
        >
          {errMsg || msg}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Card 1: Teacher Profile */}
        <div className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
          <div>
            <div className="mb-4 flex items-center gap-2.5">
              <Settings className="h-5 w-5 text-indigo-400" />
              <h2 className="text-lg font-bold text-white">Профіль викладача</h2>
            </div>

            <form id="profile-form" onSubmit={handleSaveProfile} className="space-y-4">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">Ім&apos;я</label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-sm text-white"
                />
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">
                  Пошта акаунту
                </label>
                <input
                  type="email"
                  disabled
                  value={user.email}
                  className="w-full rounded-xl border border-slate-800 bg-slate-950/60 px-3.5 py-2 text-sm text-slate-400"
                />
                <p className="mt-1 text-[11px] text-slate-500">
                  Використовується для входу та майбутньої синхронізації з Google Calendar
                </p>
              </div>
            </form>
          </div>

          <div className="mt-5 pt-2 pb-4">
            <button
              type="submit"
              form="profile-form"
              disabled={savingProfile}
              className="rounded-xl bg-indigo-600 px-5 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {savingProfile ? 'Збереження...' : 'Зберегти профіль'}
            </button>
          </div>
          <ChangePasswordForm />
        </div>

        {/* Card 2: SendPulse LMS Token */}
        <section
          aria-labelledby="settings-lms-title"
          className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/70 p-6"
        >
          <div>
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <KeyRound className="h-5 w-5 text-amber-400" />
                <h2 id="settings-lms-title" className="text-lg font-bold text-white">Токен SendPulse LMS</h2>
              </div>
              <span className={`rounded-full border px-3 py-1 text-xs font-semibold ${lmsBadgeClass}`}>
                {user.lms_health.label}
              </span>
            </div>

            <p className="mb-4 text-xs text-slate-400 leading-relaxed">
              {user.lms_health.message}
            </p>

            <form id="lms-token-form" onSubmit={handleSaveLmsToken} className="space-y-3">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">
                  Новий Bearer Token із SendPulse
                </label>
                <div className="relative">
                  <input
                    type={showLmsToken ? 'text' : 'password'}
                    value={lmsTokenInput}
                    onChange={(e) => setLmsTokenInput(e.target.value)}
                    placeholder={
                      user.lms_health.has_token
                        ? 'Вставте свіжий токен для заміни поточного...'
                        : 'eyJhbGciOiJSUzI1NiIsInR5cCI...'
                    }
                    className="w-full rounded-xl border border-slate-700 bg-slate-950 py-2 pl-3.5 pr-10 font-mono text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => setShowLmsToken(!showLmsToken)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white"
                  >
                    {showLmsToken ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>
            </form>
            <div className="mt-3">
              <LmsBookmarkletHelp tokenPageUrl={user.lms_token_page_url} />
            </div>
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-2.5 pt-2">
            <button
              type="submit"
              form="lms-token-form"
              disabled={savingLmsToken}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {savingLmsToken ? 'Перевірка...' : 'Перевірити та зберегти'}
            </button>
            {user.lms_health.has_token && (
              <button
                type="button"
                disabled={checkingLms}
                onClick={handleVerifyLms}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${checkingLms ? 'animate-spin' : ''}`} />
                Перевірити зв&apos;язок
              </button>
            )}
          </div>
        </section>

        {/* Card 3: YouTube Channel Connection */}
        <div className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
          <div>
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <Youtube className="h-5 w-5 text-red-500" />
                <h2 className="text-lg font-bold text-white">Підключення YouTube-каналу</h2>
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
              За замовчуванням використовується спільний YouTube-канал школи. За потреби ви можете підключити
              власний канал через авторизацію в браузері або імпортувати власний <code>token.json</code>.
            </p>
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-2.5 pt-2">
            <button
              type="button"
              disabled={!user.youtube.has_client_secret}
              onClick={handleStartBrowserOauth}
              className="inline-flex items-center gap-2 rounded-xl bg-red-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-red-500 disabled:opacity-40"
            >
              <ExternalLink className="h-4 w-4" />
              Авторизувати YouTube у браузері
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
              className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
            >
              <Upload className="h-4 w-4 text-emerald-400" />
              Імпортувати token.json
            </button>

            {user.youtube.connected && user.youtube.source === 'personal' && (
              <>
                {user.is_admin && (
                  <button
                    type="button"
                    onClick={handleShareYoutubeToSchool}
                    className="rounded-xl border border-indigo-500/40 bg-indigo-500/10 px-3.5 py-2 text-xs font-semibold text-indigo-300 hover:bg-indigo-500/20"
                  >
                    Зробити спільним для школи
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

        {/* Card 4: Google Calendar Connection (Per-teacher schedule & reschedules) */}
        {calendarEnabled && (
        <div className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <CalendarClock className="h-5 w-5 text-indigo-400" />
                <h2 className="text-lg font-bold text-white">Google Calendar (розклад і переноси)</h2>
              </div>

              {user.calendar?.connected ? (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-300">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {user.calendar.calendar_name || 'Підключено'}
                </span>
              ) : (
                <span className="rounded-full border border-slate-700 bg-slate-800/80 px-3 py-1 text-xs font-medium text-slate-300">
                  Не підключено
                </span>
              )}
            </div>

            <p className="text-xs text-slate-400 leading-relaxed">
              Підключіть свій Google-акаунт та оберіть календар з уроками
              {user.calendar?.school_admin_email ? (
                <>
                  {' '}
                  (система автоматично шукає календар і події від пошти школи{' '}
                  <code>{user.calendar.school_admin_email}</code>)
                </>
              ) : null}
              . Розпізнає назви курсів, підбирає ID із LMS та ловить разові переноси під час сканування
              папок Zoom.
            </p>

            {user.calendar?.connected && (
              <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
                {user.calendar.account_email && (
                  <div className="text-[11px] text-slate-400">
                    Google-акаунт: <span className="font-mono text-slate-200">{user.calendar.account_email}</span>
                  </div>
                )}

                <div>
                  <div className="mb-1 flex items-center justify-between">
                    <label className="text-xs font-medium text-slate-300">
                      Календар із вашими уроками
                    </label>
                    <button
                      type="button"
                      disabled={loadingCalendars}
                      onClick={() => void loadCalendarList()}
                      className="inline-flex items-center gap-1 text-[11px] text-indigo-300 hover:text-indigo-200"
                    >
                      <RefreshCw className={`h-3 w-3 ${loadingCalendars ? 'animate-spin' : ''}`} />
                      Оновити список
                    </button>
                  </div>
                  <select
                    value={user.calendar.calendar_id || 'primary'}
                    onChange={(e) => void handleSelectCalendar(e.target.value)}
                    className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
                  >
                    {calendars.length === 0 ? (
                      <option value={user.calendar.calendar_id || 'primary'}>
                        {user.calendar.calendar_name || 'Основний календар'}
                      </option>
                    ) : (
                      calendars.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.recommended ? '⭐ ' : ''}
                          {c.summary}
                          {c.recommended ? ' (Календар школи)' : c.primary ? ' (Основний)' : ''}
                        </option>
                      ))
                    )}
                  </select>
                </div>

                <label className="flex items-start gap-2 pt-1 text-xs text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={Boolean(user.calendar.sync_enabled)}
                    onChange={(e) => void handleToggleCalendarSync(e.target.checked)}
                    className="mt-0.5 rounded border-slate-700 bg-slate-900 text-indigo-500"
                  />
                  <span>
                    Звірятися з реальним календарем під час сканування папок Zoom (автоматично ловить
                    разові переноси та відпрацювання)
                  </span>
                </label>
              </div>
            )}
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-2.5 pt-2">
            <button
              type="button"
              disabled={!user.calendar?.has_client_secret}
              onClick={handleStartCalendarOauth}
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-40"
            >
              <ExternalLink className="h-4 w-4" />
              {user.calendar?.connected
                ? 'Перепідключити Google Calendar'
                : 'Підключити Google Calendar'}
            </button>

            {user.calendar?.connected && (
              <button
                type="button"
                onClick={handleDisconnectCalendar}
                className="rounded-xl border border-rose-500/40 px-3 py-2 text-xs text-rose-300 hover:bg-rose-500/15"
              >
                Відключити
              </button>
            )}
          </div>
        </div>
        )}

        {/* Card 5: School System Settings (Admin / Superadmin) */}
        {(user.is_admin || user.is_superadmin) && (
          <div className="flex flex-col justify-between rounded-2xl border border-indigo-500/30 bg-slate-900/80 p-6">
            <div className="space-y-5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <ShieldCheck className="h-5 w-5 text-indigo-400" />
                  <h2 className="text-lg font-bold text-white">Системні налаштування школи</h2>
                </div>
                <span className="rounded-full border border-indigo-500/40 bg-indigo-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-indigo-300">
                  {user.is_superadmin ? 'Суперадмін' : 'Адміністратор'}
                </span>
              </div>

              {/* Global LMS School ID */}
              <form onSubmit={handleSaveSchoolId} className="space-y-2">
                <label className="block text-xs font-medium text-slate-300">
                  SendPulse LMS School ID (спільний для всіх викладачів)
                </label>
                <div className="flex flex-wrap items-center gap-2.5">
                  <input
                    type="text"
                    value={schoolId}
                    onChange={(e) => setSchoolId(e.target.value)}
                    placeholder="Наприклад: 10001"
                    className="w-44 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 font-mono text-sm text-white"
                  />
                  <button
                    type="submit"
                    disabled={savingSchoolId}
                    className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
                  >
                    {savingSchoolId ? 'Збереження...' : 'Оновити School ID'}
                  </button>
                </div>
              </form>

              {/* SendPulse page for the token round trip */}
              <form onSubmit={handleSaveTokenPage} className="space-y-2 border-t border-slate-800 pt-4">
                <label htmlFor="lms-token-page-url" className="block text-xs font-semibold text-slate-200">
                  Сторінка SendPulse для оновлення токена
                </label>
                <p className="text-[11px] text-slate-400">
                  Її відкриває кнопка «Отримати токен із SendPulse». Найзручніше вказати сторінку курсів школи: вона
                  одразу робить запити, і токен знаходиться без додаткових кліків. Порожньо — стандартна сторінка входу.
                </p>
                <div className="flex flex-wrap items-center gap-2.5">
                  <input
                    id="lms-token-page-url"
                    type="url"
                    value={tokenPageUrl}
                    onChange={(e) => setTokenPageUrl(e.target.value)}
                    placeholder="https://login.sendpulse.com/"
                    className="min-w-[16rem] flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 font-mono text-xs text-white"
                  />
                  <button
                    type="submit"
                    disabled={savingTokenPage}
                    className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
                  >
                    {savingTokenPage ? 'Збереження...' : 'Зберегти сторінку'}
                  </button>
                </div>
                {tokenPageMsg && (
                  <div className={`text-[11px] ${tokenPageMsg.ok ? 'text-emerald-300' : 'text-rose-300'}`}>
                    {tokenPageMsg.text}
                  </div>
                )}
              </form>

              {/* Google OAuth client status (read-only: configured ONLY via .env on the server) */}
              {user.is_superadmin && (
                <div className="border-t border-slate-800 pt-4">
                  <div className="text-xs font-semibold text-slate-200">Google Cloud OAuth client</div>
                  <div className="mt-0.5 text-[11px] text-slate-400">
                    {user.youtube.has_client_secret ? 'Задано на сервері ✓' : 'Не задано на сервері'}
                  </div>
                </div>
              )}

              {calendarEnabled && (<>
              {/* School Calendar Admin Email */}
              <form
                onSubmit={handleSaveCalendarAdminEmail}
                className="border-t border-slate-800 pt-4 space-y-2"
              >
                <label className="block text-xs font-semibold text-slate-200">
                  Головна адмін-пошта календарів школи
                </label>
                <p className="text-[11px] text-slate-400">
                  Пошта акаунта школи, який створює та розшарює календарі/події викладачам (напр.{' '}
                  <code>school-admin@example.com</code>). За нею автоматично визначається шкільний календар у
                  кожного викладача та відсіюються особисті події.
                </p>
                <div className="flex flex-wrap items-center gap-2.5">
                  <input
                    type="email"
                    value={calendarAdminEmail}
                    onChange={(e) => setCalendarAdminEmail(e.target.value)}
                    placeholder="school-admin@example.com"
                    className="flex-1 min-w-[220px] rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 font-mono text-xs text-white placeholder-slate-500"
                  />
                  <button
                    type="submit"
                    disabled={savingAdminEmail}
                    className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
                  >
                    {savingAdminEmail ? 'Збереження...' : 'Зберегти пошту'}
                  </button>
                </div>
              </form>

              {/* Shared Gemini AI API Key */}
              <form onSubmit={handleSaveGeminiKey} className="border-t border-slate-800 pt-4 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                    <Sparkles className="h-3.5 w-3.5 text-violet-400" />
                    Спільний ключ Gemini AI
                  </label>
                  {user.calendar?.has_gemini_key ? (
                    <span className="rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                      Активний ✓
                    </span>
                  ) : (
                    <span className="rounded-full border border-slate-700 bg-slate-800 px-2 py-0.5 text-[10px] text-slate-400">
                      Опційно
                    </span>
                  )}
                </div>
                <p className="text-[11px] text-slate-400">
                  Використовується для розпізнавання нових назв подій календаря та підбору курсів із LMS
                  (ключ можна взяти в <code>aistudio.google.com/apikey</code>).
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <div className="relative flex-1 min-w-[200px]">
                    <input
                      type={showGeminiKey ? 'text' : 'password'}
                      value={geminiKeyInput}
                      onChange={(e) => setGeminiKeyInput(e.target.value)}
                      placeholder={
                        user.calendar?.has_gemini_key
                          ? 'Вставте новий ключ для заміни поточного...'
                          : 'AIzaSy...'
                      }
                      className="w-full rounded-xl border border-slate-700 bg-slate-950 py-2 pl-3 pr-9 font-mono text-xs text-white placeholder-slate-500"
                    />
                    <button
                      type="button"
                      onClick={() => setShowGeminiKey(!showGeminiKey)}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white"
                    >
                      {showGeminiKey ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                    </button>
                  </div>
                  <button
                    type="submit"
                    disabled={savingGeminiKey || !geminiKeyInput.trim()}
                    className="rounded-xl bg-violet-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-violet-500 disabled:opacity-40"
                  >
                    {savingGeminiKey ? 'Збереження...' : 'Зберегти ключ'}
                  </button>
                  {user.calendar?.has_gemini_key && (
                    <button
                      type="button"
                      onClick={handleDeleteGeminiKey}
                      className="rounded-xl border border-rose-500/40 px-3 py-2 text-xs text-rose-300 hover:bg-rose-500/15"
                    >
                      Видалити
                    </button>
                  )}
                </div>
              </form>
              </>)}
            </div>
          </div>
        )}
        {user.is_admin && <InvitesCard />}
      </div>
    </div>
  );
};
