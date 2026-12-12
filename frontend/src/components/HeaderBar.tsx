import React, { useEffect, useMemo, useState, useId } from 'react';
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Clock,
  Eye,
  EyeOff,
  FileSpreadsheet,
  Globe,
  HelpCircle,
  History,
  Image as ImageIcon,
  KeyRound,
  LogOut,
  RefreshCw,
  Rocket,
  Settings as SettingsIcon,
  ShieldCheck,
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
import { formatIsoDate } from '../lib/gradebook';
import type { GradebookReminderSummary, GradebookTarget, LmsHealth, UserProfile } from '../lib/types';
import { LmsBookmarkletHelp } from './LmsBookmarkletHelp';

export type NavTabKey = 'upload' | 'schedule' | 'thumbnails' | 'history' | 'settings' | 'admin';

interface HeaderBarProps {
  user: UserProfile;
  activeTab: NavTabKey;
  activeTimezone: string;
  onChangeActiveTimezone: (tz: string, saveToProfile: boolean) => Promise<void>;
  onUpdateLmsHealth: (health: LmsHealth, newSchoolId?: string) => void;
  onNavigateTab: (tab: NavTabKey) => void;
  onLogout: () => void;
  /** null when the gradebook is off or not connected: no icon at all */
  gradebookReminders?: GradebookReminderSummary | null;
  onRefreshGradebookReminders?: () => void;
  onOpenGradebook?: (target: GradebookTarget) => void;
}

