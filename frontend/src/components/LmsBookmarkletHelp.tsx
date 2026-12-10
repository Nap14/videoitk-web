import React, { useEffect, useRef, useState } from "react";
import { Bookmark, ChevronDown, ChevronRight } from "lucide-react";
import { buildBookmarkletHref } from "../lib/lmsBookmarklet";
import { isPreviewMode } from "../lib/preview/mode";

/**
 * Draggable "Передати токен у VideoITK" bookmark + short instructions.
 * React 19 refuses `javascript:` URLs in JSX, so the href is set on the DOM node directly.
 * In preview mode the real script is never built or exposed: the button is an inert look-alike.
 */
export const LmsBookmarkletHelp: React.FC<{ defaultOpen?: boolean }> = ({
  defaultOpen = false,
}) => {
  const [open, setOpen] = useState(defaultOpen);
  const [copied, setCopied] = useState(false);
  const linkRef = useRef<HTMLAnchorElement | null>(null);
  const preview = isPreviewMode();
  const href = preview ? null : buildBookmarkletHref();

  useEffect(() => {
    if (href) linkRef.current?.setAttribute("href", href);
  }, [href, open]);

  const handleCopy = async () => {
    if (!href) return;
    try {
      await navigator.clipboard.writeText(href);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950/60">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-2 px-3.5 py-2.5 text-left text-xs font-semibold text-slate-200 hover:text-white"
      >
        {open ? (
          <ChevronDown className="h-3.5 w-3.5" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5" />
        )}
        <Bookmark className="h-3.5 w-3.5 text-amber-400" />
        Оновлювати токен в один клік (закладка)
      </button>

      {open && (
        <div className="space-y-3 px-3.5 pb-3.5 text-xs text-slate-400">
          <ol className="list-decimal space-y-1.5 pl-4 leading-relaxed">
            <li>
              Увімкніть панель закладок (
              <span className="font-mono text-slate-300">
                Ctrl/⌘ + Shift + B
              </span>
              ) і{" "}
              <span className="text-slate-200">
                перетягніть цю кнопку на неї
              </span>
              :
              <div className="mt-2">
                {/* Meant to be dragged to the bookmarks bar, not clicked: the javascript: href is set
                    through the ref because React blocks javascript: URLs in JSX */}
                {/* eslint-disable-next-line jsx-a11y/anchor-is-valid, jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions */}
                <a
                  ref={linkRef}
                  onClick={(e) => {
                    e.preventDefault();
                    if (!preview)
                      window.alert(
                        "Не натискайте тут — перетягніть кнопку на панель закладок браузера.",
                      );
                  }}
                  draggable={!preview}
                  aria-disabled={preview || undefined}
                  className="inline-flex cursor-grab items-center gap-1.5 rounded-lg border border-amber-500/50 bg-amber-500/15 px-3 py-1.5 font-semibold text-amber-200 hover:bg-amber-500/25 active:cursor-grabbing"
                >
                  <Bookmark className="h-3.5 w-3.5" />
                  Токен → VideoITK
                </a>
              </div>
            </li>
            <li>
              Коли індикатор LMS жовтий чи червоний — відкрийте{" "}
              <a
                href="https://login.sendpulse.com/"
                target="_blank"
                rel="noreferrer"
                className="text-indigo-400 hover:underline"
              >
                SendPulse
              </a>{" "}
              (увійдіть, якщо треба) і натисніть закладку.
            </li>
            <li>
              Відкрийте будь-який курс або урок — у правому нижньому куті
              з&apos;явиться кнопка{" "}
              <span className="text-slate-200">«Передати у VideoITK»</span>.
            </li>
            <li>VideoITK відкриється сам — підтвердіть оновлення токена.</li>
          </ol>
          {preview ? (
            <p className="text-[11px] text-amber-300/80">
              У режимі перегляду закладка лише показана: справжнього коду в ній
              немає, перетягнути чи скопіювати її не можна.
            </p>
          ) : (
            <p className="text-[11px] text-slate-500">
              Safari або не виходить перетягнути? Створіть будь-яку закладку,
              відкрийте її редагування й вставте в поле адреси код:{" "}
              <button
                type="button"
                onClick={handleCopy}
                className="text-indigo-400 hover:underline"
              >
                {copied ? "скопійовано ✓" : "скопіювати код закладки"}
              </button>
              . Токен передається лише у ваш VideoITK і не потрапляє в логи
              сервера.
            </p>
          )}
        </div>
      )}
    </div>
  );
};
