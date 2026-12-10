import React, { useEffect, useRef, useState } from 'react';
import { HeaderBar, type NavTabKey } from './components/HeaderBar';
import { LmsTokenImportDialog } from './components/LmsTokenImportDialog';
import { apiFetch, getStoredToken, setStoredToken } from './lib/api';
import {
  clearPendingLmsToken,
  CONNECT_LMS_EVENT,
  consumeLmsTokenFromHash,
  isSendPulseOrigin,
  LMS_TOKEN_ACK,
  LMS_TOKEN_MESSAGE,
  looksLikeJwt,
  openSendPulseForToken,
  popPendingLmsToken,
  stashPendingLmsToken,
  VIDEOITK_WINDOW_NAME,
} from './lib/lmsBookmarklet';
import type { CalendarStatus, LmsHealth, UserProfile, YoutubeStatus } from './lib/types';
import { AuthPage } from './pages/AuthPage';
import { HistoryPage } from './pages/HistoryPage';
import { SchedulePage } from './pages/SchedulePage';
import { SettingsPage } from './pages/SettingsPage';
import { StatsPage } from './pages/StatsPage';
import { ThumbnailsPage } from './pages/ThumbnailsPage';
import { UploadPage } from './pages/UploadPage';

export const App: React.FC = () => {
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
  }, []);

  // The token bookmarklet on SendPulse hands the token back to this tab (it opened SendPulse):
  // accept it only from a SendPulse page, confirm receipt so that tab can close itself.
  useEffect(() => {
    window.name = VIDEOITK_WINDOW_NAME; // a fallback window.open(..., 'videoitk') lands here, not in a new tab
    const onMessage = (ev: MessageEvent) => {
      if (!isSendPulseOrigin(ev.origin)) return;
      const data = ev.data as { type?: string; token?: unknown } | null;
      if (!data || data.type !== LMS_TOKEN_MESSAGE || typeof data.token !== 'string') return;
      const tok = data.token.trim();
      if (!looksLikeJwt(tok)) return;
      (ev.source as Window | null)?.postMessage({ type: LMS_TOKEN_ACK }, ev.origin);
      stashPendingLmsToken(tok); // survives the login screen if the teacher isn't signed in yet
      setImportedLmsToken(tok);
      window.focus();
    };
    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, []);

  // The bookmark clicked on VideoITK itself: open the school's SendPulse page for a fresh token
  const tokenPageUrl = useRef('https://login.sendpulse.com/');
  useEffect(() => {
    if (user?.lms_token_page_url) tokenPageUrl.current = user.lms_token_page_url;
  }, [user?.lms_token_page_url]);
  useEffect(() => {
    const onConnect = () => {
      if (!openSendPulseForToken(tokenPageUrl.current)) {
        window.alert('Браузер заблокував нову вкладку. Дозвольте спливаючі вікна для VideoITK і натисніть ще раз.');
      }
    };
    window.addEventListener(CONNECT_LMS_EVENT, onConnect);
    return () => window.removeEventListener(CONNECT_LMS_EVENT, onConnect);
  }, []);

  useEffect(() => {
    if (user && !importedLmsToken) {
      const pending = popPendingLmsToken();
      if (pending) setImportedLmsToken(pending);
    }
  }, [user, importedLmsToken]);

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
