import { getStoredToken } from './api';

// 8 MB chunk size (must be a multiple of 256 KB for YouTube Resumable Upload API)
const CHUNK_SIZE = 8 * 1024 * 1024;
const MAX_RETRIES = 6; // per stuck position: ~2+4+8+16+32+60 s ≈ 2 min of waiting in total
const MAX_BACKOFF_SECONDS = 60;

type TransportMode = 'direct' | 'proxy';

/** Result of one request to the resumable session (either direct to Google or via our proxy). */
type SessionReply =
  | { kind: 'done'; videoId: string }
  | { kind: 'incomplete'; nextOffset: number | null } // null = server did not tell us
  | { kind: 'retryable'; reason: string }
  | { kind: 'fatal'; reason: string };

class CorsBlockedError extends Error {}

/**
 * Parses YouTube's `Range: bytes=0-12345` header into the next byte to send (12346).
 * No header on a 308 means YouTube has stored nothing yet -> 0.
 */
export function nextOffsetFromRange(range: string | null): number {
  if (!range) return 0;
  const m = /bytes=\d+-(\d+)/.exec(range);
  return m ? Number(m[1]) + 1 : 0;
}

function isRetryableStatus(status: number): boolean {
  return status === 429 || status >= 500;
}

/** Throws when the file was deleted, moved or changed on the disk after the folder was chosen. */
export async function assertFileReadable(file: File): Promise<void> {
  try {
    await file.slice(0, 1).arrayBuffer();
  } catch {
    throw new Error(
      'Файл відео недоступний: його видалили, перемістили або змінили на диску. Оберіть папку ще раз. Якщо це відео вже завантажували, воно є в «Історії»'
    );
  }
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

async function directRequest(uploadUrl: string, contentRange: string, body: Blob | null, mime: string): Promise<SessionReply> {
  let res: Response;
  try {
    res = await fetch(uploadUrl, {
      method: 'PUT',
      headers: body ? { 'Content-Type': mime, 'Content-Range': contentRange } : { 'Content-Range': contentRange },
      body: body ?? undefined,
    });
  } catch (err) {
    // TypeError = CORS block OR network drop. The caller decides which one it is.
    if (err instanceof TypeError) throw new CorsBlockedError(err.message);
    throw err;
  }
  if (res.status === 200 || res.status === 201) {
    const data = await res.json();
    if (!data.id) return { kind: 'fatal', reason: 'YouTube не повернув ID завантаженого відео' };
    return { kind: 'done', videoId: data.id as string };
  }
  if (res.status === 308) {
    const range = res.headers.get('Range');
    // If Google does not expose Range to the browser we can't read it: report "unknown".
    return { kind: 'incomplete', nextOffset: range === null ? null : nextOffsetFromRange(range) };
  }
  if (isRetryableStatus(res.status)) return { kind: 'retryable', reason: `YouTube ${res.status}` };
  if (res.status === 404 || res.status === 410) {
    return { kind: 'fatal', reason: 'Сесія завантаження YouTube закінчилась — почніть заливку цього відео заново' };
  }
  return { kind: 'fatal', reason: `Помилка YouTube при прямому завантаженні (${res.status})` };
}

async function proxyRequest(recordId: number, contentRange: string, body: Blob | null, mime: string): Promise<SessionReply> {
  const token = getStoredToken();
  let res: Response;
  try {
    res = await fetch(`/api/uploads/${recordId}/chunk`, {
      method: 'PUT',
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        'Content-Type': mime,
        'X-Upload-Content-Range': contentRange,
      },
      body: body ?? new Blob([]),
    });
  } catch (err) {
    return { kind: 'retryable', reason: err instanceof Error ? err.message : 'мережа недоступна' };
  }
  if (res.ok) {
    const data = await res.json();
    if (data.status === 'completed' && data.video_id) return { kind: 'done', videoId: data.video_id as string };
    return { kind: 'incomplete', nextOffset: nextOffsetFromRange(data.range ?? null) };
  }
  let detail = `Помилка завантаження чанку (${res.status})`;
  try {
    const j = await res.json();
    if (typeof j.detail === 'string') detail = j.detail;
  } catch {
    // ignore
  }
  // 502 = our server could not reach YouTube (or YouTube 5xx) -> worth retrying
  if (res.status === 502 || isRetryableStatus(res.status)) return { kind: 'retryable', reason: detail };
  return { kind: 'fatal', reason: detail };
}

