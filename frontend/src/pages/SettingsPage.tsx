import React, { useEffect, useRef, useState, useId } from 'react';
import {
  CalendarClock,
  CheckCircle2,
  ExternalLink,
  Eye,
  EyeOff,
  KeyRound,
  RefreshCw,
  Settings,
  Upload,
  Youtube,
} from 'lucide-react';
import { apiFetch, getStoredToken } from '../lib/api';
import { isPreviewMode } from '../lib/preview/mode';
import { EditLockButton, LockedFieldset } from '../components/EditLock';
import { SAVED_SECRET_MASK, useEditLocks } from '../lib/editLocks';
import { ChangePasswordForm } from '../components/ChangePasswordForm';
import { GradebookSettingsCard } from '../components/GradebookSettingsCard';
import { LmsBookmarkletHelp } from '../components/LmsBookmarkletHelp';
import type {
  CalendarStatus,
  GoogleCalendarOption,
  GradebookStatus,
  LmsHealth,
  UserProfile,
  YoutubeStatus,
} from '../lib/types';

interface SettingsPageProps {
  user: UserProfile;
  onUserUpdated: (user: UserProfile) => void;
  onYoutubeUpdated: (yt: YoutubeStatus) => void;
  onCalendarUpdated: (cal: CalendarStatus) => void;
  onGradebookUpdated?: (st: GradebookStatus) => void;
  /** Course tabs were bound: the reminders have to be recounted */
  onGradebookChanged?: () => void;
  onLmsHealthUpdated: (health: LmsHealth, newSchoolId?: string) => void;
}

