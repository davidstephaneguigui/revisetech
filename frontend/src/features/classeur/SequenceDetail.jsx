import { useEffect, useRef, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';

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

/** Show a sequence's sessions, ordered by the student, and their activities. */
export default function SequenceDetail() {
  const { sequenceId } = useParams();
  const [searchParams] = useSearchParams();
  const isCours = searchParams.get('tab') !== 'exercices';
  const highlightedSessionId = Number(searchParams.get('session')) || null;
  const section = isCours ? 'cours' : 'exercices';
  const tab = isCours ? '' : '?tab=exercices';

  const [sequence, setSequence] = useState(null);
  const [sessions, setSessions] = useState(null);
  const [activities, setActivities] = useState(null);
  const [error, setError] = useState('');
  const [isSaving, setIsSaving] = useState(false);
  const draggedId = useRef(null);
  const hoveredId = useRef(null);
  const hoveredAfter = useRef(false);
  const dropRef = useRef(null);
  const [activeId, setActiveId] = useState(null);

  useEffect(() => {
    const controller = new AbortController();

    Promise.all([
      fetchJson('/eleve/api/sequences/', controller.signal),
      fetchJson(
        `/eleve/api/sequences/${sequenceId}/sessions/`,
        controller.signal
      ),
      fetchJson(
        `/eleve/api/sequences/${sequenceId}/activities/?section=${section}`,
        controller.signal
      ),
    ])
      .then(([sequences, sessionList, activityList]) => {
        setSequence(sequences.find((item) => String(item.id) === sequenceId));
        setSessions(sessionList);
        setActivities(activityList);
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Impossible de charger la séquence.');
        }
      });

    return () => controller.abort();
  }, [sequenceId, section]);

  useEffect(() => {
    if (!highlightedSessionId || !sessions) {
      return;
    }
    document
      .querySelector(`[data-session-id="${highlightedSessionId}"]`)
      ?.scrollIntoView({ block: 'center' });
  }, [highlightedSessionId, sessions]);
    


  const refresh = async () => {
    try {
      setSessions(
        await fetchJson(`/eleve/api/sequences/${sequenceId}/sessions/`)
      );
    } catch {
      setError('Impossible de recharger les séances.');
    }
  };

  const saveOrder = async (ordered) => {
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
      setError("L'ordre n'a pas pu être enregistré.");
      await refresh();
    } finally {
      setIsSaving(false);
    }
  };

  const togglePostponed = async (session, postponed) => {
    setIsSaving(true);
    setError('');

    try {
      const response = await fetch(`/eleve/api/sessions/${session.id}/postpone/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCookie('csrftoken'),
        },
        body: JSON.stringify({ postponed }),
      });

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

  const moveSession = (sourceId, targetId, after) => {
    if (sessions === null) {
      return;
    }

    const active = sessions.filter((item) => !item.is_postponed);
    const postponed = sessions.filter((item) => item.is_postponed);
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
    setSessions(ordered);
    saveOrder(ordered);
  };

  const startPointer = (event, session) => {
    if (event.button !== 0 || event.target.closest('label, input, button, a')) {
      return;
    }

    draggedId.current = session.id;
    setActiveId(session.id);
  };

  useEffect(() => {
    dropRef.current = moveSession;
  });

  useEffect(() => {
    if (activeId === null) {
      return undefined;
    }

    const track = (event) => {
      const element = document.elementFromPoint(event.clientX, event.clientY);
      const card = element?.closest('[data-session-id]');

      if (!card) {
        hoveredId.current = null;
        return;
      }

      const rect = card.getBoundingClientRect();
      hoveredId.current = Number(card.dataset.sessionId);
      hoveredAfter.current = event.clientY > rect.top + rect.height / 2;
    };

    const finish = (event) => {
      track(event);

      const sourceId = draggedId.current;
      const targetId = hoveredId.current;
      draggedId.current = null;
      hoveredId.current = null;
      setActiveId(null);

      if (sourceId === null || targetId === null || sourceId === targetId) {
        return;
      }

      dropRef.current(sourceId, targetId, hoveredAfter.current);
    };

    const cancel = () => {
      draggedId.current = null;
      hoveredId.current = null;
      setActiveId(null);
    };

    window.addEventListener('pointermove', track);
    window.addEventListener('pointerup', finish);
    window.addEventListener('pointercancel', cancel);

    return () => {
      window.removeEventListener('pointermove', track);
      window.removeEventListener('pointerup', finish);
      window.removeEventListener('pointercancel', cancel);
    };
  }, [activeId, sessions]);

  const activitiesBySession = new Map();

  for (const activity of activities ?? []) {
    if (!activitiesBySession.has(activity.session_id)) {
      activitiesBySession.set(activity.session_id, []);
    }

    activitiesBySession.get(activity.session_id).push(activity);
  }

  const activeSessions = (sessions ?? []).filter((item) => !item.is_postponed);
  const postponedSessions = (sessions ?? []).filter((item) => item.is_postponed);

  return (
    <div className="container py-3 px-2 mx-auto" style={{ maxWidth: '720px' }}>
      <Link
        to={`/classeur${tab}`}
        className="btn btn-outline-secondary btn-sm rounded-pill px-3 mb-4"
      >
        ← Retour
      </Link>

      {error && <p role="alert" className="text-danger small">{error}</p>}

      {!error && (sessions === null || activities === null) ? (
        <p role="status" className="text-muted">Chargement de la séquence…</p>
      ) : sessions === null || activities === null ? (
        null
      ) : sequence === undefined ? (
        <p className="text-muted">Cette séquence ne fait pas partie de ton programme.</p>
      ) : (
        <>
          <div className="small text-uppercase text-muted">
            {sequence?.chapter_name}
          </div>
          <h4 className="fw-bold mb-1">{sequence?.name}</h4>
          <p className="text-muted small mb-4">
            Glisse les séances pour choisir leur ordre.
          </p>

          {sessions.length === 0 && (
            <p className="text-muted">Aucune séance disponible.</p>
          )}

          {activeSessions.length > 0 && (
            <ul className="list-unstyled mb-2">
              {activeSessions.map((session) => {
                const sessionActivities =
                  activitiesBySession.get(session.id) ?? [];
                const isHighlighted = session.id === highlightedSessionId;

                return (
                  <li
                    key={session.id}
                    data-session-id={session.id}
                    onPointerDown={(event) => startPointer(event, session)}
                    className="card shadow-sm border-0 rounded-3 mb-2"
                    style={{
                      cursor: isSaving ? 'default' : 'grab',
                      outline: activeId === session.id
                        ? '2px solid #6c757d'
                        : isHighlighted
                          ? '2px solid #6a1b9a'
                          : 'none',
                      touchAction: 'pan-y',
                      userSelect: 'none',
                    }}
                  >
                    <div className="card-body py-2">
                      <div className="fw-semibold">{session.name}</div>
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
                          onChange={() => togglePostponed(session, true)}
                        />
                        Mettre en attente
                      </label>

                      {sessionActivities.length > 0 && (
                        <ul className="mb-0 mt-2 ps-3 small">
                          {sessionActivities.map((activity) => (
                            <li key={activity.id}>
                              {['QUIZ', 'EXERCISE'].includes(activity.activity_type) ? (
                                <Link
                                  to={`/classeur/sequence/${sequenceId}/activite/${activity.id}${tab}`}
                                >
                                  {activity.title}
                                </Link>
                              ) : (
                                activity.title
                              )}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          {sessions.length > 0 && activeSessions.length === 0 && (
            <p className="text-muted">Aucune séance active.</p>
          )}

          {postponedSessions.length > 0 && (
            <details className="mt-4">
              <summary className="text-muted fw-semibold">
                En attente ({postponedSessions.length})
              </summary>
              <ul className="list-unstyled mt-2 mb-0">
                {postponedSessions.map((session) => (
                  <li
                    key={session.id}
                    className="card border-0 bg-light rounded-3 mb-2"
                  >
                    <div className="card-body py-2">
                      <div className="fw-semibold">{session.name}</div>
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
                          onChange={() => togglePostponed(session, false)}
                        />
                        Remettre au programme
                      </label>
                    </div>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </div>
  );
}