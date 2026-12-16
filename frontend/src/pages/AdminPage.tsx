import React, { useState } from 'react';
import { BarChart3, Image as ImageIcon, School, ShieldCheck, ToggleRight, UserPlus } from 'lucide-react';
import { CoversCard } from '../components/CoversCard';
import { FeatureAccessCard } from '../components/FeatureAccessCard';
import { InvitesCard } from '../components/InvitesCard';
import { SchoolSettingsCard } from '../components/SchoolSettingsCard';
import type { CalendarStatus, LmsHealth, UserProfile } from '../lib/types';
import { StatsPage } from './StatsPage';

type Section = 'access' | 'stats' | 'invites' | 'covers' | 'school';

const SECTIONS: { id: Section; label: string; icon: React.ReactNode; superadminOnly?: boolean }[] = [
  { id: 'access', label: 'Доступи', icon: <ToggleRight className="h-4 w-4" />, superadminOnly: true },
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

/** «Керування»: invites, covers and school settings for every admin; features per account and usage for the superadmin. */
export const AdminPage: React.FC<Props> = ({ user, onUserUpdated, onCalendarUpdated, onLmsHealthUpdated }) => {
  const sections = SECTIONS.filter((s) => user.is_superadmin || !s.superadminOnly);
  const [section, setSection] = useState<Section>(sections[0].id);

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
            </button>
          ))}
        </div>
      </div>

      {section === 'access' && <FeatureAccessCard />}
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
