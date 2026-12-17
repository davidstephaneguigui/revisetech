import { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';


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

/** Show a sequence in reading only mode: his sessions and activities. */
export default function SequenceDetail() {
  const { sequenceId } = useParams();
  const [searchParams] = useSearchParams();
  const requestedTab = searchParams.get('tab');
  const highlightedSessionId = Number(searchParams.get('session')) || null;
  const section =
    requestedTab === 'exercices' || requestedTab === 'evaluations'
      ? requestedTab
      : 'cours';
  const tab = section === 'cours' ? '' : `?tab=${section}`;

  const [sequence, setSequence] = useState(null);
  const [sessions, setSessions] = useState(null);
  const [activities, setActivities] = useState(null);
  const [error, setError] = useState('');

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
    
  const activitiesBySession = new Map();

  for (const activity of activities ?? []) {
    if (!activitiesBySession.has(activity.session_id)) {
      activitiesBySession.set(activity.session_id, []);
    }

    activitiesBySession.get(activity.session_id).push(activity);
  }

  const visibleSessions = (sessions ?? []).filter(
    (session) =>
      !session.is_postponed &&
      (activitiesBySession.get(session.id) ?? []).length > 0
  );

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
          {sequence?.is_test && (
            <div className="alert alert-warning small" role="status">
              Version en test : cette séquence n'est pas encore validée par le
              régulateur.
            </div>
          )}
          <p className="text-muted small mb-4">
            Sélectionne une activité pour la consulter.
          </p>

          {visibleSessions.length === 0 && (
            <p className="text-muted">Aucune activité dans cette partie.</p>
          )}

          {visibleSessions.length > 0 && (
            <ul className="list-unstyled mb-0">
              {visibleSessions.map((session) => {
                const sessionActivities =
                  activitiesBySession.get(session.id) ?? [];
                const isHighlighted = session.id === highlightedSessionId;

                return (
                  <li
                    key={session.id}
                    data-session-id={session.id}
                    className="card shadow-sm border-0 rounded-3 mb-2"
                    style={{
                      outline: isHighlighted ? '2px solid #6a1b9a' : 'none',
                    }}
                  >
                    <div className="card-body py-2">
                      <div className="fw-semibold">{session.name}</div>
                      <ul className="mb-0 mt-2 ps-3 small">
                        {sessionActivities.map((activity) => (
                          <li key={activity.id}>
                            {['QUIZ', 'EXERCISE', 'EVALUATION'].includes(activity.activity_type) ? (
                              <Link
                                to={`/classeur/sequence/${sequenceId}/activite/${activity.id}${tab}`}
                              >
                                {activity.title}
                              </Link>
                            ) : (
                              <a href={`/activite/${activity.id}/`}>
                                {activity.title}
                              </a>
                            )}
                          </li>
                        ))}
                      </ul>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}          
        </>
      )}
    </div>
  );
}