export async function uploadVideoResumable(params: {
  recordId: number;
  uploadUrl: string;
  file: File;
  onProgress: (percent: number, mode: TransportMode) => void;
  onRetry?: (attempt: number, maxAttempts: number, waitSeconds: number) => void;
}): Promise<string> {
  const { recordId, uploadUrl, file, onProgress, onRetry } = params;
  const total = file.size;
  const mime = file.type || 'video/mp4';
  let mode: TransportMode = 'direct';
  let offset = 0;
  let attempts = 0;

  const send = (contentRange: string, body: Blob | null): Promise<SessionReply> =>
    mode === 'direct'
      ? directRequest(uploadUrl, contentRange, body, mime)
      : proxyRequest(recordId, contentRange, body, mime);

  /** Ask the session how many bytes it really has ("Content-Range: bytes * /total"). */
  const queryStatus = async (): Promise<SessionReply> => {
    try {
      return await send(`bytes */${total}`, null);
    } catch (err) {
      return { kind: 'retryable', reason: err instanceof Error ? err.message : String(err) };
    }
  };

  while (offset < total) {
    const end = Math.min(offset + CHUNK_SIZE, total);
    let reply: SessionReply;
    try {
      reply = await send(`bytes ${offset}-${end - 1}/${total}`, file.slice(offset, end));
    } catch (err) {
      if (err instanceof CorsBlockedError && mode === 'direct' && offset === 0 && attempts === 0) {
        // Very first direct PUT failed at the network level: almost certainly CORS
        // (e.g. 'installed' OAuth client without Authorized JS origins). Switch to the server proxy.
        mode = 'proxy';
        continue;
      }
      reply = { kind: 'retryable', reason: err instanceof Error ? err.message : String(err) };
    }

    if (reply.kind === 'done') {
      onProgress(100, mode);
      return reply.videoId;
    }

    if (reply.kind === 'incomplete') {
      // Trust YouTube's Range (it may have stored LESS than we sent); fall back to `end` only if hidden.
      const next = reply.nextOffset ?? end;
      if (next > offset) attempts = 0; // progress made -> reset retry budget
      offset = next;
      onProgress(Math.min(99, Math.round((offset / total) * 100)), mode);
      continue;
    }

    if (reply.kind === 'fatal') throw new Error(reply.reason);

    // The browser reports a missing file as a network error too; waiting will not bring it back.
    await assertFileReadable(file);

    // Retryable: wait with exponential backoff, then ask YouTube where to resume from.
    attempts += 1;
    if (attempts > MAX_RETRIES) {
      throw new Error(`Завантаження перервано після ${MAX_RETRIES} спроб: ${reply.reason}`);
    }
    const waitSec = Math.min(2 ** attempts, MAX_BACKOFF_SECONDS);
    onRetry?.(attempts, MAX_RETRIES, waitSec);
    await sleep(waitSec * 1000);

    const status = await queryStatus();
    if (status.kind === 'done') {
      onProgress(100, mode);
      return status.videoId;
    }
    if (status.kind === 'incomplete' && status.nextOffset !== null) {
      offset = status.nextOffset;
    }
    if (status.kind === 'fatal') throw new Error(status.reason);
    // retryable / unknown offset: loop and resend the same chunk
  }

  // All bytes sent but no final 200/201 seen: ask once more for the result.
  const final = await queryStatus();
  if (final.kind === 'done') return final.videoId;
  throw new Error('Завантаження завершилось без отримання ID відео');
}
