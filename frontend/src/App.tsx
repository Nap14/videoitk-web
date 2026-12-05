import React, { useEffect, useState } from 'react';
import { HeaderBar, type NavTabKey } from './components/HeaderBar';
import { apiFetch, getStoredToken, setStoredToken } from './lib/api';
import type { LmsHealth, UserProfile, YoutubeStatus } from './lib/types';
import { AuthPage } from './pages/AuthPage';
import { HistoryPage } from './pages/HistoryPage';
import { SchedulePage } from './pages/SchedulePage';
import { SettingsPage } from './pages/SettingsPage';
import { ThumbnailsPage } from './pages/ThumbnailsPage';
import { UploadPage } from './pages/UploadPage';

export const App: React.FC = () => {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [initializing, setInitializing] = useState(true);
  const [activeTab, setActiveTab] = useState<NavTabKey>(() => {
    const params = new URLSearchParams(window.location.search);
    return params.get('youtube') ? 'settings' : 'upload';
  });
  const [activeTimezone, setActiveTimezone] = useState<string>('Europe/Kyiv');

  // Result of the Google OAuth redirect (?youtube=connected|error): tell the user, then clean the URL
  useEffect(() => {
    const url = new URL(window.location.href);
    const yt = url.searchParams.get('youtube');
    if (!yt) return;
    url.searchParams.delete('youtube');
    window.history.replaceState(null, '', url.pathname + url.search + url.hash);
    if (yt === 'error') {
      window.setTimeout(() => window.alert('Не вдалося підключити YouTube. Спробуйте ще раз.'), 300);
    }
  }, []);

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

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <HeaderBar
        user={user}
        activeTab={activeTab}
        activeTimezone={activeTimezone}
        onChangeActiveTimezone={handleChangeTimezone}
        onUpdateLmsHealth={handleUpdateLmsHealth}
        onNavigateTab={setActiveTab}
        onLogout={handleLogout}
      />

      <main className="mx-auto max-w-[1600px] px-4 py-6 sm:px-6">
        {activeTab === 'upload' && (
          <UploadPage
            activeTimezone={activeTimezone}
            onLmsHealthChange={(h) => handleUpdateLmsHealth(h)}
          />
        )}
        {activeTab === 'schedule' && <SchedulePage activeTimezone={activeTimezone} />}
        {activeTab === 'thumbnails' && <ThumbnailsPage />}
        {activeTab === 'history' && (
          <HistoryPage onLmsHealthChange={(h) => handleUpdateLmsHealth(h)} />
        )}
        {activeTab === 'settings' && (
          <SettingsPage
            user={user}
            onUserUpdated={setUser}
            onYoutubeUpdated={handleYoutubeUpdated}
            onLmsHealthUpdated={(h, sid) => handleUpdateLmsHealth(h, sid)}
          />
        )}
      </main>
    </div>
  );
};
