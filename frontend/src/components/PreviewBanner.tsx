import React, { useEffect, useState } from 'react';
import { Eye, LogOut } from 'lucide-react';
import { getTokenState, setTokenState } from '../lib/preview/fakeBackend';
import { TOKEN_STATES, type TokenState } from '../lib/preview/demoData';
import { exitPreview, PREVIEW_CHANGED_EVENT } from '../lib/preview/mode';

/** Top strip in preview mode: what this mode is, the LMS token state switcher, and the way out. */
export const PreviewBanner: React.FC = () => {
  const [token, setToken] = useState<TokenState>(getTokenState());

  useEffect(() => {
    const sync = () => setToken(getTokenState());
    window.addEventListener(PREVIEW_CHANGED_EVENT, sync);
    return () => window.removeEventListener(PREVIEW_CHANGED_EVENT, sync);
  }, []);

  return (
    <div
      role="region"
      aria-label="Режим перегляду"
      className="border-b border-amber-500/40 bg-amber-500/10 px-4 py-2 text-xs text-amber-100 sm:px-6"
    >
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center gap-x-4 gap-y-2">
        <span className="inline-flex items-center gap-1.5 font-semibold text-amber-300">
          <Eye className="h-4 w-4" />
          Режим перегляду
        </span>
        <span className="text-amber-100/80">
          Дані вигадані, нічого не зберігається і не завантажується. Після оновлення сторінки все почнеться спочатку.
        </span>
        <label className="ml-auto inline-flex items-center gap-2">
          <span>Стан токена LMS:</span>
          <select
            value={token}
            onChange={(e) => setTokenState(e.target.value as TokenState)}
            className="rounded-lg border border-amber-500/40 bg-slate-950 px-2 py-1 text-xs text-white"
          >
            {TOKEN_STATES.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={exitPreview}
          className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 px-2.5 py-1 font-semibold text-amber-200 hover:bg-amber-500/20"
        >
          <LogOut className="h-3.5 w-3.5" />
          Вийти з перегляду
        </button>
      </div>
    </div>
  );
};
