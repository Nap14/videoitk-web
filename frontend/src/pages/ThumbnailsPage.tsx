import React, { useEffect, useRef, useState } from 'react';
import { Globe, Image as ImageIcon, Lock, Sparkles, Trash2, UploadCloud } from 'lucide-react';
import { apiFetch, getStoredToken } from '../lib/api';
import { formatBytes } from '../lib/timezones';
import type { ThumbnailItem } from '../lib/types';

export const ThumbnailsPage: React.FC = () => {
  const [items, setItems] = useState<ThumbnailItem[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadAsShared, setUploadAsShared] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [filterMode, setFilterMode] = useState<'all' | 'mine' | 'shared'>('all');
  const [feedback, setFeedback] = useState('');
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const loadThumbnails = async () => {
    const res = await apiFetch<{ thumbnails: ThumbnailItem[] }>('/api/thumbnails');
    setItems(res.thumbnails || []);
  };

  useEffect(() => {
    void loadThumbnails();
  }, []);

  const handleFiles = async (files: FileList | File[]) => {
    const arr = Array.from(files);
    if (arr.length === 0) return;

    setUploading(true);
    setFeedback('');
    try {
      const fd = new FormData();
      for (const f of arr) {
        fd.append('files', f);
      }
      const token = getStoredToken();
      const res = await fetch(`/api/thumbnails?is_shared=${uploadAsShared ? 'true' : 'false'}`, {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || 'Помилка завантаження обкладинок');
      }
      await loadThumbnails();
      setFeedback(`Успішно завантажено обкладинок: ${data.uploaded?.length || 0}`);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : 'Помилка завантаження');
    } finally {
      setUploading(false);
    }
  };

  const handleToggleShare = async (thumb: ThumbnailItem) => {
    setFeedback('');
    try {
      const res = await apiFetch<{ thumbnail: ThumbnailItem }>(
        `/api/thumbnails/${thumb.id}/share`,
        {
          method: 'PATCH',
          body: JSON.stringify({ is_shared: !thumb.is_shared }),
        }
      );
      setItems((prev) => prev.map((t) => (t.id === thumb.id ? res.thumbnail : t)));
    } catch (err) {
      // e.g. other teachers use it
      setFeedback(err instanceof Error ? err.message : 'Не вдалося змінити доступ до обкладинки');
    }
  };

  const handleDelete = async (id: number) => {
    setFeedback('');
    try {
      await apiFetch(`/api/thumbnails/${id}`, { method: 'DELETE' });
      setItems((prev) => prev.filter((t) => t.id !== id));
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : 'Не вдалося видалити обкладинку');
    }
  };

  const myThumbnails = items.filter((t) => t.is_owner);
  const sharedThumbnails = items.filter((t) => t.is_shared);

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2.5">
              <ImageIcon className="h-5 w-5 text-indigo-400" />
              <h2 className="text-xl font-bold text-white">Обкладинки для YouTube</h2>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Завантажуйте власні обкладинки або діліться ними з іншими викладачами школи. Файли понад 2 МБ
              автоматично оптимізуються під ліміт YouTube.
            </p>
          </div>

          <label className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-950 px-3 py-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={uploadAsShared}
              onChange={(e) => setUploadAsShared(e.target.checked)}
              className="rounded border-slate-700 bg-slate-900 text-indigo-500"
            />
            Одразу зробити завантажені спільними для всіх
          </label>
        </div>

        {/* Drag & Drop Upload Zone; also a button (click, Enter, Space) that opens the file picker */}
        <div
          role="button"
          tabIndex={0}
          aria-label="Обрати файли обкладинок"
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              fileInputRef.current?.click();
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            if (e.dataTransfer.files) {
              void handleFiles(e.dataTransfer.files);
            }
          }}
          onClick={() => fileInputRef.current?.click()}
          className={`mt-5 flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed p-8 text-center transition focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950 ${
            dragOver
              ? 'border-indigo-500 bg-indigo-500/10'
              : 'border-slate-700 bg-slate-950/60 hover:border-indigo-500/50 hover:bg-slate-950'
          }`}
        >
          <UploadCloud className="mb-2 h-8 w-8 text-indigo-400" />
          <div className="text-sm font-semibold text-slate-200">
            {uploading
              ? 'Завантаження та оптимізація зображень...'
              : 'Перетягніть зображення сюди або натисніть, щоб обрати файли'}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            Підтримуються PNG, JPG, WEBP (можна обрати одразу всі файли обкладинок)
          </div>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            multiple
            onChange={(e) => {
              if (e.target.files) void handleFiles(e.target.files);
              e.target.value = '';
            }}
            className="hidden"
          />
        </div>

        {feedback && (
          <div role="status" className="mt-3 rounded-xl border border-indigo-500/30 bg-indigo-500/10 px-3.5 py-2 text-xs text-indigo-200">
            {feedback}
          </div>
        )}
      </div>

      {/* Filter Pills */}
      <div className="flex flex-wrap items-center gap-2">
        {[
          { id: 'all', label: `Усі (${items.length})` },
          { id: 'mine', label: `Тільки мої (${myThumbnails.length})` },
          { id: 'shared', label: `Спільні школи (${sharedThumbnails.length})` },
        ].map((f) => (
          <button
            key={f.id}
            type="button"
            onClick={() => setFilterMode(f.id as 'all' | 'mine' | 'shared')}
            className={`rounded-xl border px-3.5 py-1.5 text-xs font-semibold transition ${
              filterMode === f.id
                ? 'border-indigo-500 bg-indigo-600 text-white'
                : 'border-slate-800 bg-slate-900 text-slate-400 hover:border-slate-700 hover:text-slate-200'
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      {/* My Thumbnails */}
      {filterMode === 'all' || filterMode === 'mine' ? (
        <div className="space-y-3">
          <h3 className="text-sm font-bold text-slate-200">Мої обкладинки ({myThumbnails.length})</h3>
          {myThumbnails.length === 0 ? (
            <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">
              У вас ще немає власних обкладинок.
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
              {myThumbnails.map((t) => (
                <ThumbnailCard
                  key={t.id}
                  thumb={t}
                  onToggleShare={() => handleToggleShare(t)}
                  onDelete={() => handleDelete(t.id)}
                />
              ))}
            </div>
          )}
        </div>
      ) : null}

      {/* Shared Thumbnails (includes own shared + colleagues' shared) */}
      {(filterMode === 'shared' ||
        (filterMode === 'all' && sharedThumbnails.some((t) => !t.is_owner))) && (
        <div className="space-y-3">
          <h3 className="flex items-center gap-2 text-sm font-bold text-slate-200">
            <Globe className="h-4 w-4 text-indigo-400" />
            Спільні обкладинки школи ({sharedThumbnails.length})
          </h3>
          {sharedThumbnails.length === 0 ? (
            <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">
              Поки немає спільних обкладинок. Натисніть іконку глобуса 🌐 на своїй обкладинці, щоб поділитися нею з колегами.
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
              {(filterMode === 'shared'
                ? sharedThumbnails
                : sharedThumbnails.filter((t) => !t.is_owner)
              ).map((t) => (
                <ThumbnailCard
                  key={t.id}
                  thumb={t}
                  onToggleShare={t.is_owner ? () => handleToggleShare(t) : undefined}
                  onDelete={t.is_owner ? () => handleDelete(t.id) : undefined}
                />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

const ThumbnailCard: React.FC<{
  thumb: ThumbnailItem;
  onToggleShare?: () => void;
  onDelete?: () => void;
}> = ({ thumb, onToggleShare, onDelete }) => (
  <div className="group overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/80 shadow transition hover:border-slate-700">
    <div className="relative aspect-video bg-slate-950">
      <img
        src={thumb.image_url}
        alt={thumb.name}
        className="h-full w-full object-cover"
      />
      <div className="absolute left-2 top-2 flex flex-wrap gap-1">
        {thumb.was_compressed && (
          <span className="inline-flex items-center gap-1 rounded-md bg-emerald-950/90 border border-emerald-500/40 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
            <Sparkles className="h-3 w-3" />
            &lt;2МБ
          </span>
        )}
        {thumb.is_shared && (
          <span className="inline-flex items-center gap-1 rounded-md bg-indigo-950/90 border border-indigo-500/40 px-2 py-0.5 text-[10px] font-medium text-indigo-200">
            <Globe className="h-3 w-3" />
            Спільна
          </span>
        )}
      </div>
    </div>
    <div className="flex items-center justify-between gap-2 p-3">
      <div className="min-w-0">
        <div className="truncate text-sm font-semibold text-white" title={thumb.name}>
          {thumb.name}
        </div>
        <div className="text-[11px] text-slate-400">
          {thumb.width}×{thumb.height} • {formatBytes(thumb.size_bytes)}
          {!thumb.is_owner && thumb.owner_name ? ` • ${thumb.owner_name}` : ''}
        </div>
      </div>
      {thumb.is_owner && (
        <div className="flex items-center gap-1">
          {onToggleShare && (
            <button
              type="button"
              onClick={onToggleShare}
              title={
                thumb.is_shared
                  ? 'Спільна для всіх (натисніть, щоб зробити приватною)'
                  : 'Приватна (натисніть, щоб поділитися з усіма)'
              }
              className={`rounded-lg p-1.5 transition ${
                thumb.is_shared
                  ? 'bg-indigo-500/20 text-indigo-300 hover:bg-indigo-500/30'
                  : 'text-slate-400 hover:bg-slate-800 hover:text-slate-200'
              }`}
            >
              {thumb.is_shared ? <Globe className="h-4 w-4" /> : <Lock className="h-4 w-4" />}
            </button>
          )}
          {onDelete && (
            <button
              type="button"
              onClick={onDelete}
              title="Видалити обкладинку"
              className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-500/15 hover:text-rose-400"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          )}
        </div>
      )}
    </div>
  </div>
);
