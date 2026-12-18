import { useEffect, useState } from 'react';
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

async function fetchJson(url, signal) {
  const response = await fetch(url, {
    headers: { Accept: 'application/json' },
    signal,
  });

  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }

  return response.json();
}

async function fetchProgram(signal) {
  return fetchJson('/eleve/api/progression/', signal);
}

/** Affiche la progression de l'élève : séquences ordonnées, séances dépliables. */
export default function StudentProgression() {
  const [sequences, setSequences] = useState(null);
  const [error, setError] = useState('');
  const [isSaving, setIsSaving] = useState(false);
  const [openSequenceId, setOpenSequenceId] = useState(null);
  const [sessionsBySequence, setSessionsBySequence] = useState({});

  useEffect(() => {
    const controller = new AbortController();

    fetchProgram(controller.signal)
      .then(setSequences)
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Impossible de charger le programme.');
        }
      });

    return () => controller.abort();
  }, []);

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

  const moveSequence = (index, offset) => {
    if (sequences === null) {
      return;
    }

    const active = sequences.filter((item) => !item.is_postponed);
    const postponed = sequences.filter((item) => item.is_postponed);
    const target = index + offset;

    if (target < 0 || target >= active.length) {
      return;
    }

    const reordered = [...active];
    [reordered[index], reordered[target]] = [
      reordered[target],
      reordered[index],
    ];
    const ordered = [...reordered, ...postponed];
    setSequences(ordered);
    saveOrder(ordered);
  };

  const loadSessions = async (sequence) => {
    if (sessionsBySequence[sequence.id]) {
      return;
    }

    try {
      const sessions = await fetchJson(
        `/eleve/api/sequences/${sequence.id}/sessions/`
      );
      setSessionsBySequence((current) => ({
        ...current,
        [sequence.id]: sessions,
      }));
    } catch {
      setError('Impossible de charger les séances.');
    }
  };

  const toggleSessions = (sequence) => {
    if (openSequenceId === sequence.id) {
      setOpenSequenceId(null);
      return;
    }

    setOpenSequenceId(sequence.id);
    loadSessions(sequence);
  };

  const saveSessionOrder = async (sequenceId, ordered) => {
    setIsSaving(true);
    setError('');

    try {
      const response = await fetch(
        `/eleve/api/sequences/${sequenceId}/sessions/order/`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken'),
          },
          body: JSON.stringify({ sessions: ordered.map((item) => item.id) }),
        },
      );

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
    } catch {
      setError("L'ordre des séances n'a pas pu être enregistré.");
      try {
        const sessions = await fetchJson(
          `/eleve/api/sequences/${sequenceId}/sessions/`
        );
        setSessionsBySequence((current) => ({
          ...current,
          [sequenceId]: sessions,
        }));
      } catch {
        // L'erreur d'ordre est déjà affichée.
      }
    } finally {
      setIsSaving(false);
    }
  };

  const moveSession = (sequenceId, index, offset) => {
    const current = sessionsBySequence[sequenceId];

    if (!current) {
      return;
    }

    const activeSessions = current.filter((item) => !item.is_postponed);
    const postponedSessions = current.filter((item) => item.is_postponed);
    const target = index + offset;

    if (target < 0 || target >= activeSessions.length) {
      return;
    }

    const reordered = [...activeSessions];
    [reordered[index], reordered[target]] = [
      reordered[target],
      reordered[index],
    ];
    const ordered = [...reordered, ...postponedSessions];
    setSessionsBySequence((all) => ({ ...all, [sequenceId]: ordered }));
    saveSessionOrder(sequenceId, ordered);
  };

  const toggleSessionPostponed = async (sequence, session, postponed) => {
    setIsSaving(true);
    setError('');

    try {
      const response = await fetch(
        `/eleve/api/sessions/${session.id}/postpone/`,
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

      const sessions = await fetchJson(
        `/eleve/api/sequences/${sequence.id}/sessions/`
      );
      setSessionsBySequence((current) => ({
        ...current,
        [sequence.id]: sessions,
      }));
    } catch {
      setError("Le changement n'a pas pu être enregistré.");
    } finally {
      setIsSaving(false);
    }
  };

  const active = (sequences ?? []).filter((item) => !item.is_postponed);
  const postponed = (sequences ?? []).filter((item) => item.is_postponed);

  return (
    <main className="container py-3 px-2 mx-auto" style={{ maxWidth: '720px' }}>
      <Link to="/" className="btn btn-outline-secondary btn-sm rounded-pill mb-3">
        ← Retour
      </Link>
      <h1 className="h4 fw-bold mb-1">Progression</h1>
      <p className="text-muted small mb-2">
        Utilise les flèches pour choisir ton ordre ; ouvre une séquence pour
        régler ses séances.
      </p>

      {error && <p role="alert" className="text-danger small">{error}</p>}

      {sequences === null && !error && (
        <p role="status" className="text-muted">Chargement de ta progression…</p>
      )}

      {sequences !== null && active.length === 0 && postponed.length === 0 && (
        <p className="text-muted">Aucune séquence dans ta progression.</p>
      )}

      {active.length > 0 && (
        <ul className="list-unstyled mb-2">
          {active.map((sequence, index) => (
            <li
              key={sequence.id}
              className="card shadow-sm border-0 rounded-3 mb-2"
            >
              <div className="card-body py-2">
                <div className="d-flex align-items-start gap-2">
                  <div className="flex-grow-1">
                    <div className="fw-semibold">
                      {sequence.name}
                      {sequence.is_test && (
                        <span className="badge text-bg-warning text-dark ms-2">
                          Version en test
                        </span>
                      )}
                      {sequence.is_locked && (
                        <span className="badge bg-secondary ms-2">
                          Verrouillée
                        </span>
                      )}
                    </div>
                    <div className="small text-uppercase text-muted">
                      {sequence.chapter_name}
                    </div>
                  </div>
                  <div className="d-flex gap-1">
                    <button
                      type="button"
                      className="btn btn-primary btn-sm rounded-pill px-3 py-0"
                      onClick={() => toggleSessions(sequence)}
                      aria-expanded={openSequenceId === sequence.id}
                      aria-label={`${
                        openSequenceId === sequence.id ? 'Fermer' : 'Ouvrir'
                      } les séances de ${sequence.name}`}
                    >
                      {openSequenceId === sequence.id ? 'Fermer' : 'Ouvrir'}
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline-secondary btn-sm rounded-pill px-2 py-0"
                      onClick={() => moveSequence(index, -1)}
                      disabled={isSaving || sequence.is_locked || index === 0}
                      aria-label={`Monter ${sequence.name}`}
                    >
                      ↑
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline-secondary btn-sm rounded-pill px-2 py-0"
                      onClick={() => moveSequence(index, 1)}
                      disabled={
                        isSaving
                        || sequence.is_locked
                        || index === active.length - 1
                      }
                      aria-label={`Descendre ${sequence.name}`}
                    >
                      ↓
                    </button>
                  </div>
                </div>
                <div
                  className="d-flex align-items-center justify-content-end gap-1 mt-1 fst-italic"
                  style={{ color: '#e65100', fontSize: '0.75rem' }}
                >
                  <input
                    type="checkbox"
                    className="form-check-input mt-0"
                    style={{ accentColor: '#e65100' }}
                    checked={false}
                    disabled={isSaving || sequence.is_locked}
                    onChange={() => togglePostponed(sequence, true)}
                    aria-label={`Mettre ${sequence.name} en attente`}
                  />
                  <span className="mb-0">Mettre en attente</span>
                </div>
                {openSequenceId === sequence.id && (
                  <div className="mt-2">
                    {!sessionsBySequence[sequence.id] ? (
                      <p className="small text-muted mb-0">
                        Chargement des séances…
                      </p>
                    ) : (
                      <SessionList
                        sequence={sequence}
                        sessions={sessionsBySequence[sequence.id]}
                        isSaving={isSaving}
                        onMove={moveSession}
                        onPostpone={(session, postponedSession) =>
                          toggleSessionPostponed(
                            sequence,
                            session,
                            postponedSession
                          )
                        }
                      />
                    )}
                  </div>
                )}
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
                    <span className="fw-semibold">
                      {sequence.name}
                      {sequence.is_test && (
                        <span className="badge text-bg-warning text-dark ms-2">
                          Version en test
                        </span>
                      )}
                    </span>
                    <span className="ms-auto small text-uppercase text-muted">
                      {sequence.chapter_name}
                    </span>
                  </div>
                  <div
                    className="d-flex align-items-center justify-content-end gap-1 mt-1 fst-italic"
                    style={{ color: '#1565c0', fontSize: '0.75rem' }}
                  >
                    <input
                      type="checkbox"
                      className="form-check-input mt-0"
                      style={{ accentColor: '#1565c0' }}
                      checked={false}
                      disabled={isSaving || sequence.is_locked}
                      onChange={() => togglePostponed(sequence, false)}
                      aria-label={`Remettre ${sequence.name} dans la progression`}
                    />
                    <span className="mb-0">Remettre dans la progression</span>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}
    </main>
  );
}

function SessionList({ sequence, sessions, isSaving, onMove, onPostpone }) {
  const active = sessions.filter((item) => !item.is_postponed);
  const postponed = sessions.filter((item) => item.is_postponed);

  return (
    <>
      {active.length === 0 && postponed.length === 0 && (
        <p className="small text-muted mb-0">Aucune séance.</p>
      )}

      {active.length > 0 && (
        <ul className="list-unstyled mb-0">
          {active.map((session, index) => (
            <li
              key={session.id}
              className="d-flex align-items-center gap-2 border-top py-1"
            >
              <input
                type="checkbox"
                className="form-check-input mt-0"
                style={{ accentColor: '#e65100' }}
                checked={false}
                disabled={isSaving || session.is_locked || !session.is_postponable}
                onChange={() => onPostpone(session, true)}
                aria-label={`Mettre ${session.name} en attente`}
              />
              <span className="small flex-grow-1">{session.name}</span>
              <button
                type="button"
                className="btn btn-outline-secondary btn-sm rounded-pill px-2 py-0"
                onClick={() => onMove(sequence.id, index, -1)}
                disabled={
                  isSaving
                  || session.is_locked
                  || !session.is_movable
                  || index === 0
                }
                aria-label={`Monter ${session.name}`}
              >
                ↑
              </button>
              <button
                type="button"
                className="btn btn-outline-secondary btn-sm rounded-pill px-2 py-0"
                onClick={() => onMove(sequence.id, index, 1)}
                disabled={
                  isSaving
                  || session.is_locked
                  || !session.is_movable
                  || index === active.length - 1
                }
                aria-label={`Descendre ${session.name}`}
              >
                ↓
              </button>
            </li>
          ))}
        </ul>
      )}

      {postponed.length > 0 && (
        <details className="mt-1">
          <summary className="small text-muted">
            En attente ({postponed.length})
          </summary>
          <ul className="list-unstyled mt-1 mb-0">
            {postponed.map((session) => (
              <li
                key={session.id}
                className="d-flex align-items-center gap-2 border-top py-1"
              >
                <input
                  type="checkbox"
                  className="form-check-input mt-0"
                  style={{ accentColor: '#1565c0' }}
                  checked={false}
                  disabled={isSaving || session.is_locked || !session.is_postponable}
                  onChange={() => onPostpone(session, false)}
                  aria-label={`Remettre ${session.name} dans la progression`}
                />
                <span className="small flex-grow-1">{session.name}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}
