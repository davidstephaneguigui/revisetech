import { useState } from 'react';
import { Tldraw } from 'tldraw';
import 'tldraw/tldraw.css';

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

/** Read-only tldraw viewer for a submitted whiteboard. */
export default function WhiteboardViewer() {
  const [snapshot] = useState(readSnapshot);

  const handleMount = (editor) => {
    if (snapshot) {
      editor.loadSnapshot(snapshot);
    }
    editor.updateInstanceState({ isReadonly: true });
  };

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
        <Tldraw onMount={handleMount} />
      </div>
    </div>
  );
}