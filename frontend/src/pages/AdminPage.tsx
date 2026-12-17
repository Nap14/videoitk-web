import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, BarChart3, Image as ImageIcon, School, ShieldCheck, ToggleRight, UserPlus } from 'lucide-react';
import { CoversCard } from '../components/CoversCard';
import { FeatureAccessCard } from '../components/FeatureAccessCard';
import { InvitesCard } from '../components/InvitesCard';
import { ProblemsCard, type ProblemsResponse } from '../components/ProblemsCard';
import { SchoolSettingsCard } from '../components/SchoolSettingsCard';
import { apiFetch } from '../lib/api';
import type { CalendarStatus, LmsHealth, UserProfile } from '../lib/types';
import { StatsPage } from './StatsPage';

type Section = 'access' | 'problems' | 'stats' | 'invites' | 'covers' | 'school';

const SECTIONS: { id: Section; label: string; icon: React.ReactNode; superadminOnly?: boolean }[] = [
  { id: 'access', label: 'Доступи', icon: <ToggleRight className="h-4 w-4" />, superadminOnly: true },
  { id: 'problems', label: 'Помилки', icon: <AlertTriangle className="h-4 w-4" />, superadminOnly: true },
  { id: 'stats', label: 'Статистика', icon: <BarChart3 className="h-4 w-4" />, superadminOnly: true },
  { id: 'invites', label: 'Запрошення', icon: <UserPlus className="h-4 w-4" /> },
  { id: 'covers', label: 'Обкладинки', icon: <ImageIcon className="h-4 w-4" /> },
  { id: 'school', label: 'Школа', icon: <School className="h-4 w-4" /> },
];

interface Props {
  user: UserProfile;
  onUserUpdated: (user: UserProfile) => void;
  onCalendarUpdated: (cal: CalendarStatus) => void;
  onLmsHealthUpdated: (health: LmsHealth, newSchoolId?: string) => void;
}

/** «Керування»: invites, covers and school settings for every admin; features per account, upload problems and usage for the superadmin. */
export const AdminPage: React.FC<Props> = ({ user, onUserUpdated, onCalendarUpdated, onLmsHealthUpdated }) => {
  const sections = SECTIONS.filter((s) => user.is_superadmin || !s.superadminOnly);
  const [section, setSection] = useState<Section>(sections[0].id);
  const [problems, setProblems] = useState<ProblemsResponse | null>(null);
  const [problemsError, setProblemsError] = useState('');
  const isSuperadmin = user.is_superadmin;

  const loadProblems = useCallback(async () => {
    setProblemsError('');
    try {
      setProblems(await apiFetch<ProblemsResponse>('/api/admin/problems'));
    } catch (e) {
      setProblemsError(e instanceof Error ? e.message : 'Не вдалося завантажити список помилок');
    }
  }, []);

  // loaded with the page, not with the section: the tab shows how many there are
  useEffect(() => {
    if (isSuperadmin) void loadProblems();
  }, [isSuperadmin, loadProblems]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-2.5 text-xl font-bold text-white">
          <ShieldCheck className="h-6 w-6 text-indigo-400" />
          Керування
        </h1>
        <div role="tablist" aria-label="Розділи керування" className="flex flex-wrap gap-1 rounded-xl border border-slate-800 bg-slate-900/70 p-1">
          {sections.map((s) => (
            <button
              key={s.id}
              type="button"
              role="tab"
              aria-selected={section === s.id}
              onClick={() => setSection(s.id)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                section === s.id ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:bg-slate-800 hover:text-slate-200'
              }`}
            >
              {s.icon}
              {s.label}
              {s.id === 'problems' && !!problems?.problems.length && (
                <span className="rounded-full bg-rose-600 px-1.5 text-[11px] font-bold tabular-nums text-white">
                  {problems.problems.length}
                </span>
              )}
            </button>
          ))}
        </div>
      </div>

      {section === 'access' && <FeatureAccessCard />}
      {section === 'problems' && <ProblemsCard data={problems} error={problemsError} onReload={loadProblems} />}
      {section === 'stats' && <StatsPage />}
      {section === 'invites' && (
        <div className="max-w-3xl">
          <InvitesCard isSuperadmin={user.is_superadmin} />
        </div>
      )}
      {section === 'covers' && <CoversCard />}
      {section === 'school' && (
        <div className="max-w-3xl">
          <SchoolSettingsCard
            user={user}
            onUserUpdated={onUserUpdated}
            onCalendarUpdated={onCalendarUpdated}
            onLmsHealthUpdated={onLmsHealthUpdated}
          />
        </div>
      )}
    </div>
  );
};
