import React, { useState } from 'react';
import { Copy, Info } from 'lucide-react';
import { apiFetch } from '../lib/api';
import type { ErrorGuide } from '../lib/types';

interface Help {
  guide: ErrorGuide | null;
  /** Who to write to when the steps don't help */
  contact: string | null;
}

/** An error's text with «Що робити?»: steps to fix it, or who to write to when the error is unknown. */
export const ErrorHelp: React.FC<{ details: string }> = ({ details }) => {
  const [open, setOpen] = useState(false);
  const [help, setHelp] = useState<Help | null>(null);
  const [failed, setFailed] = useState(false);
  const [copied, setCopied] = useState(false);

  const toggle = async () => {
    setOpen(!open);
    if (open || help) return;
    setFailed(false);
    try {
      setHelp(
        await apiFetch<Help>('/api/error-guides/find', {
          method: 'POST',
          body: JSON.stringify({ text: details.slice(0, 2000) }),
        })
      );
    } catch {
      setFailed(true);
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(details);
      setCopied(true);
    } catch {
      setCopied(false); // the text stays visible and can be selected by hand
    }
  };

  const admin = help?.contact ? `адміністратору сайту (${help.contact})` : 'адміністратору сайту';

  return (
    <div className="max-w-md text-[11px]">
      <div className="break-words text-rose-300">{details}</div>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => void toggle()}
        className="mt-1 inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2 py-0.5 font-semibold text-slate-200 hover:border-indigo-500/60"
      >
        <Info className="h-3.5 w-3.5 text-indigo-300" /> Що робити?
      </button>
      {open && (
        <div role="status" className="mt-1.5 space-y-1.5 rounded-xl border border-slate-700 bg-slate-950 p-3 text-slate-200">
          {failed && 'Не вдалося отримати інструкцію. Перевірте інтернет і спробуйте ще раз.'}
          {!failed && !help && 'Шукаю інструкцію…'}
          {help?.guide && (
            <>
              <div className="font-semibold text-white">{help.guide.title}</div>
              <ol className="ml-4 list-decimal space-y-1">
                {help.guide.steps.map((step) => <li key={step}>{step}</li>)}
              </ol>
            </>
          )}
          {help && (
            <div className="text-slate-400">
              {help.guide ? 'Не допомогло? Напишіть ' : 'Для цієї помилки ще немає інструкції. Напишіть '}
              {admin} і додайте текст помилки.{' '}
              <button
                type="button"
                onClick={() => void copy()}
                className="inline-flex items-center gap-1 font-semibold text-indigo-300 hover:underline"
              >
                <Copy className="h-3 w-3" /> {copied ? 'Скопійовано' : 'Скопіювати текст'}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
