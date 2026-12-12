import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';

function getCookie(name) {
  const cookies = document.cookie ? document.cookie.split(';') : [];

  for (const cookie of cookies) {
    const trimmed = cookie.trim();
    if (trimmed.startsWith(`${name}=`)) {
      return decodeURIComponent(trimmed.slice(name.length + 1));
    }
  }

  return null;
}

async function fetchProgram(signal) {
  const response = await fetch('/eleve/api/progression/', {
    headers: { Accept: 'application/json' },
    signal,
  });

  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }

  return response.json();
}

async function fetchSuggestions(signal) {
  const response = await fetch('/eleve/api/suggestions/', {
    headers: { Accept: 'application/json' },
    signal,
  });

  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }

  return response.json();
}

/** Display the student's programme, ordered, with a separate waiting list. */
export default function StudentProgression() {
  const [sequences, setSequences] = useState(null);
  const [suggestions, setSuggestions] = useState([]);
  const [isSuggestionsOpen, setIsSuggestionsOpen] = useState(false);
  const [error, setError] = useState('');
  const draggedId = useRef(null);
  const [activeId, setActiveId] = useState(null);
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    const controller = new AbortController();

    fetchProgram(controller.signal)
      .then(setSequences)
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Impossible de charger le programme.');
        }
      });

    fetchSuggestions(controller.signal).then(setSuggestions).catch(() => {});

    return () => controller.abort();
  }, []);

  const openSuggestions = () => {
    setIsSuggestionsOpen(true);
  };

  const markRead = async (suggestion) => {
    if (suggestion.is_read) {
      return;
    }

    try {
      const response = await fetch(
        `/eleve/api/suggestions/${suggestion.id}/read/`,
        {
          method: 'POST',
          headers: { 'X-CSRFToken': getCookie('csrftoken') },
          keepalive: true,
        },
      );

      if (!response.ok) {
        return;
      }

      const data = await response.json();

      if (data.updated > 0) {
        setSuggestions((current) =>
          current.map((item) =>
            item.id === suggestion.id ? { ...item, is_read: true } : item,
          ),
        );
      }
    } catch {
      // Leaving the page cancels the update; the next load reads the server.
    }
  };

  const refresh = async () => {
    try {
      setSequences(await fetchProgram());
    } catch {
      setError('Impossible de recharger le programme.');
    }
  };

  const saveOrder = async (ordered) => {
    setIsSaving(true);
    setError('');

    try {
      const response = await fetch('/eleve/api/progression/order/', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCookie('csrftoken'),
        },
        body: JSON.stringify({ sequences: ordered.map((item) => item.id) }),
      });

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
    } catch {
      setError("L'ordre n'a pas pu être enregistré.");
      await refresh();
    } finally {
      setIsSaving(false);
    }
  };

  const togglePostponed = async (sequence, postponed) => {
    setIsSaving(true);
    setError('');

    try {
      const response = await fetch(
        `/eleve/api/progression/${sequence.id}/postpone/`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken'),
          },
          body: JSON.stringify({ postponed }),
        },
      );

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      await refresh();
    } catch {
      setError("Le changement n'a pas pu être enregistré.");
    } finally {
      setIsSaving(false);
    }
  };

  const moveSequence = (sourceId, targetId, after) => {
    if (sequences === null) {
      return;
    }

    const active = sequences.filter((item) => !item.is_postponed);
    const postponed = sequences.filter((item) => item.is_postponed);
    const dragged = active.find((item) => item.id === sourceId);

    if (!dragged) {
      return;
    }

    const without = active.filter((item) => item.id !== sourceId);
    const targetIndex = without.findIndex((item) => item.id === targetId);

    if (targetIndex === -1) {
      return;
    }

    without.splice(after ? targetIndex + 1 : targetIndex, 0, dragged);

    const ordered = [...without, ...postponed];
    setSequences(ordered);
    saveOrder(ordered);
  };

  const startPointer = (event, sequence) => {
    if (event.button !== 0 || event.target.closest('label, input, button, a')) {
      return;
    }

    draggedId.current = sequence.id;
    setActiveId(sequence.id);
  };

  const endPointer = (event) => {
    const sourceId = draggedId.current;
    draggedId.current = null;
    setActiveId(null);

    if (sourceId === null) {
      return;
    }

    const element = document.elementFromPoint(event.clientX, event.clientY);
    const card = element?.closest('[data-sequence-id]');

    if (!card) {
      return;
    }

    const targetId = Number(card.dataset.sequenceId);
    if (targetId === sourceId) {
      return;
    }

    const rect = card.getBoundingClientRect();
    moveSequence(
      sourceId,
      targetId,
      event.clientY > rect.top + rect.height / 2,
    );
  };

  const cancelPointer = () => {
    draggedId.current = null;
    setActiveId(null);
  };

  const active = (sequences ?? []).filter((item) => !item.is_postponed);
  const postponed = (sequences ?? []).filter((item) => item.is_postponed);
  const unreadCount = suggestions.filter((item) => !item.is_read).length;

  return (
    <main className="container py-3 px-3" style={{ maxWidth: '540px' }}>
      <Link to="/" className="btn btn-outline-secondary btn-sm rounded-pill mb-3">
        ← Retour
      </Link>
      <h1 className="h4 fw-bold mb-1">Progression</h1>
      <p className="text-muted small mb-2">
        Glisse les séquences pour choisir ton ordre.
      </p>

      <button
        type="button"
        className="btn btn-sm btn-outline-primary rounded-pill mb-3"
        onClick={openSuggestions}
      >
        Suggestions
        {unreadCount > 0 && (
          <span className="badge text-bg-primary ms-2">{unreadCount}</span>
        )}
      </button>

      {error && <p role="alert" className="text-danger small">{error}</p>}

      {sequences === null && !error && (
        <p role="status" className="text-muted">Chargement de ta progression…</p>
      )}

      {sequences !== null && active.length === 0 && postponed.length === 0 && (
        <p className="text-muted">Aucune séquence dans ta progression.</p>
      )}

      {active.length > 0 && (
        <ul
          className="list-unstyled mb-2"
          onPointerUp={endPointer}
          onPointerCancel={cancelPointer}
        >
          {active.map((sequence) => (
            <li
              key={sequence.id}
              data-sequence-id={sequence.id}
              onPointerDown={(event) => startPointer(event, sequence)}
              className="card shadow-sm border-0 rounded-3 mb-2"
              style={{
                cursor: isSaving ? 'default' : 'grab',
                outline:
                  activeId === sequence.id ? '2px solid #6c757d' : 'none',
                touchAction: 'pan-y',
                userSelect: 'none',
              }}
            >
              <div className="card-body py-2">
                <div className="d-flex align-items-center gap-2">
                  <span className="text-muted" aria-hidden="true">⠿</span>
                  <span className="fw-semibold">{sequence.name}</span>
                  <span className="ms-auto small text-uppercase text-muted">
                    {sequence.chapter_name}
                  </span>
                </div>
                <label
                  className="d-flex align-items-center justify-content-end gap-1 mt-1 mb-0 fst-italic"
                  style={{ color: '#e65100', fontSize: '0.75rem' }}
                >
                  <input
                    type="checkbox"
                    className="form-check-input mt-0"
                    style={{ accentColor: '#e65100' }}
                    checked={false}
                    disabled={isSaving}
                    onChange={() => togglePostponed(sequence, true)}
                  />
                  Mettre en attente
                </label>
              </div>
            </li>
          ))}
        </ul>
      )}

      {sequences !== null && active.length === 0 && postponed.length > 0 && (
        <p className="text-muted">Aucune séquence active.</p>
      )}

      {postponed.length > 0 && (
        <details className="mt-4">
          <summary className="text-muted fw-semibold">
            En attente ({postponed.length})
          </summary>
          <ul className="list-unstyled mt-2 mb-0">
            {postponed.map((sequence) => (
              <li
                key={sequence.id}
                className="card border-0 bg-light rounded-3 mb-2"
              >
                <div className="card-body py-2">
                  <div className="d-flex align-items-center gap-2">
                    <span className="fw-semibold">{sequence.name}</span>
                    <span className="ms-auto small text-uppercase text-muted">
                      {sequence.chapter_name}
                    </span>
                  </div>
                  <label
                    className="d-flex align-items-center justify-content-end gap-1 mt-1 mb-0 fst-italic"
                    style={{ color: '#1565c0', fontSize: '0.75rem' }}
                  >
                    <input
                      type="checkbox"
                      className="form-check-input mt-0"
                      style={{ accentColor: '#1565c0' }}
                      checked={false}
                      disabled={isSaving}
                      onChange={() => togglePostponed(sequence, false)}
                    />
                    Remettre au programme
                  </label>
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}
      {isSuggestionsOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Suggestions de l'enseignant"
          className="position-fixed top-0 start-0 w-100 h-100 d-flex align-items-center justify-content-center p-3"
          style={{ backgroundColor: 'rgba(0, 0, 0, 0.45)', zIndex: 1050 }}
          onClick={() => setIsSuggestionsOpen(false)}
        >
          <div
            className="bg-white rounded-3 shadow p-3 w-100"
            style={{ maxWidth: '460px', maxHeight: '80vh', overflowY: 'auto' }}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="d-flex align-items-center justify-content-between mb-2">
              <h2 className="h6 fw-bold mb-0">Suggestions</h2>
              <button
                type="button"
                className="btn-close"
                aria-label="Fermer"
                onClick={() => setIsSuggestionsOpen(false)}
              />
            </div>

            {suggestions.length === 0 ? (
              <p className="text-muted small mb-0">
                Aucune suggestion pour le moment.
              </p>
            ) : (
              <ul className="list-unstyled mb-0">
                {suggestions.map((suggestion) => (
                  <li key={suggestion.id} className="border-top py-2">
                    <div className="fw-semibold small">
                      {suggestion.activity_title}
                    </div>
                    <div className="small text-muted">
                      {suggestion.sequence_name} · {suggestion.teacher_name}
                    </div>
                    {suggestion.message && (
                      <p className="small mb-1">{suggestion.message}</p>
                    )}
                    <div className="d-flex align-items-center justify-content-between mt-2">
                      <span className="small text-muted">
                        {new Date(suggestion.created_at).toLocaleDateString('fr-FR')}
                      </span>
                      {suggestion.sequence_id
                        && ['QUIZ', 'EXERCISE'].includes(suggestion.activity_type) ? (
                          <Link
                            to={`/classeur/sequence/${suggestion.sequence_id}/activite/${suggestion.activity_id}`}
                            className="btn btn-primary btn-sm"
                            onClick={() => {
                              markRead(suggestion);
                              setIsSuggestionsOpen(false);
                            }}
                          >
                            Ouvrir l&apos;exercice
                          </Link>
                        ) : (
                          <a
                            href={`/activite/${suggestion.activity_id}/`}
                            className="btn btn-outline-primary btn-sm"
                            onClick={() => markRead(suggestion)}
                          >
                            Ouvrir l&apos;activité
                          </a>
                        )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </main>
  );
}