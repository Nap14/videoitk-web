import type { TestInfo } from '@playwright/test';
import { TEACHER_PASSWORD } from '../config/env';

/** Unique per test run, worker and call. Courses/slots belong to the per-test teacher, so they need no suffix. */
export function uniqueSuffix(info: TestInfo): string {
  return `${info.workerIndex}${info.repeatEachIndex}${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
}

export function newTeacher(info: TestInfo) {
  const s = uniqueSuffix(info);
  return { email: `teacher-${s}@videoitk.test`, name: `Викладач ${s}`, password: TEACHER_PASSWORD };
}
