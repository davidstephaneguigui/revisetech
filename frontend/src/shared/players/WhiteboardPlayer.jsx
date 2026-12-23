import { Tldraw } from 'tldraw';
import 'tldraw/tldraw.css';

/** Free tldraw whiteboard for a whiteboard activity. */
export default function WhiteboardPlayer() {
  return (
    <div
      className="card shadow-sm border-0"
      style={{
        borderRadius: '12px',
        overflow: 'hidden',
        width: '100%',
        height: '70vh',
        minHeight: '360px',
        maxHeight: 'calc(100vh - 190px)',
      }}
    >
      <div
        style={{
          height: '100%',
          width: '100%',
          maxHeight: 'calc(100dvh - 190px)',
        }}
      >
        <Tldraw />
      </div>
    </div>
  );
}