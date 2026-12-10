import React, { useEffect, useRef, useState } from 'react';
import { Bookmark, ChevronDown, ChevronRight, ExternalLink } from 'lucide-react';
import { buildBookmarkletHref, openSendPulseForToken } from '../lib/lmsBookmarklet';

/**
 * «Отримати токен із SendPulse» button + the draggable "Токен → VideoITK" bookmark and instructions.
 * React 19 refuses `javascript:` URLs in JSX, so the href is set on the DOM node directly.
 */
export const LmsBookmarkletHelp: React.FC<{ defaultOpen?: boolean; tokenPageUrl: string }> = ({
  defaultOpen = false,
  tokenPageUrl,
}) => {
  const [open, setOpen] = useState(defaultOpen);
  const [copied, setCopied] = useState(false);
  const [blocked, setBlocked] = useState(false);
  const linkRef = useRef<HTMLAnchorElement | null>(null);
  const href = buildBookmarkletHref();

  useEffect(() => {
    linkRef.current?.setAttribute('href', href);
  }, [href, open]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(href);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950/60">
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 px-3.5 py-2.5">
        <button
          type="button"
          onClick={() => setBlocked(!openSendPulseForToken(tokenPageUrl))}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500"
        >
          <ExternalLink className="h-3.5 w-3.5" />
          Отримати токен із SendPulse
        </button>
        <span className="text-[11px] text-slate-400">
          відкриється SendPulse: натисніть там закладку «Токен → VideoITK»
        </span>
        {blocked && (
          <span className="w-full text-[11px] text-amber-300">
            Браузер заблокував нову вкладку: дозвольте спливаючі вікна для цього сайту.
          </span>
        )}
      </div>
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-2 px-3.5 py-2.5 text-left text-xs font-semibold text-slate-200 hover:text-white"
      >
        {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
        <Bookmark className="h-3.5 w-3.5 text-amber-400" />
        Оновлювати токен в один клік (закладка)
      </button>

      {open && (
        <div className="space-y-3 px-3.5 pb-3.5 text-xs text-slate-400">
          <ol className="list-decimal space-y-1.5 pl-4 leading-relaxed">
            <li>
              Увімкніть панель закладок (<span className="font-mono text-slate-300">Ctrl/⌘ + Shift + B</span>) і{' '}
              <span className="text-slate-200">перетягніть цю кнопку на неї</span>:
              <div className="mt-2">
                <a
                  ref={linkRef}
                  onClick={(e) => {
                    e.preventDefault();
                    window.alert('Не натискайте тут — перетягніть кнопку на панель закладок браузера.');
                  }}
                  draggable
                  className="inline-flex cursor-grab items-center gap-1.5 rounded-lg border border-amber-500/50 bg-amber-500/15 px-3 py-1.5 font-semibold text-amber-200 hover:bg-amber-500/25 active:cursor-grabbing"
                >
                  <Bookmark className="h-3.5 w-3.5" />
                  Токен → VideoITK
                </a>
              </div>
            </li>
            <li>
              Коли індикатор LMS жовтий чи червоний, натисніть{' '}
              <span className="text-slate-200">«Отримати токен із SendPulse»</span> (або саму закладку тут, у
              VideoITK). Відкриється SendPulse; увійдіть, якщо треба.
            </li>
            <li>
              На сторінці SendPulse натисніть закладку і, якщо треба, відкрийте будь-який курс. Токен сам
              повернеться у цю вкладку VideoITK, а вкладка SendPulse закриється.
            </li>
            <li>Підтвердіть оновлення токена. Сторінка, де ви були, не перезавантажується.</li>
          </ol>
          <p className="text-[11px] text-slate-500">
            Safari або не виходить перетягнути? Створіть будь-яку закладку, відкрийте її редагування й вставте в поле
            адреси код:{' '}
            <button type="button" onClick={handleCopy} className="text-indigo-400 hover:underline">
              {copied ? 'скопійовано ✓' : 'скопіювати код закладки'}
            </button>
            . Токен передається лише у ваш VideoITK і не потрапляє в логи сервера.
          </p>
        </div>
      )}
    </div>
  );
};
