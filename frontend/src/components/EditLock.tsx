import React from 'react';
import { Pencil } from 'lucide-react';

/** Read-only settings controls until «Змінити» (see lib/editLocks.ts) */
export const LockedFieldset: React.FC<{ locked: boolean; className?: string; children: React.ReactNode }> = ({
  locked,
  className = '',
  children,
}) => (
  <fieldset disabled={locked} className={`min-w-0 border-0 p-0 ${className}`}>
    {children}
  </fieldset>
);

/** «Змінити» when locked, «Скасувати» when editing */
export const EditLockButton: React.FC<{
  editing: boolean;
  onEdit: () => void;
  onCancel: () => void;
  /** What is being edited, for screen readers: «Змінити: Ім'я» */
  label: string;
  editText?: string;
}> = ({ editing, onEdit, onCancel, label, editText = 'Змінити' }) =>
  editing ? (
    <button
      type="button"
      onClick={onCancel}
      className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800"
    >
      Скасувати
    </button>
  ) : (
    <button
      type="button"
      onClick={onEdit}
      aria-label={`${editText}: ${label}`}
      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
    >
      <Pencil className="h-3.5 w-3.5 text-slate-400" />
      {editText}
    </button>
  );
