import React, { useState } from 'react';
import { KeyRound } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { jwtExpiry, looksLikeJwt } from '../lib/lmsBookmarklet';
import type { LmsHealth } from '../lib/types';

/**
 * Shown when VideoITK was opened by the bookmarklet with a token from SendPulse.
 * Asks for one confirmation click, so a foreign link with someone else's token can't silently
 * replace the teacher's LMS token.
 */
export const LmsTokenImportDialog: React.FC<{
  token: string;
  onDone: (health: LmsHealth | null) => void;
}> = ({ token, onDone }) => {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const valid = looksLikeJwt(token);
  const exp = valid ? jwtExpiry(token) : null;
  // Checked once, when the dialog opens: render must not read the clock
  const [openedAt] = useState(() => Date.now());
  const expired = exp !== null && exp.getTime() <= openedAt;

  const handleSave = async () => {
    setSaving(true);
    setError('');
    try {
      const health = await apiFetch<LmsHealth>('/api/lms/token', {
        method: 'PUT',
        body: JSON.stringify({ lms_token: token, verify_online: true }),
      });
      onDone(health);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не вдалося зберегти токен');
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-2xl">
        <div className="mb-3 flex items-center gap-2.5">
          <KeyRound className="h-5 w-5 text-amber-400" />
          <h3 className="text-lg font-bold text-white">Токен із SendPulse</h3>
        </div>

        {!valid ? (
          <p className="text-sm text-rose-300">
            Отримане значення не схоже на токен SendPulse. Відкрийте SendPulse, переконайтеся, що ви увійшли, і
            натисніть закладку ще раз.
          </p>
        ) : expired ? (
          <p className="text-sm text-rose-300">
            Цей токен уже прострочений. Оновіть сторінку SendPulse (або увійдіть заново) і натисніть закладку ще раз.
          </p>
        ) : (
          <p className="text-sm text-slate-300">
            Оновити ваш токен SendPulse LMS у VideoITK?
            {exp && (
              <>
                {' '}
                Він дійсний до{' '}
                <span className="font-semibold text-white">
                  {exp.toLocaleString('uk-UA', { dateStyle: 'short', timeStyle: 'short' })}
                </span>
                .
              </>
            )}
          </p>
        )}

        {error && (
          <div className="mt-3 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
            {error}
          </div>
        )}

        <div className="mt-5 flex justify-end gap-2.5">
          <button
            type="button"
            onClick={() => onDone(null)}
            className="rounded-xl border border-slate-700 px-4 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
          >
            {valid && !expired ? 'Скасувати' : 'Закрити'}
          </button>
          {valid && !expired && (
            <button
              type="button"
              // eslint-disable-next-line jsx-a11y/no-autofocus -- a dialog moves focus to its main action
              autoFocus
              disabled={saving}
              onClick={handleSave}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {saving ? 'Перевірка...' : 'Оновити токен'}
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
