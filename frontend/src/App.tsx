import React, { useEffect, useState } from 'react';
import { HeaderBar, type NavTabKey } from './components/HeaderBar';
import { LmsTokenImportDialog } from './components/LmsTokenImportDialog';
import { PreviewBanner } from './components/PreviewBanner';
import { apiFetch, getStoredToken, setStoredToken } from './lib/api';
import {
  clearPendingLmsToken,
  consumeLmsTokenFromHash,
  popPendingLmsToken,
  stashPendingLmsToken,
} from './lib/lmsBookmarklet';
import { exitPreview, PREVIEW_CHANGED_EVENT, type PreviewStart } from './lib/preview/mode';
import type { CalendarStatus, LmsHealth, UserProfile, YoutubeStatus } from './lib/types';
import { AuthPage } from './pages/AuthPage';
import { HistoryPage } from './pages/HistoryPage';
import { SchedulePage } from './pages/SchedulePage';
import { SettingsPage } from './pages/SettingsPage';
import { StatsPage } from './pages/StatsPage';
import { ThumbnailsPage } from './pages/ThumbnailsPage';
import { UploadPage } from './pages/UploadPage';

export const App: React.FC<{ preview?: PreviewStart }> = ({ preview = 'off' }) => {
  const inPreview = preview === 'on';
  const [user, setUser] = useState<UserProfile | null>(null);
  const [initializing, setInitializing] = useState(true);
  const [activeTab, setActiveTab] = useState<NavTabKey>(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get('tab') === 'schedule') return 'schedule';
    return params.get('youtube') || params.get('calendar') ? 'settings' : 'upload';
  });
  const [activeTimezone, setActiveTimezone] = useState<string>('Europe/Kyiv');
  // Token delivered by the "Токен → VideoITK" bookmarklet (#lms_token=...), awaiting confirmation
  const [importedLmsToken, setImportedLmsToken] = useState<string | null>(null);

  useEffect(() => {
    // Preview never accepts a real token: drop any #lms_token without keeping it
    if (inPreview) {
      consumeLmsTokenFromHash();
      clearPendingLmsToken();
      return;
    }
    const capture = () => {
      const tok = consumeLmsTokenFromHash();
      if (tok) {
        stashPendingLmsToken(tok); // survives the login screen if the teacher isn't signed in yet
        setImportedLmsToken(tok);
      }
    };
    capture();
    // The bookmarklet reuses an already open VideoITK tab: then only the #hash changes, no reload
    window.addEventListener('hashchange', capture);
    return () => window.removeEventListener('hashchange', capture);
  }, [inPreview]);

  useEffect(() => {
    if (user && !importedLmsToken && !inPreview) {
      const pending = popPendingLmsToken();
      if (pending) setImportedLmsToken(pending);
    }
  }, [user, importedLmsToken, inPreview]);

  // Result of the Google OAuth redirect (?youtube=... or ?calendar=...): tell the user, then clean the URL
  useEffect(() => {
    const url = new URL(window.location.href);
    const yt = url.searchParams.get('youtube');
    const cal = url.searchParams.get('calendar');
    if (!yt && !cal) return;
    url.searchParams.delete('youtube');
    url.searchParams.delete('calendar');
    url.searchParams.delete('tab');
    window.history.replaceState(null, '', url.pathname + url.search + url.hash);
    if (yt === 'scope') {
      window.setTimeout(
        () => window.alert('Ви не надали доступ до YouTube. Підключіть ще раз і залиште галочку доступу до YouTube.'),
        300
      );
    }
    if (cal === 'scope') {
      window.setTimeout(
        () =>
          window.alert('Ви не надали доступ до календаря. Підключіть ще раз і залиште галочку доступу до Google Calendar.'),
        300
      );
    }
    if (yt === 'error') {
      window.setTimeout(() => window.alert('Не вдалося підключити YouTube. Спробуйте ще раз.'), 300);
    }
    if (cal === 'error') {
      window.setTimeout(
        () => window.alert('Не вдалося підключити Google Calendar. Перевірте налаштування OAuth та спробуйте ще раз.'),
        300
      );
    }
  }, []);

  // Preview: the demo user comes from the in-browser fake API; the token switcher refreshes it
  useEffect(() => {
    if (!inPreview) return;
    const load = async () => {
      const res = await apiFetch<{ user: UserProfile }>('/api/auth/me');
      setUser(res.user);
      setActiveTimezone((prev) => prev || res.user.timezone);
    };
    window.addEventListener(PREVIEW_CHANGED_EVENT, load);
    return () => window.removeEventListener(PREVIEW_CHANGED_EVENT, load);
  }, [inPreview]);

  useEffect(() => {
    const tok = getStoredToken();
    if (!tok && !inPreview) {
      setInitializing(false);
      return;
    }
    (async () => {
      try {
        const res = await apiFetch<{ user: UserProfile }>('/api/auth/me');
        setUser(res.user);
        setActiveTimezone(res.user.timezone || 'Europe/Kyiv');
      } catch {
        if (!inPreview) setStoredToken(null);
      } finally {
        setInitializing(false);
      }
    })();
  }, [inPreview]);

  const handleAuthenticated = (u: UserProfile) => {
    setUser(u);
    setActiveTimezone(u.timezone || 'Europe/Kyiv');
  };

  const handleLogout = () => {
    if (inPreview) {
      exitPreview(); // never touches a real session stored in this browser
      return;
    }
    clearPendingLmsToken();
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

  const handleCalendarUpdated = (cal: CalendarStatus) => {
    setUser((prev) => (prev ? { ...prev, calendar: cal } : null));
  };

  if (initializing) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 text-sm text-slate-400">
        Завантаження кабінету викладача...
      </div>
    );
  }

  if (!user) {
    return (
      <AuthPage
        onAuthenticated={handleAuthenticated}
        notice={preview === 'invalid' ? 'Посилання для перегляду недійсне, скасоване або прострочене.' : undefined}
      />
    );
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {inPreview && <PreviewBanner />}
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
        {/* Always mounted, only hidden: leaving the tab must not stop a running upload */}
        <div hidden={activeTab !== 'upload'}>
          <UploadPage
            active={activeTab === 'upload'}
            activeTimezone={activeTimezone}
            onLmsHealthChange={(h) => handleUpdateLmsHealth(h)}
          />
        </div>
        {activeTab === 'schedule' && (
          <SchedulePage
            activeTimezone={activeTimezone}
            calendarStatus={user.calendar}
            onNavigateSettings={() => setActiveTab('settings')}
          />
        )}
        {activeTab === 'thumbnails' && <ThumbnailsPage />}
        {activeTab === 'history' && (
          <HistoryPage onLmsHealthChange={(h) => handleUpdateLmsHealth(h)} />
        )}
        {activeTab === 'settings' && (
          <SettingsPage
            user={user}
            onUserUpdated={setUser}
            onYoutubeUpdated={handleYoutubeUpdated}
            onCalendarUpdated={handleCalendarUpdated}
            onLmsHealthUpdated={(h, sid) => handleUpdateLmsHealth(h, sid)}
          />
        )}
        {activeTab === 'stats' && user.is_superadmin && <StatsPage />}
      </main>

      {importedLmsToken && (
        <LmsTokenImportDialog
          token={importedLmsToken}
          onDone={(health) => {
            clearPendingLmsToken();
            setImportedLmsToken(null);
            if (health) handleUpdateLmsHealth(health);
          }}
        />
      )}
    </div>
  );
};