export const HeaderBar: React.FC<HeaderBarProps> = ({
  user,
  activeTab,
  activeTimezone,
  onChangeActiveTimezone,
  onUpdateLmsHealth,
  onNavigateTab,
  onLogout,
  gradebookReminders,
  onRefreshGradebookReminders,
  onOpenGradebook,
}) => {
  const [now, setNow] = useState<Date>(() => new Date());
  const [showTzModal, setShowTzModal] = useState(false);
  const [showLmsModal, setShowLmsModal] = useState(false);
  const [showGradebookDebts, setShowGradebookDebts] = useState(false);

  const browserTz = useMemo(() => detectBrowserTimezone(), []);
  const tzMismatch = browserTz && browserTz !== activeTimezone;

  // Live 1-second clock tick
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const clock = useMemo(() => formatLiveClock(now, activeTimezone), [now, activeTimezone]);

  // Live client-side countdown + circular progress ratio of LMS JWT token expiration
  const computedLms = useMemo(() => {
    const base = user.lms_health;
    if (!base.expires_at) {
      const ratio = base.color === 'red' ? 0 : base.color === 'yellow' ? 0.25 : 1;
      return { ...base, ratio };
    }
    const expMs = new Date(base.expires_at).getTime();
    const diffSec = Math.floor((expMs - now.getTime()) / 1000);
    if (diffSec <= 0) {
      return {
        ...base,
        color: 'red' as const,
        label: 'LMS: токен стух',
        message: 'Термін дії токена SendPulse щойно закінчився. Натисніть, щоб оновити.',
        ratio: 0,
      };
    }
    // Scale ring against 12h (43200s) typical session lifetime
    const ratio = Math.max(0.05, Math.min(1, diffSec / (12 * 3600)));
    const hrs = Math.floor(diffSec / 3600);
    const mins = Math.floor((diffSec % 3600) / 60);
    const dur = hrs > 0 ? `${hrs} год ${mins} хв` : `${mins} хв`;
    if (diffSec <= 7200 && base.color !== 'red') {
      return {
        ...base,
        color: 'yellow' as const,
        label: `LMS: ще ${dur}`,
        message: `Токен скоро закінчиться (залишилось ${dur}). Натисніть, щоб замінити.`,
        ratio,
      };
    }
    if (base.color === 'green') {
      return {
        ...base,
        label: `LMS: активний (${dur})`,
        ratio,
      };
    }
    return { ...base, ratio };
  }, [user.lms_health, now]);

  const ringStrokeColor = {
    green: '#34d399',
    yellow: '#fbbf24',
    red: '#f43f5e',
  }[computedLms.color];

  const ringCircumference = 2 * Math.PI * 14; // r=14 inside 34x34 SVG
  const ringDashOffset = ringCircumference * (1 - computedLms.ratio);

  const shortCity = activeTimezone.includes('/')
    ? activeTimezone.split('/').pop()!.replace(/_/g, ' ')
    : activeTimezone;

  const navItems: { id: NavTabKey; label: string; icon: React.ReactNode }[] = [
    { id: 'upload', label: 'Завантаження', icon: <Rocket className="h-4 w-4 shrink-0" /> },
    { id: 'schedule', label: 'Розклад', icon: <Calendar className="h-4 w-4 shrink-0" /> },
    { id: 'thumbnails', label: 'Обкладинки', icon: <ImageIcon className="h-4 w-4 shrink-0" /> },
    { id: 'history', label: 'Історія', icon: <History className="h-4 w-4 shrink-0" /> },
    { id: 'settings', label: 'Налаштування', icon: <SettingsIcon className="h-4 w-4 shrink-0" /> },
    ...(user.is_admin
      ? [{ id: 'admin' as const, label: 'Керування', icon: <ShieldCheck className="h-4 w-4 shrink-0" /> }]
      : []),
  ];

  return (
    <>
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-slate-950/95 backdrop-blur-md">
        <div className="mx-auto flex max-w-[1600px] items-center justify-between gap-2 px-3 py-2 sm:px-6">
          {/* Left: Brand + Responsive Navigation Tabs */}
          <div className="flex items-center gap-2 sm:gap-4">
            <button
              type="button"
              onClick={() => onNavigateTab('upload')}
              className="flex items-center gap-2 pr-1 text-left"
            >
              <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-600/20 border border-indigo-500/30 text-indigo-400">
                <Video className="h-4 w-4" />
              </div>
              <span className="hidden text-sm font-bold tracking-tight text-white sm:inline">
                VideoITK
              </span>
            </button>

            <nav className="flex items-center gap-1 rounded-xl border border-slate-800/90 bg-slate-900/70 p-1">
              {navItems.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  title={item.label}
                  onClick={() => onNavigateTab(item.id)}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-semibold transition ${
                    activeTab === item.id
                      ? 'bg-indigo-600 text-white shadow'
                      : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-100'
                  }`}
                >
                  {item.icon}
                  <span className="hidden lg:inline">{item.label}</span>
                </button>
              ))}
            </nav>
          </div>

          {/* Right: Compact Clock/TZ + YouTube icon + LMS circular progress icon + Logout */}
          <div className="flex items-center gap-2">
            {/* Compact Clock + Timezone */}
            <button
              type="button"
              onClick={() => setShowTzModal(true)}
              title={`${clock.dateStr} ${clock.timeStr} • ${activeTimezone} (${clock.offsetStr}) — натисніть для зміни поясу`}
              className="group flex items-center gap-1.5 rounded-xl border border-slate-800 bg-slate-900/90 px-2.5 py-1.5 text-xs transition hover:border-indigo-500/50"
            >
              <Clock className="h-3.5 w-3.5 shrink-0 text-indigo-400" />
              <span className="font-mono font-semibold text-slate-100">
                {clock.timeStr.slice(0, 5)}
              </span>
              <span className="hidden sm:inline text-[11px] text-slate-400">
                • {shortCity}
              </span>
              {tzMismatch && (
                <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
              )}
            </button>

            {/* Small YouTube Status Icon */}
            <button
              type="button"
              onClick={() => onNavigateTab('settings')}
              title={
                user.youtube.connected
                  ? `YouTube: ${user.youtube.channel_title || 'Підключено'}`
                  : 'YouTube не підключено — натисніть для налаштування'
              }
              className={`relative flex h-9 w-9 items-center justify-center rounded-xl border transition ${
                user.youtube.connected
                  ? 'border-slate-800 bg-slate-900/90 text-red-500 hover:border-slate-700'
                  : 'border-rose-500/40 bg-rose-500/10 text-rose-400 hover:bg-rose-500/20'
              }`}
            >
              <Youtube className="h-4 w-4" />
              <span
                className={`absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border-2 border-slate-950 ${
                  user.youtube.connected ? 'bg-emerald-400' : 'bg-rose-500'
                }`}
              />
            </button>

            {/* Gradebook debts: green dot = all filled in, amber = could not check, a number = lessons with something missing */}
            {gradebookReminders && (
              <button
                type="button"
                onClick={() => setShowGradebookDebts(true)}
                title={
                  gradebookReminders.total_debts > 0
                    ? `Журнал: незаповнених занять — ${gradebookReminders.total_debts}`
                    : gradebookReminders.error
                      ? `Журнал не перевірено: ${gradebookReminders.error}`
                      : 'Журнал оцінок: усе заповнено'
                }
                aria-label="Нагадування по журналу"
                className={`relative flex h-9 w-9 items-center justify-center rounded-xl border transition ${
                  gradebookReminders.total_debts > 0 || gradebookReminders.error
                    ? 'border-amber-500/40 bg-amber-500/10 text-amber-300 hover:bg-amber-500/20'
                    : 'border-slate-800 bg-slate-900/90 text-emerald-400 hover:border-slate-700'
                }`}
              >
                <FileSpreadsheet className="h-4 w-4" />
                {gradebookReminders.total_debts > 0 ? (
                  <span className="absolute -right-1.5 -top-1.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-bold leading-none text-white ring-2 ring-slate-950">
                    {gradebookReminders.total_debts > 9 ? '9+' : gradebookReminders.total_debts}
                  </span>
                ) : (
                  <span
                    className={`absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border-2 border-slate-950 ${
                      gradebookReminders.error ? 'bg-amber-400' : 'bg-emerald-400'
                    }`}
                  />
                )}
              </button>
            )}

            {/* Small LMS Icon with Circular Shrinking Progress Ring */}
            <button
              type="button"
              onClick={() => setShowLmsModal(true)}
              title={`${computedLms.label} — ${computedLms.message}`}
              className="relative flex h-9 w-9 items-center justify-center rounded-full transition hover:scale-105 cursor-pointer"
            >
              <svg className="h-9 w-9 -rotate-90" viewBox="0 0 34 34">
                <circle
                  cx="17"
                  cy="17"
                  r="14"
                  fill="rgba(15,23,42,0.9)"
                  stroke="rgba(51,65,85,0.6)"
                  strokeWidth="2.5"
                />
                <circle
                  cx="17"
                  cy="17"
                  r="14"
                  fill="none"
                  stroke={ringStrokeColor}
                  strokeWidth="2.5"
                  strokeLinecap="round"
                  strokeDasharray={ringCircumference}
                  strokeDashoffset={computedLms.color === 'red' ? 0 : ringDashOffset}
                  className="transition-all duration-700"
                />
              </svg>
              <KeyRound
                className="absolute h-3.5 w-3.5"
                style={{ color: ringStrokeColor }}
              />
            </button>

            {/* User & Logout */}
            <div className="flex items-center gap-2 border-l border-slate-800 pl-2">
              <div className="hidden text-right xl:block">
                <div className="text-xs font-semibold text-slate-200">{user.name}</div>
                <div className="text-[10px] text-slate-400">{user.email}</div>
              </div>
              <button
                type="button"
                onClick={onLogout}
                title={`Вийти (${user.email})`}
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
            className={`border-t px-4 py-1 text-center text-[11px] ${
              computedLms.color === 'red'
                ? 'border-rose-500/30 bg-rose-950/50 text-rose-200'
                : 'border-amber-500/30 bg-amber-950/40 text-amber-200'
            }`}
          >
            <span>{computedLms.message} </span>
            <button
              type="button"
              onClick={() => setShowLmsModal(true)}
              className="ml-1.5 underline font-semibold hover:opacity-80"
            >
              Оновити токен →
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

      {showGradebookDebts && gradebookReminders && (
        <GradebookDebtsModal
          reminders={gradebookReminders}
          onClose={() => setShowGradebookDebts(false)}
          onRefresh={onRefreshGradebookReminders}
          onOpen={(t) => {
            setShowGradebookDebts(false);
            onOpenGradebook?.(t);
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

/* --- Gradebook reminders: past lessons with missing topics / attendance / grades --- */
const GradebookDebtsModal: React.FC<{
  reminders: GradebookReminderSummary;
  onClose: () => void;
  onRefresh?: () => void;
  onOpen: (t: GradebookTarget) => void;
}> = ({ reminders, onClose, onRefresh, onOpen }) => (
  <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 p-4 pt-20 backdrop-blur-sm">
    <div className="w-full max-w-lg rounded-2xl border border-slate-800 bg-slate-900 p-5 shadow-2xl">
      <div className="mb-3 flex items-center justify-between">
        <h3 className="flex items-center gap-2 text-base font-bold text-white">
          <FileSpreadsheet className="h-4 w-4 text-emerald-400" />
          Нагадування по журналу
        </h3>
        <div className="flex items-center gap-1">
          {onRefresh && (
            <button
              type="button"
              onClick={onRefresh}
              aria-label="Перечитати таблицю"
              className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
            >
              <RefreshCw className="h-4 w-4" />
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            aria-label="Закрити"
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
      </div>
      {reminders.error && (
        <div className="mb-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
          {reminders.error}
        </div>
      )}
      {reminders.items.length === 0 ? reminders.error ? null : (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-3 text-sm text-emerald-200">
          <CheckCircle2 className="h-4 w-4" />
          Усі минулі заняття за 30 днів заповнені
        </div>
      ) : (
        <ul className="max-h-[60vh] space-y-1.5 overflow-y-auto">
          {reminders.items.map((d) => (
            <li key={`${d.course_name}|${d.class_col}`}>
              <button
                type="button"
                onClick={() => onOpen({ course_name: d.course_name, target_date: d.date_iso || undefined })}
                className="flex w-full items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950/70 px-3 py-2 text-left hover:border-amber-500/50"
              >
                <span className="min-w-0">
                  <span className="block truncate text-sm font-semibold text-slate-100">{d.course_name}</span>
                  <span className="block text-[11px] text-amber-200">{d.message}</span>
                </span>
                <span className="shrink-0 font-mono text-xs text-slate-300">{formatIsoDate(d.date_iso) || d.date_label}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  </div>
);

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
  const uid = useId();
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
              <label htmlFor={`${uid}-school-id`} className="mb-1 block text-xs font-medium text-slate-300">
                ID Школи в SendPulse (School ID)
              </label>
              <input id={`${uid}-school-id`}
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
              <label htmlFor={`${uid}-token`} className="text-xs font-medium text-slate-300">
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
                <p className="text-amber-200">Простіше: налаштуйте закладку нижче — тоді копіювати нічого не треба.</p>
                <p>1. Увійдіть у свій кабінет SendPulse (через Google-акаунт) у вкладці курсів.</p>
                <p>2. Натисніть <code>F12</code> (або Inspect → вкладка <b>Network / Мережа</b>).</p>
                <p>
                  3. Клікніть будь-який запит до <code>edu-service</code> і скопіюйте заголовок{' '}
                  <code>Authorization</code> (можна разом зі словом <code>Bearer</code> — ми очистимо його автоматично!).
                </p>
              </div>
            )}

            <div className="relative">
              <input id={`${uid}-token`}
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

          <LmsBookmarkletHelp defaultOpen={!localHealth.has_token} />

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
