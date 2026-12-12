import React, { useEffect, useId, useState } from 'react';
import { CheckCircle2, ChevronDown, ExternalLink, FileSpreadsheet, RefreshCw } from 'lucide-react';
import { EditLockButton, LockedFieldset } from './EditLock';
import { apiFetch } from '../lib/api';
import { isPreviewMode } from '../lib/preview/mode';
import type { GradebookStatus, GradebookTabsResponse } from '../lib/types';

interface Props {
  status: GradebookStatus;
  onStatusUpdated: (st: GradebookStatus) => void;
  /** Course tabs were bound (the reminders have to be recounted) */
  onBindingsChanged?: () => void;
}

/** Settings card: connect Google Sheets, pick the gradebook spreadsheet, bind schedule courses to its tabs. */
export const GradebookSettingsCard: React.FC<Props> = ({ status, onStatusUpdated, onBindingsChanged }) => {
  const uid = useId();
  const [sheetUrl, setSheetUrl] = useState('');
  const [tabsInfo, setTabsInfo] = useState<GradebookTabsResponse | null>(null);
  const [loadingTabs, setLoadingTabs] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [showMapping, setShowMapping] = useState(false);
  const [editMapping, setEditMapping] = useState(false);

  const hasSheet = Boolean(status.connected && status.spreadsheet_id);

  // Refresh the status when Settings open
  useEffect(() => {
    apiFetch<GradebookStatus>('/api/gradebook/status')
      .then(onStatusUpdated)
      .catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadTabs = async (refresh = false) => {
    setLoadingTabs(true);
    try {
      setTabsInfo(await apiFetch<GradebookTabsResponse>(`/api/gradebook/tabs${refresh ? '?refresh=true' : ''}`));
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Не вдалося прочитати вкладки таблиці');
    } finally {
      setLoadingTabs(false);
    }
  };

  useEffect(() => {
    if (hasSheet) void loadTabs();
    else setTabsInfo(null);
  }, [hasSheet, status.spreadsheet_id]);

  const clear = () => {
    setMsg('');
    setErr('');
  };

  const startOauth = async () => {
    clear();
    try {
      const res = await apiFetch<{ auth_url: string }>(
        `/api/gradebook/oauth/start?frontend_return_url=${encodeURIComponent(window.location.origin)}`
      );
      if (isPreviewMode()) {
        onStatusUpdated(await apiFetch<GradebookStatus>('/api/gradebook/status'));
        return;
      }
      window.location.href = res.auth_url;
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Помилка запуску авторизації Google Sheets');
    }
  };

  const disconnect = async () => {
    clear();
    try {
      onStatusUpdated(await apiFetch<GradebookStatus>('/api/gradebook/disconnect', { method: 'DELETE' }));
      setMsg('Google Sheets відключено');
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Не вдалося відключити');
    }
  };

  const saveSheet = async (e: React.FormEvent) => {
    e.preventDefault();
    clear();
    if (!sheetUrl.trim()) return;
    setBusy(true);
    try {
      const res = await apiFetch<GradebookTabsResponse & { status: GradebookStatus; auto_bound: Record<string, string> }>(
        '/api/gradebook/spreadsheet',
        { method: 'PUT', body: JSON.stringify({ spreadsheet_url_or_id: sheetUrl.trim() }) }
      );
      onStatusUpdated(res.status);
      onBindingsChanged?.();
      setTabsInfo(res);
      setSheetUrl('');
      const n = Object.keys(res.auto_bound || {}).length;
      setMsg(`Таблицю «${res.spreadsheet_title}» підключено${n ? `, автоматично прив'язано курсів: ${n}` : ''}`);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : 'Не вдалося відкрити таблицю');
    } finally {
      setBusy(false);
    }
  };

  const bindTab = async (course: string, tab: string) => {
    clear();
    try {
      await apiFetch('/api/gradebook/course-tab', {
        method: 'PUT',
        body: JSON.stringify({ course_name: course, sheet_tab: tab }),
      });
      onBindingsChanged?.();
      await loadTabs();
      setMsg(tab ? `«${course}» → вкладка «${tab}»` : `Прив'язку «${course}» знято`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Не вдалося зберегти прив'язку");
    }
  };

  const tabTitles = (tabsInfo?.tabs || []).filter((t) => !t.is_service).map((t) => t.title);

  return (
    <div className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <FileSpreadsheet className="h-5 w-5 text-emerald-400" />
            <h2 className="text-lg font-bold text-white">Журнал оцінок (Google Sheets)</h2>
          </div>
          {status.connected ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-300">
              <CheckCircle2 className="h-3.5 w-3.5" />
              {status.spreadsheet_title || 'Підключено'}
            </span>
          ) : (
            <span className="rounded-full border border-slate-700 bg-slate-800/80 px-3 py-1 text-xs font-medium text-slate-300">
              Не підключено
            </span>
          )}
        </div>

        <p className="text-xs leading-relaxed text-slate-400">
          Ваша Google Таблиця-журнал: одна вкладка на групу чи індивідуального учня. Оцінки й присутність ставляться
          прямо з Розкладу, а теми уроків підтягуються з SendPulse LMS після заливки відео.
        </p>

        {status.connected && (
          <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
            {status.account_email && (
              <div className="text-[11px] text-slate-400">
                Google-акаунт: <span className="font-mono text-slate-200">{status.account_email}</span>
              </div>
            )}
            {hasSheet && status.spreadsheet_url && (
              <a
                href={status.spreadsheet_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-300 hover:text-emerald-200"
              >
                {status.spreadsheet_title || 'Журнал'} — Відкрити в Google Sheets ↗
              </a>
            )}
            <form onSubmit={saveSheet} className="space-y-1.5">
              <label htmlFor={`${uid}-sheet`} className="block text-xs font-medium text-slate-300">
                {hasSheet ? 'Змінити таблицю журналу' : 'Посилання на Google Таблицю журналу'}
              </label>
              <div className="flex gap-2">
                <input
                  id={`${uid}-sheet`}
                  value={sheetUrl}
                  onChange={(e) => setSheetUrl(e.target.value)}
                  placeholder="https://docs.google.com/spreadsheets/d/..."
                  className="min-w-0 flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
                />
                <button
                  type="submit"
                  disabled={busy || !sheetUrl.trim()}
                  className="rounded-xl bg-emerald-600 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-40"
                >
                  {busy ? 'Перевіряю…' : 'Зберегти'}
                </button>
              </div>
            </form>

            {hasSheet && (() => {
              const courses = tabsInfo?.courses || [];
              const unbound = courses.filter((c) => !c.tab_exists).length;
              return (
                <div className="space-y-2 pt-1">
                  <div className="flex items-center justify-between gap-2">
                    <button
                      type="button"
                      aria-expanded={showMapping}
                      onClick={() => {
                        setShowMapping((v) => !v);
                        setEditMapping(false);
                      }}
                      className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-300 hover:text-white"
                    >
                      <ChevronDown className={`h-3.5 w-3.5 transition ${showMapping ? '' : '-rotate-90'}`} />
                      Курси розкладу → вкладки журналу
                      <span className="text-[11px] font-normal text-slate-500">
                        {courses.length - unbound} з {courses.length}
                      </span>
                      {unbound > 0 && (
                        <span className="rounded bg-amber-500/20 px-1.5 text-[10px] font-semibold text-amber-300">
                          не прив&apos;язано: {unbound}
                        </span>
                      )}
                    </button>
                    {showMapping && (
                      <div className="flex items-center gap-2">
                      <EditLockButton
                        editing={editMapping}
                        onEdit={() => setEditMapping(true)}
                        onCancel={() => setEditMapping(false)}
                        label="вкладки журналу курсів"
                      />
                      <button
                        type="button"
                        disabled={loadingTabs}
                        onClick={() => void loadTabs(true)}
                        className="inline-flex items-center gap-1 text-[11px] text-indigo-300 hover:text-indigo-200"
                      >
                        <RefreshCw className={`h-3 w-3 ${loadingTabs ? 'animate-spin' : ''}`} />
                        Оновити
                      </button>
                      </div>
                    )}
                  </div>
                  {showMapping && (
                    <>
                      <p className="text-[11px] text-slate-500">
                        Вкладку також можна змінити в налаштуваннях заняття в Розкладі.
                      </p>
                      {courses.length === 0 && !loadingTabs && (
                        <div className="text-[11px] text-slate-500">У розкладі ще немає курсів.</div>
                      )}
                      <LockedFieldset locked={!editMapping} className="space-y-2">
                      {courses.map((c) => (
                        <div key={c.course_name} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] items-center gap-2">
                          <span className="truncate text-xs text-slate-200" title={c.course_name}>
                            {c.course_name}
                          </span>
                          <select
                            aria-label={`Вкладка журналу для ${c.course_name}`}
                            value={c.sheet_tab}
                            onChange={(e) => void bindTab(c.course_name, e.target.value)}
                            className={`w-full rounded-lg border bg-slate-950 px-2 py-1.5 text-[11px] text-white ${
                              c.tab_exists ? 'border-slate-700' : 'border-amber-500/50'
                            }`}
                          >
                            <option value="">
                              {c.suggested_tab ? `— не прив'язано (схоже: ${c.suggested_tab})` : "— не прив'язано"}
                            </option>
                            {/* a deleted or renamed tab stays visible, so that it can be unbound */}
                            {c.sheet_tab && !tabTitles.includes(c.sheet_tab) && (
                              <option value={c.sheet_tab}>
                                {c.sheet_tab}
                                {c.tab_exists ? '' : ' (немає в таблиці)'}
                              </option>
                            )}
                            {tabTitles.map((t) => (
                              <option key={t} value={t}>
                                {t}
                              </option>
                            ))}
                          </select>
                        </div>
                      ))}
                      </LockedFieldset>
                    </>
                  )}
                </div>
              );
            })()}
          </div>
        )}

        {!status.has_client_secret && (
          <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-200">
            Підключення до Google ще не налаштоване на сервері.
          </div>
        )}
        {msg && <div className="text-xs text-emerald-300">{msg}</div>}
        {err && <div className="text-xs text-rose-300">{err}</div>}
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-2.5 pt-2">
        <button
          type="button"
          disabled={!status.has_client_secret}
          onClick={startOauth}
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-40"
        >
          <ExternalLink className="h-4 w-4" />
          {status.connected ? 'Перепідключити Google Sheets' : 'Підключити Google Sheets'}
        </button>
        {status.connected && (
          <button
            type="button"
            onClick={disconnect}
            className="rounded-xl border border-rose-500/40 px-3 py-2 text-xs text-rose-300 hover:bg-rose-500/15"
          >
            Відключити
          </button>
        )}
      </div>
    </div>
  );
};
