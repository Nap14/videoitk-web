import React, { useEffect, useState } from 'react';
import {
  Calendar,
  History,
  Image as ImageIcon,
  Rocket,
  Settings as SettingsIcon,
} from 'lucide-react';
import { HeaderBar } from './components/HeaderBar';
import { apiFetch, getStoredToken, setStoredToken } from './lib/api';
import type { LmsHealth, UserProfile, YoutubeStatus } from './lib/types';
import { AuthPage } from './pages/AuthPage';
import { HistoryPage } from './pages/HistoryPage';
import { SchedulePage } from './pages/SchedulePage';
import { SettingsPage } from './pages/SettingsPage';
import { ThumbnailsPage } from './pages/ThumbnailsPage';
import { UploadPage } from './pages/UploadPage';

type TabKey = 'upload' | 'schedule' | 'thumbnails' | 'history' | 'settings';

export const App: React.FC = () => {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [initializing, setInitializing] = useState(true);
  const [activeTab, setActiveTab] = useState<TabKey>(() => {
    const params = new URLSearchParams(window.location.search);
    return params.get('youtube') === 'connected' ? 'settings' : 'upload';
  });
  const [activeTimezone, setActiveTimezone] = useState<string>('Europe/Kyiv');

  useEffect(() => {
    const tok = getStoredToken();
    if (!tok) {
      setInitializing(false);
      return;
    }
    (async () => {
      try {
        const res = await apiFetch<{ user: UserProfile }>('/api/auth/me');
        setUser(res.user);
        setActiveTimezone(res.user.timezone || 'Europe/Kyiv');
      } catch {
        setStoredToken(null);
      } finally {
        setInitializing(false);
      }
    })();
  }, []);

  const handleAuthenticated = (u: UserProfile) => {
    setUser(u);
    setActiveTimezone(u.timezone || 'Europe/Kyiv');
  };

  const handleLogout = () => {
    setStoredToken(null);
    setUser(null);
  };

  const handleChangeTimezone = async (tz: string, saveToProfile: boolean) => {
    setActiveTimezone(tz);
    if (saveToProfile && user) {
      const res = await apiFetch<{ user: UserProfile }>('/api/auth/profile', {
        method: 'PATCH',
        body: JSON.stringify({ timezone: tz }),
      });
      setUser(res.user);
    }
  };

  const handleUpdateLmsHealth = (health: LmsHealth, newSchoolId?: string) => {
    setUser((prev) =>
      prev
        ? {
            ...prev,
            lms_health: health,
            lms_school_id: newSchoolId !== undefined ? newSchoolId : prev.lms_school_id,
          }
        : null
    );
  };

  const handleYoutubeUpdated = (yt: YoutubeStatus) => {
    setUser((prev) => (prev ? { ...prev, youtube: yt } : null));
  };

  if (initializing) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 text-sm text-slate-400">
        Завантаження кабінету викладача...
      </div>
    );
  }

  if (!user) {
    return <AuthPage onAuthenticated={handleAuthenticated} />;
  }

  const navItems: { id: TabKey; label: string; icon: React.ReactNode }[] = [
    { id: 'upload', label: 'Завантаження', icon: <Rocket className="h-4 w-4" /> },
    { id: 'schedule', label: 'Мій розклад', icon: <Calendar className="h-4 w-4" /> },
    { id: 'thumbnails', label: 'Мої обкладинки', icon: <ImageIcon className="h-4 w-4" /> },
    { id: 'history', label: 'Історія та звіти', icon: <History className="h-4 w-4" /> },
    { id: 'settings', label: 'Налаштування', icon: <SettingsIcon className="h-4 w-4" /> },
  ];

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <HeaderBar
        user={user}
        activeTimezone={activeTimezone}
        onChangeActiveTimezone={handleChangeTimezone}
        onUpdateLmsHealth={handleUpdateLmsHealth}
        onNavigateTab={setActiveTab}
        onLogout={handleLogout}
      />

      <div className="mx-auto flex max-w-[1600px] flex-col md:flex-row">
        {/* Sticky Left Sidebar (Desktop) */}
        <aside className="hidden md:flex md:w-60 md:shrink-0 md:flex-col md:sticky md:top-14 md:h-[calc(100vh-3.5rem)] border-r border-slate-800/80 bg-slate-950/60 p-4">
          <nav className="space-y-1.5">
            {navItems.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveTab(item.id)}
                className={`flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition ${
                  activeTab === item.id
                    ? 'bg-indigo-600 text-white shadow-lg shadow-indigo-600/20'
                    : 'text-slate-400 hover:bg-slate-900 hover:text-slate-100'
                }`}
              >
                {item.icon}
                {item.label}
              </button>
            ))}
          </nav>
        </aside>

        {/* Mobile Sticky Sub-navigation */}
        <div className="border-b border-slate-800/80 bg-slate-950/90 px-4 py-2 md:hidden">
          <nav className="flex gap-1.5 overflow-x-auto pb-1">
            {navItems.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveTab(item.id)}
                className={`inline-flex shrink-0 items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
                  activeTab === item.id
                    ? 'bg-indigo-600 text-white shadow'
                    : 'bg-slate-900 text-slate-400 hover:text-slate-100'
                }`}
              >
                {item.icon}
                {item.label}
              </button>
            ))}
          </nav>
        </div>

        {/* Main Page Content */}
        <main className="min-w-0 flex-1 px-4 py-6 sm:px-8">
          {activeTab === 'upload' && (
            <UploadPage
              activeTimezone={activeTimezone}
              onLmsHealthChange={(h) => handleUpdateLmsHealth(h)}
            />
          )}
          {activeTab === 'schedule' && <SchedulePage />}
          {activeTab === 'thumbnails' && <ThumbnailsPage />}
          {activeTab === 'history' && (
            <HistoryPage onLmsHealthChange={(h) => handleUpdateLmsHealth(h)} />
          )}
          {activeTab === 'settings' && (
            <SettingsPage
              user={user}
              onUserUpdated={setUser}
              onYoutubeUpdated={handleYoutubeUpdated}
            />
          )}
        </main>
      </div>
    </div>
  );
};
