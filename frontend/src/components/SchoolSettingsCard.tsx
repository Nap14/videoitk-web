import React, { useEffect, useId, useState } from 'react';
import { Eye, EyeOff, ShieldCheck, Sparkles } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { SAVED_SECRET_MASK, useEditLocks } from '../lib/editLocks';
import type { CalendarStatus, LmsHealth, UserProfile } from '../lib/types';
import { EditLockButton, LockedFieldset } from './EditLock';

interface Props {
  user: UserProfile;
  onUserUpdated: (user: UserProfile) => void;
  onCalendarUpdated: (cal: CalendarStatus) => void;
  onLmsHealthUpdated: (health: LmsHealth, newSchoolId?: string) => void;
}

/** School-wide settings, in «Керування» (admins and the superadmin). */
export const SchoolSettingsCard: React.FC<Props> = ({
  user,
  onUserUpdated,
  onCalendarUpdated,
  onLmsHealthUpdated,
}) => {
  const uid = useId();
  const calendarEnabled = Boolean(user.calendar?.feature_enabled);
  const [schoolId, setSchoolId] = useState(user.lms_school_id);
  const [savingSchoolId, setSavingSchoolId] = useState(false);
  const [calendarAdminEmail, setCalendarAdminEmail] = useState<string>(
    user.calendar?.school_admin_email || ''
  );
  const [savingAdminEmail, setSavingAdminEmail] = useState(false);
  const [geminiKeyInput, setGeminiKeyInput] = useState('');
  const [showGeminiKey, setShowGeminiKey] = useState(false);
  const [savingGeminiKey, setSavingGeminiKey] = useState(false);
  const locks = useEditLocks();
  const [msg, setMsg] = useState('');
  const [errMsg, setErrMsg] = useState('');

  const savedAdminEmail = user.calendar?.school_admin_email || '';
  useEffect(() => setCalendarAdminEmail(savedAdminEmail), [savedAdminEmail]);

  const clearAlerts = () => {
    setMsg('');
    setErrMsg('');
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
      locks.lock('schoolId');
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка збереження School ID');
    } finally {
      setSavingSchoolId(false);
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
      locks.lock('adminEmail');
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
      setShowGeminiKey(false);
      locks.lock('gemini');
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
      setGeminiKeyInput('');
      setShowGeminiKey(false);
      locks.lock('gemini');
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Помилка видалення ключа Gemini AI');
    }
  };

  return (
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

        {(msg || errMsg) && (
          <div
            className={`rounded-xl border px-3 py-2 text-xs ${
              errMsg
                ? 'border-rose-500/40 bg-rose-500/10 text-rose-200'
                : 'border-indigo-500/40 bg-indigo-500/10 text-indigo-200'
            }`}
          >
            {errMsg || msg}
          </div>
        )}

        {/* Global LMS School ID */}
        <form onSubmit={handleSaveSchoolId} className="space-y-2">
          <label htmlFor={`${uid}-school-id`} className="block text-xs font-medium text-slate-300">
            SendPulse LMS School ID (спільний для всіх викладачів)
          </label>
          <div className="flex flex-wrap items-center gap-2.5">
            <LockedFieldset locked={!locks.isOn('schoolId')} className="flex flex-wrap items-center gap-2.5">
            <input id={`${uid}-school-id`}
              type="text"
              value={schoolId}
              onChange={(e) => setSchoolId(e.target.value)}
              placeholder="Наприклад: 10001"
              className="w-44 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 font-mono text-sm text-white"
            />
            {locks.isOn('schoolId') && (
            <button
              type="submit"
              disabled={savingSchoolId}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {savingSchoolId ? 'Збереження...' : 'Оновити School ID'}
            </button>
            )}
            </LockedFieldset>
            <EditLockButton
              editing={locks.isOn('schoolId')}
              onEdit={() => locks.unlock('schoolId')}
              onCancel={() => {
                setSchoolId(user.lms_school_id);
                locks.lock('schoolId');
              }}
              label="School ID"
            />
          </div>
        </form>

        {/* Google OAuth client is configured ONLY via .env on the server: mention it only when it is missing */}
        {user.is_superadmin && !user.youtube.has_client_secret && (
          <div className="border-t border-slate-800 pt-4 text-[11px] text-amber-200">
            Підключення до Google ще не налаштоване на сервері.
          </div>
        )}

        {calendarEnabled && (<>
        {/* School Calendar Admin Email */}
        <form
          onSubmit={handleSaveCalendarAdminEmail}
          className="border-t border-slate-800 pt-4 space-y-2"
        >
          <label htmlFor={`${uid}-calendar-admin-email`} className="block text-xs font-semibold text-slate-200">
            Головна адмін-пошта календарів школи
          </label>
          <p className="text-[11px] text-slate-400">
            Пошта акаунта школи, який створює та розшарює календарі/події викладачам (напр.{' '}
            <code>school-admin@example.com</code>). За нею автоматично визначається шкільний календар у
            кожного викладача та відсіюються особисті події.
          </p>
          <div className="flex flex-wrap items-center gap-2.5">
            <LockedFieldset locked={!locks.isOn('adminEmail')} className="flex flex-1 flex-wrap items-center gap-2.5">
            <input id={`${uid}-calendar-admin-email`}
              type="email"
              value={calendarAdminEmail}
              onChange={(e) => setCalendarAdminEmail(e.target.value)}
              placeholder="school-admin@example.com"
              className="flex-1 min-w-[220px] rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 font-mono text-xs text-white placeholder-slate-500"
            />
            {locks.isOn('adminEmail') && (
            <button
              type="submit"
              disabled={savingAdminEmail}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {savingAdminEmail ? 'Збереження...' : 'Зберегти пошту'}
            </button>
            )}
            </LockedFieldset>
            <EditLockButton
              editing={locks.isOn('adminEmail')}
              onEdit={() => locks.unlock('adminEmail')}
              onCancel={() => {
                setCalendarAdminEmail(user.calendar?.school_admin_email || '');
                locks.lock('adminEmail');
              }}
              label="адмін-пошта календарів"
            />
          </div>
        </form>

        {/* Shared Gemini AI API Key */}
        <form onSubmit={handleSaveGeminiKey} className="border-t border-slate-800 pt-4 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor={`${uid}-gemini-key`} className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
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
            Допомагає розпізнавати нові назви подій календаря та підбирати курси з LMS.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <LockedFieldset locked={!locks.isOn('gemini')} className="flex flex-1 flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[200px]">
              <input id={`${uid}-gemini-key`}
                type={locks.isOn('gemini') && !showGeminiKey ? 'password' : 'text'}
                autoComplete="off"
                value={locks.isOn('gemini') ? geminiKeyInput : user.calendar?.has_gemini_key ? SAVED_SECRET_MASK : ''}
                onChange={(e) => setGeminiKeyInput(e.target.value)}
                placeholder={locks.isOn('gemini') ? 'Вставте новий ключ' : 'Не задано'}
                className="w-full rounded-xl border border-slate-700 bg-slate-950 py-2 pl-3 pr-9 font-mono text-xs text-white placeholder-slate-500"
              />
              {locks.isOn('gemini') && (
              <button
                type="button"
                onClick={() => setShowGeminiKey(!showGeminiKey)}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white"
              >
                {showGeminiKey ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              </button>
              )}
            </div>
            {locks.isOn('gemini') && (
            <button
              type="submit"
              disabled={savingGeminiKey || !geminiKeyInput.trim()}
              className="rounded-xl bg-violet-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-violet-500 disabled:opacity-40"
            >
              {savingGeminiKey ? 'Збереження...' : 'Зберегти ключ'}
            </button>
            )}
            {locks.isOn('gemini') && user.calendar?.has_gemini_key && (
              <button
                type="button"
                onClick={handleDeleteGeminiKey}
                className="rounded-xl border border-rose-500/40 px-3 py-2 text-xs text-rose-300 hover:bg-rose-500/15"
              >
                Видалити
              </button>
            )}
            </LockedFieldset>
            <EditLockButton
              editing={locks.isOn('gemini')}
              onEdit={() => locks.unlock('gemini')}
              onCancel={() => {
                setGeminiKeyInput('');
                setShowGeminiKey(false);
locks.lock('gemini');
              }}
              label="ключ Gemini AI"
            />
          </div>
        </form>
        </>)}
      </div>
    </div>
  );
};
