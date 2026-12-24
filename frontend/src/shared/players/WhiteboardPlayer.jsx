import { useEffect, useRef, useState } from 'react';
import { Excalidraw, serializeAsJSON } from '@excalidraw/excalidraw';
import '@excalidraw/excalidraw/index.css';

function getCookie(name) {
  let cookieValue = null;
  if (document.cookie && document.cookie !== '') {
    const cookies = document.cookie.split(';');
    for (let i = 0; i < cookies.length; i += 1) {
      const cookie = cookies[i].trim();
      if (cookie.substring(0, name.length + 1) === `${name}=`) {
        cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
        break;
      }
    }
  }
  return cookieValue;
}

/** Editable Excalidraw whiteboard with snapshot loading and submission. */
export default function WhiteboardPlayer() {
  const excalidrawRef = useRef(null);
  const [activityId, setActivityId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [initialSnapshot, setInitialSnapshot] = useState(null);
  const [editorReady, setEditorReady] = useState(false);
  const [saving, setSaving] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    const root = document.getElementById('react-whiteboard-root');
    const id = root?.dataset.activityId;

    if (!id) {
      setError('Tableau introuvable.');
      setLoading(false);
      return undefined;
    }

    setActivityId(id);
    const controller = new AbortController();

    fetch(`/eleve/api/whiteboard/${id}/`, {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        return response.json();
      })
      .then((data) => {
        setInitialSnapshot(data.snapshot);
        setSubmitted(Boolean(data.submitted));
        setLoading(false);
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Impossible de charger le tableau.');
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, []);

  const initialData = initialSnapshot?.elements
    ? {
        elements: initialSnapshot.elements,
        appState: initialSnapshot.appState ?? {},
        files: initialSnapshot.files ?? {},
      }
    : { scrollToContent: true };

  const handleSubmit = async () => {
    const api = excalidrawRef.current;
    if (!api || !activityId || saving) {
      return;
    }

    setSaving(true);
    setMessage('');
    setError('');

    try {
      const response = await fetch(
        `/eleve/api/whiteboard/${activityId}/submit/`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken'),
          },
          body: JSON.stringify({
            snapshot: JSON.parse(
              serializeAsJSON(
                api.getSceneElements(),
                api.getAppState(),
                api.getFiles(),
                'local',
              ),
            ),
          }),
        },
      );
      const data = await response.json();

      if (!response.ok || data.status !== 'success') {
        throw new Error(data.message || 'Enregistrement impossible.');
      }

      setSubmitted(true);
      setMessage('Tableau enregistré : activité terminée !');
    } catch (submitError) {
      setError(submitError.message || 'Erreur de connexion au serveur.');
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <div className="text-center p-5">Chargement du tableau…</div>;
  }

  return (
    <div>
      <div className="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
        <p className="text-muted small mb-0">
          Dessine librement puis clique sur « Terminer » pour valider l’activité.
        </p>
        <div className="d-flex flex-wrap align-items-center justify-content-end gap-2 ms-auto">
          {message && (
            <span className="text-success small" role="status">{message}</span>
          )}
          {error && (
            <span className="text-danger small" role="alert">{error}</span>
          )}
          <button
            type="button"
            className="btn btn-primary rounded-pill px-3"
            onClick={handleSubmit}
            disabled={saving || !editorReady}
          >
            {saving
              ? 'Enregistrement…'
              : submitted
                ? 'Enregistrer à nouveau'
                : 'Terminer'}
          </button>
        </div>
      </div>

      <div
        className="card shadow-sm border-0"
        style={{
          borderRadius: '12px',
          overflow: 'hidden',
          width: '100%',
          height: '70vh',
          minHeight: '360px',
          maxHeight: 'calc(100vh - 230px)',
        }}
      >
        <div
          style={{
            height: '100%',
            width: '100%',
            maxHeight: 'calc(100dvh - 230px)',
          }}
        >
          <Excalidraw
            excalidrawAPI={(api) => {
              excalidrawRef.current = api;
              setEditorReady(true);
            }}
            initialData={initialData}
            langCode="fr-FR"
          />
        </div>
      </div>
    </div>
  );
}