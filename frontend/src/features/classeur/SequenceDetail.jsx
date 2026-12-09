import { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';

/** Show a sequence's sessions and the activities they contain. */
export default function SequenceDetail() {
  const { sequenceId } = useParams();
  const [searchParams] = useSearchParams();
  const isCours = searchParams.get('tab') !== 'exercices';
  const section = isCours ? 'cours' : 'exercices';
  const tab = isCours ? '' : '?tab=exercices';

  const [sequence, setSequence] = useState(null);
  const [activities, setActivities] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    const options = {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    };

    const readJson = (response) => {
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      return response.json();
    };

    Promise.all([
      fetch('/eleve/api/sequences/', options).then(readJson),
      fetch(
        `/eleve/api/sequences/${sequenceId}/activities/?section=${section}`,
        options
      ).then(readJson),
    ])
      .then(([sequences, list]) => {
        setSequence(sequences.find((item) => String(item.id) === sequenceId));
        setActivities(list);
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Impossible de charger la séquence.');
        }
      });

    return () => controller.abort();
  }, [sequenceId, section]);

  const sessionsById = new Map();

  for (const activity of activities ?? []) {
    if (!sessionsById.has(activity.session_id)) {
      sessionsById.set(activity.session_id, {
        id: activity.session_id,
        name: activity.session_name,
        activities: [],
      });
    }

    sessionsById.get(activity.session_id).activities.push(activity);
  }

  const sessions = Array.from(sessionsById.values());

  return (
    <div className="container py-3 px-2">
      <Link
        to={`/classeur${tab}`}
        className="btn btn-outline-secondary btn-sm rounded-pill px-3 mb-4"
      >
        ← Retour
      </Link>

      {error ? (
        <p role="alert" className="text-danger">{error}</p>
      ) : activities === null ? (
        <p role="status" className="text-muted">Chargement de la séquence…</p>
      ) : sequence === undefined ? (
        <p className="text-muted">Cette séquence ne fait pas partie de ton programme.</p>
      ) : (
        <>
          <div className="small text-uppercase text-muted">
            {sequence?.chapter_name}
          </div>
          <h4 className="fw-bold mb-4">{sequence?.name}</h4>

          {sessions.length === 0 ? (
            <p className="text-muted">Aucune activité disponible.</p>
          ) : (
            sessions.map((session) => (
              <section key={session.id} className="mb-3">
                <h5 className="fs-6 fw-semibold mb-1">{session.name}</h5>
                <ul className="mb-0">
                  {session.activities.map((activity) => (
                    <li key={activity.id}>
                      {activity.activity_type === 'QUIZ' ? (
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
              </section>
            ))
          )}
        </>
      )}
    </div>
  );
}