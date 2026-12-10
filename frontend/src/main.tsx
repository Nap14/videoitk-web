import React from 'react';
import ReactDOM from 'react-dom/client';
import { App } from './App';
import { startPreviewIfRequested } from './lib/preview/mode';
import './index.css';

// A preview link (?preview=...) is checked before the first render: in preview mode no request
// may reach the real API, so the fake backend has to be in place before the app starts fetching.
void startPreviewIfRequested().then((preview) => {
  ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
      <App preview={preview} />
    </React.StrictMode>
  );
});