export const SettingsPage: React.FC<SettingsPageProps> = ({
  user,
  onUserUpdated,
  onYoutubeUpdated,
  onCalendarUpdated,
  onGradebookUpdated,
  onGradebookChanged,
  onLmsHealthUpdated,
}) => {
  const uid = useId();
  const [name, setName] = useState(user.name);
  const [lmsTokenInput, setLmsTokenInput] = useState('');
  const [showLmsToken, setShowLmsToken] = useState(false);

  const [calendars, setCalendars] = useState<GoogleCalendarOption[]>([]);
  const [loadingCalendars, setLoadingCalendars] = useState(false);
  // Opened per account by the superadmin
  const calendarEnabled = Boolean(user.calendar?.feature_enabled);
  const [savingProfile, setSavingProfile] = useState(false);
  const [savingLmsToken, setSavingLmsToken] = useState(false);
  const [checkingLms, setCheckingLms] = useState(false);
  const locks = useEditLocks();
  const lmsTokenEditing = locks.isOn('lmsToken') || !user.lms_health.has_token;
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
      locks.lock('profile');
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка збереження профілю');
    } finally {
      setSavingProfile(false);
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
      setShowLmsToken(false);
      locks.lock('lmsToken');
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
      if (isPreviewMode()) {
        // the demo "connects" without Google sign-in: just refresh the status
        onCalendarUpdated(await apiFetch<CalendarStatus>('/api/calendar/status'));
        return;
      }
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
      locks.lock('calendar');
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
      locks.lock('calendar');
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка оновлення налаштування календаря');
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

            <form onSubmit={handleSaveProfile} className="space-y-4">
              <div>
                <label htmlFor={`${uid}-name`} className="mb-1.5 block text-xs font-medium text-slate-300">Ім&apos;я</label>
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    id={`${uid}-name`}
                    type="text"
                    disabled={!locks.isOn('profile')}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    className="min-w-[180px] flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-sm text-white disabled:cursor-not-allowed disabled:opacity-60"
                  />
                  {locks.isOn('profile') && (
                    <button
                      type="submit"
                      disabled={savingProfile}
                      className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
                    >
                      {savingProfile ? 'Збереження...' : 'Зберегти'}
                    </button>
                  )}
                  <EditLockButton
                    editing={locks.isOn('profile')}
                    onEdit={() => locks.unlock('profile')}
                    onCancel={() => {
                      setName(user.name);
                      locks.lock('profile');
                    }}
                    label="Ім'я"
                  />
                </div>
              </div>

              <div>
                <label htmlFor={`${uid}-email`} className="mb-1.5 block text-xs font-medium text-slate-300">
                  Пошта акаунту
                </label>
                <input id={`${uid}-email`}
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

          <div className="mt-5">
            <ChangePasswordForm />
          </div>
        </div>

        {/* Card 2: SendPulse LMS Token */}
        <div className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
          <div>
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <KeyRound className="h-5 w-5 text-amber-400" />
                <h2 className="text-lg font-bold text-white">Токен SendPulse LMS</h2>
              </div>
              <span className={`rounded-full border px-3 py-1 text-xs font-semibold ${lmsBadgeClass}`}>
                {user.lms_health.label}
              </span>
            </div>

            <p className="mb-4 text-xs text-slate-400 leading-relaxed">
              {user.lms_health.message}
            </p>

            <form id="lms-token-form" onSubmit={handleSaveLmsToken} className="space-y-3">
              <LockedFieldset locked={!lmsTokenEditing}>
                <label htmlFor={`${uid}-lms-token`} className="mb-1.5 block text-xs font-medium text-slate-300">
                  {lmsTokenEditing ? 'Новий токен SendPulse' : 'Збережений токен'}
                </label>
                <div className="relative">
                  <input id={`${uid}-lms-token`}
                      type={lmsTokenEditing && !showLmsToken ? 'password' : 'text'}
                      autoComplete="off"
                      value={lmsTokenEditing ? lmsTokenInput : user.lms_health.has_token ? SAVED_SECRET_MASK : ''}
                      onChange={(e) => setLmsTokenInput(e.target.value)}
                      placeholder={lmsTokenEditing ? 'Вставте новий токен' : 'Не задано'}
                      className="w-full rounded-xl border border-slate-700 bg-slate-950 py-2 pl-3.5 pr-10 font-mono text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                  />
                    {lmsTokenEditing && (
                  <button
                    type="button"
                    onClick={() => setShowLmsToken(!showLmsToken)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white"
                  >
                    {showLmsToken ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                    )}
                </div>
              </LockedFieldset>
            </form>
            <div className="mt-3">
              <LmsBookmarkletHelp />
            </div>
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-2.5 pt-2">
            {lmsTokenEditing && (
              <button
                type="submit"
                form="lms-token-form"
                disabled={savingLmsToken}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
              >
                {savingLmsToken ? 'Перевірка...' : 'Перевірити та зберегти'}
              </button>
            )}
            {user.lms_health.has_token && (
              <EditLockButton
                editing={locks.isOn('lmsToken')}
                onEdit={() => locks.unlock('lmsToken')}
                onCancel={() => {
                  setLmsTokenInput('');
                  setShowLmsToken(false);
      locks.lock('lmsToken');
                }}
                label="токен SendPulse LMS"
                editText="Замінити токен"
              />
            )}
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
        </div>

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

                <div className="flex justify-end">
                  <EditLockButton
                    editing={locks.isOn('calendar')}
                    onEdit={() => locks.unlock('calendar')}
                    onCancel={() => locks.lock('calendar')}
                    label="календар і звірка"
                  />
                </div>
                <LockedFieldset locked={!locks.isOn('calendar')} className="space-y-3">
                <div>
                  <div className="mb-1 flex items-center justify-between">
                    <label htmlFor={`${uid}-calendar`} className="text-xs font-medium text-slate-300">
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
                  <select id={`${uid}-calendar`}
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
                </LockedFieldset>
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

        {/* Card 4b: Google Sheets gradebook (opened per account by the superadmin) */}
        {user.gradebook?.feature_enabled && onGradebookUpdated && (
          <GradebookSettingsCard
            status={user.gradebook}
            onStatusUpdated={onGradebookUpdated}
            onBindingsChanged={onGradebookChanged}
          />
        )}

      </div>
    </div>
  );
};
