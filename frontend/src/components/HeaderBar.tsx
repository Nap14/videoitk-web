import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Eye,
  EyeOff,
  Globe,
  HelpCircle,
  KeyRound,
  LogOut,
  RefreshCw,
  Video,
  Youtube,
  X,
} from 'lucide-react';
import { apiFetch } from '../lib/api';
import {
  detectBrowserTimezone,
  formatLiveClock,
  getAllSupportedTimezones,
  POPULAR_TIMEZONES,
} from '../lib/timezones';
import type { LmsHealth, UserProfile } from '../lib/types';

interface HeaderBarProps {
  user: UserProfile;
  activeTimezone: string;
  onChangeActiveTimezone: (tz: string, saveToProfile: boolean) => Promise<void>;
  onUpdateLmsHealth: (health: LmsHealth, newSchoolId?: string) => void;
  onNavigateTab: (tab: 'upload' | 'schedule' | 'thumbnails' | 'history' | 'settings') => void;
  onLogout: () => void;
}

export const HeaderBar: React.FC<HeaderBarProps> = ({
  user,
  activeTimezone,
  onChangeActiveTimezone,
  onUpdateLmsHealth,
  onNavigateTab,
  onLogout,
}) => {
  const [now, setNow] = useState<Date>(() => new Date());
  const [showTzModal, setShowTzModal] = useState(false);
  const [showLmsModal, setShowLmsModal] = useState(false);

  const browserTz = useMemo(() => detectBrowserTimezone(), []);
  const tzMismatch = browserTz && browserTz !== activeTimezone;

  // Live 1-second clock tick
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const clock = useMemo(() => formatLiveClock(now, activeTimezone), [now, activeTimezone]);

  // Live client-side countdown of LMS JWT token expiration!
  const computedLms = useMemo(() => {
    const base = user.lms_health;
    if (!base.expires_at) return base;
    const expMs = new Date(base.expires_at).getTime();
    const diffSec = Math.floor((expMs - now.getTime()) / 1000);
    if (diffSec <= 0) {
      return {
        ...base,
        color: 'red' as const,
        label: 'LMS: токен стух',
        message: 'Термін дії токена SendPulse щойно закінчився. Натисніть, щоб оновити.',
      };
    }
    const hrs = Math.floor(diffSec / 3600);
    const mins = Math.floor((diffSec % 3600) / 60);
    const dur = hrs > 0 ? `${hrs} год ${mins} хв` : `${mins} хв`;
    if (diffSec <= 7200 && base.color !== 'red') {
      return {
        ...base,
        color: 'yellow' as const,
        label: `LMS: ще ${dur}`,
        message: `Токен скоро закінчиться (залишилось ${dur}). Натисніть, щоб замінити.`,
      };
    }
    if (base.color === 'green') {
      return {
        ...base,
        label: `LMS: активний (${dur})`,
      };
    }
    return base;
  }, [user.lms_health, now]);

  const lmsBadgeStyles = {
    green:
      'bg-emerald-500/15 hover:bg-emerald-500/25 border-emerald-500/40 text-emerald-300',
    yellow:
      'bg-amber-500/15 hover:bg-amber-500/25 border-amber-500/40 text-amber-200',
    red: 'bg-rose-500/15 hover:bg-rose-500/25 border-rose-500/50 text-rose-200',
  }[computedLms.color];

  const lmsDotStyles = {
    green: 'bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.9)]',
    yellow: 'bg-amber-400 shadow-[0_0_8px_rgba(251,191,36,0.9)] animate-pulse',
    red: 'bg-rose-500 shadow-[0_0_10px_rgba(244,63,94,0.95)] animate-pulse',
  }[computedLms.color];

  return (
    <>
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-slate-950/95 backdrop-blur-md">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
          {/* Left: Brand + Live Date/Time/Timezone */}
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2 pr-1">
              <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-600/20 border border-indigo-500/30 text-indigo-400">
                <Video className="h-4 w-4" />
              </div>
              <span className="text-sm font-bold tracking-tight text-white">VideoITK</span>
            </div>

            <button
              type="button"
              onClick={() => setShowTzModal(true)}
              title="Натисніть, щоб змінити часовий пояс вручну"
              className="group flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/90 px-3 py-1.5 text-left text-xs transition hover:border-indigo-500/50 hover:bg-slate-900"
            >
              <Clock className="h-3.5 w-3.5 shrink-0 text-indigo-400" />
              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                <span className="font-mono font-semibold text-slate-100">
                  {clock.dateStr} • {clock.timeStr}
                </span>
                <span className="rounded-md bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-indigo-300 group-hover:bg-indigo-500/20">
                  {activeTimezone} ({clock.offsetStr})
                </span>
                {tzMismatch && (
                  <span
                    className="inline-flex items-center gap-1 rounded-md bg-amber-500/20 px-1.5 py-0.5 text-[11px] font-medium text-amber-300"
                    title={`Системний пояс браузера (${browserTz}) відрізняється від обраного (${activeTimezone})`}
                  >
                    <AlertTriangle className="h-3 w-3" />
                    Перевірте пояс
                  </span>
                )}
              </div>
            </button>
          </div>

          {/* Right side indicators & user */}
          <div className="flex flex-wrap items-center gap-2.5">
            {/* YouTube Status Pill */}
            <button
              type="button"
              onClick={() => onNavigateTab('settings')}
              title={
                user.youtube.connected
                  ? `YouTube підключено: ${user.youtube.channel_title || 'Активний'}`
                  : 'Натисніть, щоб підключити YouTube у Налаштуваннях'
              }
              className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-xs font-medium transition ${
                user.youtube.connected
                  ? 'border-slate-800 bg-slate-900/80 text-slate-200 hover:border-slate-700'
                  : 'border-rose-500/40 bg-rose-500/10 text-rose-200 hover:bg-rose-500/20'
              }`}
            >
              <Youtube
                className={`h-4 w-4 ${
                  user.youtube.connected ? 'text-red-500' : 'text-rose-400'
                }`}
              />
              <span className="hidden sm:inline">
                {user.youtube.connected
                  ? user.youtube.channel_title || 'YouTube підключено'
                  : 'Підключити YouTube'}
              </span>
            </button>

            {/* SendPulse LMS Green / Yellow / Red Indicator (Click -> Instant Replace Modal) */}
            <button
              type="button"
              onClick={() => setShowLmsModal(true)}
              title={`${computedLms.message} (Натисніть, щоб замінити токен)`}
              className={`flex items-center gap-2.5 rounded-xl border px-3.5 py-2 text-xs font-semibold transition cursor-pointer ${lmsBadgeStyles}`}
            >
              <span className={`h-2.5 w-2.5 rounded-full ${lmsDotStyles}`} />
              <span>{computedLms.label}</span>
            </button>

            {/* User & Logout */}
            <div className="flex items-center gap-2 border-l border-slate-800 pl-2.5">
              <div className="hidden text-right md:block">
                <div className="text-xs font-semibold text-slate-200">{user.name}</div>
                <div className="text-[11px] text-slate-400">{user.email}</div>
              </div>
              <button
                type="button"
                onClick={onLogout}
                title="Вийти з акаунту"
                className="rounded-lg border border-slate-800 bg-slate-900 p-2 text-slate-400 transition hover:border-slate-700 hover:text-slate-100"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          </div>
        </div>

        {/* Warning strip when LMS token is Red or Yellow */}
        {computedLms.color !== 'green' && (
          <div
            className={`border-t px-4 py-1.5 text-center text-xs ${
              computedLms.color === 'red'
                ? 'border-rose-500/30 bg-rose-950/50 text-rose-200'
                : 'border-amber-500/30 bg-amber-950/40 text-amber-200'
            }`}
          >
            <span>{computedLms.message} </span>
            <button
              type="button"
              onClick={() => setShowLmsModal(true)}
              className="ml-2 underline font-semibold hover:opacity-80"
            >
              Оновити токен зараз →
            </button>
          </div>
        )}
      </header>

      {showTzModal && (
        <TimezoneModal
          activeTimezone={activeTimezone}
          profileTimezone={user.timezone}
          browserTimezone={browserTz}
          onClose={() => setShowTzModal(false)}
          onSelect={async (tz, saveProfile) => {
            await onChangeActiveTimezone(tz, saveProfile);
            setShowTzModal(false);
          }}
        />
      )}

      {showLmsModal && (
        <LmsTokenModal
          lmsHealth={computedLms}
          initialSchoolId={user.lms_school_id}
          isAdmin={user.is_admin}
          onClose={() => setShowLmsModal(false)}
          onSaved={(newHealth, schoolId) => {
            onUpdateLmsHealth(newHealth, schoolId);
          }}
        />
      )}
    </>
  );
};

/* --- Timezone Manual Picker Modal --- */
const TimezoneModal: React.FC<{
  activeTimezone: string;
  profileTimezone: string;
  browserTimezone: string;
  onClose: () => void;
  onSelect: (tz: string, saveToProfile: boolean) => Promise<void>;
}> = ({ activeTimezone, profileTimezone, browserTimezone, onClose, onSelect }) => {
  const [selected, setSelected] = useState(activeTimezone);
  const [search, setSearch] = useState('');
  const [saveDefault, setSaveDefault] = useState(true);
  const [saving, setSaving] = useState(false);

  const allTimezones = useMemo(() => getAllSupportedTimezones(), []);
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return allTimezones.slice(0, 80);
    return allTimezones.filter((tz) => tz.toLowerCase().includes(q)).slice(0, 80);
  }, [allTimezones, search]);

  const handleSave = async () => {
    setSaving(true);
    try {
      await onSelect(selected, saveDefault);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <Globe className="h-5 w-5 text-indigo-400" />
            <h3 className="text-lg font-bold text-white">Налаштування часового поясу</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <p className="mb-4 text-xs leading-relaxed text-slate-400">
          Zoom зберігає назви папок із записами за локальним годинником комп&apos;ютера. Якщо у вас
          увімкнено VPN або ви подорожуєте, ви завжди можете перевірити чи змінити часовий пояс вручну.
        </p>

        <div className="mb-3 rounded-xl border border-slate-800 bg-slate-950/70 p-3 text-xs text-slate-300 space-y-1">
          <div>
            Системний пояс браузера:{' '}
            <button
              type="button"
              onClick={() => setSelected(browserTimezone)}
              className="font-mono font-semibold text-indigo-400 hover:underline"
            >
              {browserTimezone}
            </button>
          </div>
          <div>
            Збережений у вашому профілі:{' '}
            <span className="font-mono text-slate-200">{profileTimezone}</span>
          </div>
        </div>

        <div className="mb-3">
          <div className="mb-1.5 text-xs font-semibold text-slate-300">Швидкий вибір:</div>
          <div className="flex flex-wrap gap-1.5">
            {POPULAR_TIMEZONES.map((tz) => (
              <button
                key={tz.id}
                type="button"
                onClick={() => setSelected(tz.id)}
                className={`rounded-lg border px-2.5 py-1 text-xs transition ${
                  selected === tz.id
                    ? 'border-indigo-500 bg-indigo-500/20 text-indigo-200 font-semibold'
                    : 'border-slate-800 bg-slate-950 text-slate-300 hover:border-slate-700'
                }`}
              >
                {tz.label}
              </button>
            ))}
          </div>
        </div>

        <div className="mb-3">
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Пошук часового поясу (напр. Europe/Berlin, Warsaw, Kyiv)..."
            className="mb-2 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
          <select
            value={selected}
            onChange={(e) => setSelected(e.target.value)}
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
          >
            {!filtered.includes(selected) && <option value={selected}>{selected}</option>}
            {filtered.map((tz) => (
              <option key={tz} value={tz}>
                {tz}
              </option>
            ))}
          </select>
        </div>

        <label className="mb-5 flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
          <input
            type="checkbox"
            checked={saveDefault}
            onChange={(e) => setSaveDefault(e.target.checked)}
            className="rounded border-slate-700 bg-slate-950 text-indigo-500"
          />
          Зберегти як основний часовий пояс мого розкладу та профілю
        </label>

        <div className="flex justify-end gap-2.5">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
          >
            Скасувати
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={handleSave}
            className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            {saving ? 'Збереження...' : 'Застосувати'}
          </button>
        </div>
      </div>
    </div>
  );
};

/* --- Instant SendPulse LMS Token Replace & Health Modal --- */
const LmsTokenModal: React.FC<{
  lmsHealth: LmsHealth;
  initialSchoolId: string;
  isAdmin: boolean;
  onClose: () => void;
  onSaved: (health: LmsHealth, schoolId: string) => void;
}> = ({ lmsHealth, initialSchoolId, isAdmin, onClose, onSaved }) => {
  const [schoolId, setSchoolId] = useState(initialSchoolId || lmsHealth.school_id || '');
  const [tokenInput, setTokenInput] = useState('');
  const [showToken, setShowToken] = useState(false);
  const [showHelp, setShowHelp] = useState(false);
  const [loading, setLoading] = useState(false);
  const [checkingExisting, setCheckingExisting] = useState(false);
  const [error, setError] = useState('');
  const [localHealth, setLocalHealth] = useState<LmsHealth>(lmsHealth);

  const handleSaveNewToken = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    if (!tokenInput.trim() && !localHealth.has_token) {
      setError('Вставте скопійований токен із SendPulse');
      return;
    }
    setLoading(true);
    try {
      if (tokenInput.trim()) {
        const res = await apiFetch<LmsHealth>('/api/lms/token', {
          method: 'PUT',
          body: JSON.stringify({
            lms_token: tokenInput.trim(),
            lms_school_id: schoolId.trim(),
            verify_online: true,
          }),
        });
        setLocalHealth(res);
        onSaved(res, schoolId.trim());
        setTokenInput('');
        if (res.color === 'green') {
          onClose();
        }
      } else {
        // Only updated School ID
        const prof = await apiFetch<{ user: UserProfile }>('/api/auth/profile', {
          method: 'PATCH',
          body: JSON.stringify({ lms_school_id: schoolId.trim() }),
        });
        setLocalHealth(prof.user.lms_health);
        onSaved(prof.user.lms_health, schoolId.trim());
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Помилка збереження токена');
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyCurrent = async () => {
    setCheckingExisting(true);
    setError('');
    try {
      const res = await apiFetch<LmsHealth>('/api/lms/status?verify=true');
      setLocalHealth(res);
      onSaved(res, schoolId.trim());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Помилка перевірки');
    } finally {
      setCheckingExisting(false);
    }
  };

  const bannerColor = {
    green: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200',
    yellow: 'border-amber-500/40 bg-amber-500/10 text-amber-200',
    red: 'border-rose-500/40 bg-rose-500/10 text-rose-200',
  }[localHealth.color];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <KeyRound className="h-5 w-5 text-amber-400" />
            <h3 className="text-lg font-bold text-white">Токен SendPulse LMS</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Live Status Box */}
        <div className={`mb-4 rounded-xl border p-3.5 text-xs ${bannerColor}`}>
          <div className="flex items-center justify-between gap-2 font-semibold">
            <span className="flex items-center gap-2">
              {localHealth.color === 'green' ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-400" />
              ) : (
                <AlertTriangle className="h-4 w-4" />
              )}
              {localHealth.label}
            </span>
            {localHealth.has_token && (
              <button
                type="button"
                disabled={checkingExisting}
                onClick={handleVerifyCurrent}
                className="inline-flex items-center gap-1 rounded-lg bg-slate-950/60 px-2.5 py-1 text-[11px] text-slate-200 hover:bg-slate-950"
              >
                <RefreshCw className={`h-3 w-3 ${checkingExisting ? 'animate-spin' : ''}`} />
                Перевірити зв&apos;язок
              </button>
            )}
          </div>
          <p className="mt-1 opacity-90">{localHealth.message}</p>
        </div>

        <form onSubmit={handleSaveNewToken} className="space-y-4">
          {isAdmin && (
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                ID Школи в SendPulse (School ID)
              </label>
              <input
                type="text"
                value={schoolId}
                onChange={(e) => setSchoolId(e.target.value)}
                placeholder="Наприклад: 12345"
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
              />
            </div>
          )}

          <div>
            <div className="mb-1 flex items-center justify-between">
              <label className="text-xs font-medium text-slate-300">
                Новий токен доступу (Bearer Token)
              </label>
              <button
                type="button"
                onClick={() => setShowHelp(!showHelp)}
                className="inline-flex items-center gap-1 text-xs text-indigo-400 hover:underline"
              >
                <HelpCircle className="h-3.5 w-3.5" />
                Де взяти токен?
              </button>
            </div>

            {showHelp && (
              <div className="mb-2 rounded-xl border border-slate-800 bg-slate-950 p-3 text-xs text-slate-300 space-y-1">
                <p>1. Увійдіть у свій кабінет SendPulse (через Google-акаунт) у вкладці курсів.</p>
                <p>2. Натисніть <code>F12</code> (або Inspect → вкладка <b>Network / Мережа</b>).</p>
                <p>
                  3. Клікніть будь-який запит до <code>edu-service</code> і скопіюйте заголовок{' '}
                  <code>Authorization</code> (можна разом зі словом <code>Bearer</code> — ми очистимо його автоматично!).
                </p>
              </div>
            )}

            <div className="relative">
              <input
                type={showToken ? 'text' : 'password'}
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder={
                  localHealth.has_token
                    ? 'Вставте свіжий токен для заміни поточного...'
                    : 'eyJhbGciOiJSUzI1NiIsInR5cCI...'
                }
                className="w-full rounded-xl border border-slate-700 bg-slate-950 py-2.5 pl-3.5 pr-10 font-mono text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setShowToken(!showToken)}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white"
              >
                {showToken ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          {error && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
              {error}
            </div>
          )}

          <div className="flex justify-end gap-2.5 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
            >
              Закрити
            </button>
            <button
              type="submit"
              disabled={loading}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {loading ? 'Перевірка...' : 'Перевірити та зберегти'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
