import { getStoredToken } from './api';

// 8 MB chunk size (must be a multiple of 256 KB for YouTube Resumable Upload API)
const CHUNK_SIZE = 8 * 1024 * 1024;

export async function uploadVideoResumable(params: {
  recordId: number;
  uploadUrl: string;
  file: File;
  onProgress: (percent: number, mode: 'direct' | 'proxy') => void;
}): Promise<string> {
  const { recordId, uploadUrl, file, onProgress } = params;
  const total = file.size;
  let offset = 0;
  let useProxyFallback = false;

  while (offset < total) {
    const end = Math.min(offset + CHUNK_SIZE, total);
    const chunk = file.slice(offset, end);
    const contentRange = `bytes ${offset}-${end - 1}/${total}`;

    if (!useProxyFallback) {
      try {
        const directRes = await fetch(uploadUrl, {
          method: 'PUT',
          headers: {
            'Content-Type': file.type || 'video/mp4',
            'Content-Range': contentRange,
          },
          body: chunk,
        });

        if (directRes.status === 200 || directRes.status === 201) {
          const data = await directRes.json();
          onProgress(100, 'direct');
          if (!data.id) {
            throw new Error('YouTube не повернув ID завантаженого відео');
          }
          return data.id as string;
        }

        if (directRes.status === 308) {
          offset = end;
          onProgress(Math.round((offset / total) * 100), 'direct');
          continue;
        }

        throw new Error(`Помилка YouTube при прямому завантаженні (${directRes.status})`);
      } catch (err) {
        // TypeError in fetch indicates CORS block on Google's upload endpoint
        // (common when client_secret is 'installed' Desktop app without Authorized JS Origins).
        // Switch seamlessly to chunked proxy streaming via our backend!
        if (err instanceof TypeError && offset === 0) {
          useProxyFallback = true;
        } else {
          throw err;
        }
      }
    }

    if (useProxyFallback) {
      const token = getStoredToken();
      const proxyRes = await fetch(`/api/uploads/${recordId}/chunk`, {
        method: 'PUT',
        headers: {
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
          'Content-Type': file.type || 'video/mp4',
          'X-Upload-Content-Range': contentRange,
        },
        body: chunk,
      });

      if (!proxyRes.ok) {
        let msg = `Помилка завантаження чанку (${proxyRes.status})`;
        try {
          const j = await proxyRes.json();
          if (j.detail) msg = j.detail;
        } catch {
          // ignore
        }
        throw new Error(msg);
      }

      const data = await proxyRes.json();
      if (data.status === 'completed' && data.video_id) {
        onProgress(100, 'proxy');
        return data.video_id as string;
      }

      offset = end;
      onProgress(Math.round((offset / total) * 100), 'proxy');
    }
  }

  throw new Error('Завантаження завершилось без отримання ID відео');
}
