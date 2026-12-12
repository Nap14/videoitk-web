import { useCallback, useState } from 'react';

/**
 * Settings fields are read-only until the teacher presses «Змінити»: a stray click or paste must not
 * change a token, a calendar or a school-wide value. Wrap the controls in <LockedFieldset>.
 */
export function useEditLocks() {
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const isOn = useCallback((key: string) => Boolean(open[key]), [open]);
  const unlock = useCallback((key: string) => setOpen((o) => ({ ...o, [key]: true })), []);
  const lock = useCallback((key: string) => setOpen((o) => ({ ...o, [key]: false })), []);
  return { isOn, unlock, lock };
}

/** Shown in place of a saved secret. The server never sends the secret itself, only that it exists */
export const SAVED_SECRET_MASK = '•'.repeat(24);
