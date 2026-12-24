import React from 'react';
import ReactDOM from 'react-dom/client';
import ArenaApp from './app/ArenaApp';
import QuizPlayer from './shared/players/QuizPlayer';
import SlideViewer from './shared/players/SlideViewer';

window.EXCALIDRAW_ASSET_PATH = '/static/vendor/excalidraw/';

// --- 1. THE ARENA (SPA): handles the Hub, the Notebook, etc. ---
const arenaRoot = document.getElementById('arena-root');
if (arenaRoot) {
  ReactDOM.createRoot(arenaRoot).render(
    <React.StrictMode>
      <ArenaApp />
    </React.StrictMode>
  );
}

// --- 2. Standalone islands (for now) ---
const quizRoot = document.getElementById('react-quiz-root');
if (quizRoot) {
  ReactDOM.createRoot(quizRoot).render(
    <React.StrictMode><QuizPlayer /></React.StrictMode>
  );
}

const slideRoot = document.getElementById('react-slide-root');
if (slideRoot) {
  ReactDOM.createRoot(slideRoot).render(
    <React.StrictMode><SlideViewer /></React.StrictMode>
  );
}

const whiteboardRoot = document.getElementById('react-whiteboard-root');
if (whiteboardRoot) {
  import('./shared/players/WhiteboardPlayer').then(({ default: WhiteboardPlayer }) => {
    ReactDOM.createRoot(whiteboardRoot).render(<WhiteboardPlayer />);
  });
}

const whiteboardViewerRoot = document.getElementById('react-whiteboard-viewer-root');
if (whiteboardViewerRoot) {
  import('./shared/players/WhiteboardViewer').then(({ default: WhiteboardViewer }) => {
    ReactDOM.createRoot(whiteboardViewerRoot).render(
      <React.StrictMode><WhiteboardViewer /></React.StrictMode>
    );
  });
}