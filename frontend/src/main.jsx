import React from 'react';
import ReactDOM from 'react-dom/client';
import ArenaApp from './app/ArenaApp';
import QuizPlayer from './shared/players/QuizPlayer';
import SlideViewer from './shared/players/SlideViewer';
import WhiteboardPlayer from './shared/players/WhiteboardPlayer';
import WhiteboardViewer from './shared/players/WhiteboardViewer';

// --- 1. L'ARÈNE (SPA) : Gère le Hub, le Classeur, etc. ---
const arenaRoot = document.getElementById('arena-root');
if (arenaRoot) {
  ReactDOM.createRoot(arenaRoot).render(
    <React.StrictMode>
      <ArenaApp />
    </React.StrictMode>
  );
}

// --- 2. Les Îlots indépendants (pour l'instant) ---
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
  ReactDOM.createRoot(whiteboardRoot).render(<WhiteboardPlayer />);
}

const whiteboardViewerRoot = document.getElementById('react-whiteboard-viewer-root');
if (whiteboardViewerRoot) {
  ReactDOM.createRoot(whiteboardViewerRoot).render(
    <React.StrictMode><WhiteboardViewer /></React.StrictMode>
  );
}