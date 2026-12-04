import React, { useEffect, useRef, useState } from 'react';
import { Image as ImageIcon, Sparkles, Trash2, UploadCloud } from 'lucide-react';
import { apiFetch, getStoredToken, thumbnailImageUrl } from '../lib/api';
import { formatBytes } from '../lib/timezones';
import type { ThumbnailItem } from '../lib/types';

export const ThumbnailsPage: React.FC = () => {
  const [items, setItems] = useState<ThumbnailItem[]>([]);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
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
      const res = await fetch('/api/thumbnails', {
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

  const handleDelete = async (id: number) => {
    await apiFetch(`/api/thumbnails/${id}`, { method: 'DELETE' });
    setItems((prev) => prev.filter((t) => t.id !== id));
  };

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
        <div className="flex items-center gap-2.5">
          <ImageIcon className="h-5 w-5 text-indigo-400" />
          <h2 className="text-xl font-bold text-white">Мої обкладинки для YouTube</h2>
        </div>
        <p className="mt-1 text-xs text-slate-400">
          У кожного викладача власний персональний набір зображень. Завантажте обкладинки ваших напрямків — якщо файл
          перевищує ліміт YouTube (2 МБ), сервер автоматично оптимізує його зі збереженням якості.
        </p>

        {/* Drag & Drop Upload Zone */}
        <div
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
          className={`mt-5 flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed p-8 text-center transition ${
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
          <div className="mt-3 rounded-xl border border-indigo-500/30 bg-indigo-500/10 px-3.5 py-2 text-xs text-indigo-200">
            {feedback}
          </div>
        )}
      </div>

      {/* Gallery Grid */}
      {items.length === 0 ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-10 text-center text-sm text-slate-400">
          Ваша галерея поки порожня. Додайте обкладинки, щоб прикріплювати їх до занять у розкладі.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
          {items.map((t) => (
            <div
              key={t.id}
              className="group overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/80 shadow transition hover:border-slate-700"
            >
              <div className="relative aspect-video bg-slate-950">
                <img
                  src={thumbnailImageUrl(t.id)}
                  alt={t.name}
                  className="h-full w-full object-cover"
                />
                {t.was_compressed && (
                  <span className="absolute left-2 top-2 inline-flex items-center gap-1 rounded-md bg-emerald-950/90 border border-emerald-500/40 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                    <Sparkles className="h-3 w-3" />
                    Оптимізовано &lt;2МБ
                  </span>
                )}
              </div>
              <div className="flex items-center justify-between gap-2 p-3">
                <div className="min-w-0">
                  <div className="truncate text-sm font-semibold text-white" title={t.name}>
                    {t.name}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {t.width}×{t.height} • {formatBytes(t.size_bytes)}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => handleDelete(t.id)}
                  title="Видалити обкладинку"
                  className="rounded-lg p-2 text-slate-400 hover:bg-rose-500/15 hover:text-rose-400"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
