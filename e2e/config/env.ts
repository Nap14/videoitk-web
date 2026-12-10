import { existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

// Credentials come from e2e/.env (git-ignored), never from the repo. Template: e2e/.env.example.
const ENV_FILE = join(dirname(fileURLToPath(import.meta.url)), '..', '.env');
if (existsSync(ENV_FILE)) process.loadEnvFile(ENV_FILE);

function required(name: string): string {
  const v = process.env[name]?.trim();
  if (!v) throw new Error(`Немає ${name} у e2e/.env (скопіюйте e2e/.env.example і заповніть).`);
  return v;
}

export const PORT = Number(process.env.E2E_PORT || 8799);
export const BASE_URL = `http://127.0.0.1:${PORT}`;
export const TIMEZONE = 'Europe/Kyiv';

/** The only seeded account (start-backend.sh creates it): issues invites for per-test teachers. */
export const SEED_SUPERADMIN = {
  email: required('E2E_SUPERADMIN_EMAIL'),
  name: process.env.E2E_SUPERADMIN_NAME?.trim() || 'E2E Суперадмін',
  password: required('E2E_SUPERADMIN_PASSWORD'),
};

/** Password of every teacher a test registers. */
export const TEACHER_PASSWORD = required('E2E_TEACHER_PASSWORD');
