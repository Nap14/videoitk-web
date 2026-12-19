import React, { useEffect, useState } from 'react';
import {
  Download,
  ExternalLink,
  History,
  RefreshCw,
  Trash2,
} from 'lucide-react';
import { ErrorHelp } from '../components/ErrorHelp';
import { LmsLessonPicker } from '../components/LmsLessonPicker';
import { apiFetch, getStoredToken } from '../lib/api';
import { lmsStatusBadgeClass, lmsStatusLabel, youtubeStatusLabel } from '../lib/statusLabels';
import type { LmsHealth, UploadRecordItem } from '../lib/types';

interface HistoryPageProps {
  onLmsHealthChange: (health: LmsHealth) => void;
  /** A lesson topic was written to the gradebook (refresh the reminders) */
  onGradebookChanged?: () => void;
}

export const HistoryPage: React.FC<HistoryPageProps> = ({ onLmsHealthChange, onGradebookChanged }) => {
  const [records, setRecords] = useState<UploadRecordItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [retryingAll, setRetryingAll] = useState(false);
  const [syncingId, setSyncingId] = useState<number | null>(null);
  const [banner, setBanner] = useState('');
  /** The record whose LMS lesson the teacher is picking by hand */
  const [pickingFor, setPickingFor] = useState<UploadRecordItem | null>(null);

  const loadHistory = async () => {
    setLoading(true);
    try {
      const res = await apiFetch<{ records: UploadRecordItem[] }>('/api/uploads/history');
      setRecords(res.records || []);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadHistory();
  }, []);

  const handleSyncSingle = async (id: number, lessonId?: number) => {
    setSyncingId(id);
    setBanner('');
    try {
      const res = await apiFetch<{
        record_id: number;
        lms_status: string;
        lms_lesson_name: string | null;
        lms_details: string;
        lms_health: LmsHealth;
        gradebook_topic_synced?: boolean;
      }>(`/api/lms/sync-record/${id}`, {
        method: 'POST',
        ...(lessonId !== undefined ? { body: JSON.stringify({ lesson_id: lessonId }) } : {}),
      });

      onLmsHealthChange(res.lms_health);
      if (res.gradebook_topic_synced) onGradebookChanged?.();
      setRecords((prev) =>
        prev.map((r) =>
          r.id === id
            ? {
                ...r,
                lms_status: res.lms_status,
                lms_lesson_name: res.lms_lesson_name,
                lms_details: res.lms_details,
              }
            : r
        )
      );
    } catch (err) {
      setBanner(err instanceof Error ? err.message : 'Помилка синхронізації');
    } finally {
      setSyncingId(null);
    }
  };

  const handleRetryPending = async () => {
    setRetryingAll(true);
    setBanner('');
    try {
      const res = await apiFetch<{
        processed: number;
        synced: number;
        failed: number;
        lms_health: LmsHealth;
        gradebook_topics_synced?: number;
      }>('/api/lms/retry-pending', { method: 'POST' });
      onLmsHealthChange(res.lms_health);
      if (res.gradebook_topics_synced) onGradebookChanged?.();
      setBanner(
        `Оброблено уроків: ${res.processed} (додано в LMS: ${res.synced}, помилок: ${res.failed})`
      );
      await loadHistory();
    } catch (err) {
      setBanner(err instanceof Error ? err.message : 'Помилка повторної синхронізації');
    } finally {
      setRetryingAll(false);
    }
  };

  const downloadCsv = async (kind: 'youtube' | 'lms') => {
    const token = getStoredToken();
    const res = await fetch(`/api/uploads/export-csv?kind=${kind}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${kind}_report.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleDelete = async (id: number) => {
    await apiFetch(`/api/uploads/${id}`, { method: 'DELETE' });
    setRecords((prev) => prev.filter((r) => r.id !== id));
  };

  const pendingCount = records.filter(
    (r) => r.youtube_url && ['pending', 'failed', 'auth_error'].includes(r.lms_status)
  ).length;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
        <div>
          <div className="flex items-center gap-2.5">
            <History className="h-5 w-5 text-indigo-400" />
            <h2 className="text-xl font-bold text-white">Історія завантажень та звіти</h2>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Якщо токен SendPulse був прострочений під час завантаження на YouTube — оновіть токен у шапці й натисніть
            «Досинхронізувати LMS».
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {pendingCount > 0 && (
            <button
              type="button"
              disabled={retryingAll}
              onClick={handleRetryPending}
              className="inline-flex items-center gap-1.5 rounded-xl bg-amber-600 px-4 py-2 text-xs font-semibold text-white hover:bg-amber-500 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${retryingAll ? 'animate-spin' : ''}`} />
              Досинхронізувати LMS ({pendingCount})
            </button>
          )}

          <button
            type="button"
            onClick={() => downloadCsv('youtube')}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <Download className="h-3.5 w-3.5 text-indigo-400" />
            YouTube CSV
          </button>

          <button
            type="button"
            onClick={() => downloadCsv('lms')}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <Download className="h-3.5 w-3.5 text-emerald-400" />
            LMS CSV
          </button>

          <button
            type="button"
            onClick={loadHistory}
            className="rounded-xl border border-slate-700 bg-slate-950 p-2 text-slate-300 hover:bg-slate-800"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {banner && (
        <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/10 px-4 py-2.5 text-xs text-indigo-200">
          {banner}
        </div>
      )}

      {records.length === 0 ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-10 text-center text-sm text-slate-400">
          Історія завантажень поки порожня.
        </div>
      ) : (
        <div className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/70">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-slate-950/80 text-slate-400 uppercase">
                <tr>
                  <th className="px-4 py-3">Дата уроку</th>
                  <th className="px-4 py-3">Курс</th>
                  <th className="px-4 py-3">YouTube</th>
                  <th className="px-4 py-3">SendPulse LMS</th>
                  <th className="px-4 py-3 text-right">Дії</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {records.map((r) => (
                  <tr key={r.id} className="hover:bg-slate-900/50">
                    <td className="px-4 py-3">
                      <div className="font-mono font-semibold text-slate-200">
                        {r.lesson_date_str}
                      </div>
                      <div className="text-[11px] text-slate-500">{r.timezone_used}</div>
                    </td>

                    <td className="px-4 py-3">
                      <div className="font-semibold text-white">
                        {r.course_name}
                        {r.part_suffix}
                      </div>
                      {r.lms_course_id && (
                        <div className="text-[11px] text-slate-400">LMS ID: {r.lms_course_id}</div>
                      )}
                    </td>

                    <td className="px-4 py-3">
                      {r.youtube_url ? (
                        <a
                          href={r.youtube_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 font-medium text-indigo-400 hover:underline"
                        >
                          {r.youtube_url}
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      ) : (
                        <span className={r.youtube_status === 'failed' ? 'text-rose-400' : 'text-slate-400'}>
                          {youtubeStatusLabel(r.youtube_status)}
                        </span>
                      )}
                      {r.youtube_details &&
                        (r.youtube_status === 'failed' || r.youtube_details.includes('помилка ') ? (
                          <ErrorHelp details={r.youtube_details} />
                        ) : (
                          <div className="text-[11px] text-slate-400">{r.youtube_details}</div>
                        ))}
                    </td>

                    <td className="px-4 py-3">
                      <span
                        className={`inline-block rounded-md px-2 py-0.5 text-[11px] font-semibold ${lmsStatusBadgeClass(
                          r.lms_status
                        )}`}
                      >
                        {lmsStatusLabel(r.lms_status)}
                      </span>
                      {r.lms_lesson_name && (
                        <div className="mt-0.5 text-[11px] text-slate-300">
                          Урок: {r.lms_lesson_name}
                        </div>
                      )}
                      {r.lms_details &&
                        (['failed', 'auth_error'].includes(r.lms_status) ? (
                          <ErrorHelp key={r.lms_details} details={r.lms_details} />
                        ) : (
                          <div className="text-[11px] text-slate-400">{r.lms_details}</div>
                        ))}
                      {r.lms_status === 'failed' && r.youtube_url && r.lms_details.includes('не знайдено в курсі') && (
                        <button
                          type="button"
                          disabled={syncingId === r.id}
                          onClick={() => setPickingFor(r)}
                          className="mt-1 inline-flex items-center rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/20"
                        >
                          Обрати урок
                        </button>
                      )}
                    </td>

                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        {r.youtube_url && (
                          <button
                            type="button"
                            disabled={syncingId === r.id}
                            onClick={() => handleSyncSingle(r.id)}
                            title="Синхронізувати з уроком у SendPulse LMS"
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:bg-slate-800"
                          >
                            <RefreshCw
                              className={`h-3 w-3 ${syncingId === r.id ? 'animate-spin' : ''}`}
                            />
                            Sync LMS
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => handleDelete(r.id)}
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-500/15 hover:text-rose-400"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {pickingFor && (
        <LmsLessonPicker
          recordId={pickingFor.id}
          videoLabel={`${pickingFor.course_name}${pickingFor.part_suffix} ${pickingFor.lesson_date_str.split(' ')[0]}`}
          onClose={() => setPickingFor(null)}
          onPick={(lesson) => {
            const id = pickingFor.id;
            setPickingFor(null);
            void handleSyncSingle(id, lesson.id);
          }}
        />
      )}
    </div>
  );
};
