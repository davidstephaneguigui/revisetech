import { useState } from 'react';
import { Excalidraw } from '@excalidraw/excalidraw';
import '@excalidraw/excalidraw/index.css';

function readSnapshot() {
  const script = document.getElementById('whiteboard-snapshot-data');
  if (!script) {
    return null;
  }
  try {
    return JSON.parse(script.textContent);
  } catch {
    return null;
  }
}

/** Read-only Excalidraw viewer for a submitted whiteboard. */
export default function WhiteboardViewer() {
  const [snapshot] = useState(readSnapshot);
  const initialData = snapshot?.elements
    ? {
        elements: snapshot.elements,
        appState: snapshot.appState ?? {},
        files: snapshot.files ?? {},
      }
    : null;

  return (
    <div
      className="card shadow-sm border-0"
      style={{
        borderRadius: '12px',
        overflow: 'hidden',
        width: '100%',
        height: '70vh',
        minHeight: '360px',
        maxHeight: 'calc(100vh - 220px)',
      }}
    >
      <div style={{ height: '100%', width: '100%' }}>
        <Excalidraw
          initialData={initialData}
          viewModeEnabled
          langCode="fr-FR"
        />
      </div>
    </div>
  );
}