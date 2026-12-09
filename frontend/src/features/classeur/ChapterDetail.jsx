import { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';

/** Display the student's assigned sequences for the selected chapter. */
export default function ChapterDetail() {
  const { chapterId } = useParams();
  const [searchParams] = useSearchParams();
  const isCours = searchParams.get('tab') !== 'exercices';
  const section = isCours ? 'cours' : 'exercices';
  const [openSequenceId, setOpenSequenceId] = useState(null);
  const [sequences, setSequences] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();

    fetch('/eleve/api/sequences/', {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        return response.json();
      })
      .then(setSequences)
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Impossible de charger les séquences.');
        }
      });

    return () => controller.abort();
  }, []);

  const chapterSequences = sequences?.filter(
    (sequence) => String(sequence.chapter_id) === chapterId
  );

  return (
    <div className="container py-3 px-2">
      <Link
        to={isCours ? '/classeur' : '/classeur?tab=exercices'}
        className="btn btn-outline-secondary btn-sm rounded-pill px-3 mb-4"
      >
        ← Retour
      </Link>

      {error ? (
        <p role="alert" className="text-danger">{error}</p>
      ) : chapterSequences === undefined ? (
        <p role="status" className="text-muted">Chargement des séquences…</p>
      ) : chapterSequences.length === 0 ? (
        <p className="text-muted">Aucune séquence disponible pour ce chapitre.</p>
      ) : (
        <>
          <h4 className="fw-bold mb-4">{chapterSequences[0].chapter_name}</h4>
          <ul className="list-group">
            {chapterSequences.map((sequence) => (
              <li key={sequence.id} className="list-group-item">
                <button
                  type="button"
                  className="btn btn-link p-0"
                  aria-expanded={openSequenceId === sequence.id}
                  onClick={() => setOpenSequenceId(
                    openSequenceId === sequence.id ? null : sequence.id
                  )}
                >
                  {sequence.name}
                </button>

                {openSequenceId === sequence.id && (
                  <SequenceActivities
                    sequenceId={sequence.id}
                    section={section}
                  />
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

/** Load the activities for a sequence and display them grouped by session.*/
function SequenceActivities({ sequenceId, section }) {
  const { chapterId } = useParams();
  const [activities, setActivities] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();

    fetch(`/eleve/api/sequences/${sequenceId}/activities/?section=${section}`, {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }

        return response.json();
      })
      .then(setActivities)
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Impossible de charger les activités.');
        }
      });

    return () => controller.abort();
  }, [sequenceId, section]);

  if (error) {
    return <p role="alert" className="text-danger mt-2">{error}</p>;
  }

  if (activities === null) {
    return <p role="status" className="text-muted mt-2">Chargement des activités…</p>;
  }

  if (activities.length === 0) {
    return <p className="text-muted mt-2">Aucune activité disponible.</p>;
  }

  const sessionsById = new Map();

  for (const activity of activities) {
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
    <div className="mt-3">
      {sessions.map((session) => (
        <section key={session.id} className="mb-3">
          <h5 className="fs-6 fw-semibold mb-1">{session.name}</h5>
          <ul className="mb-0">
            {session.activities.map((activity) => (
              <li key={activity.id}>
                {activity.activity_type === 'QUIZ' ? (
                  <Link
                    to={`/classeur/chapitre/${chapterId}/activite/${activity.id}${
                      section === 'exercices' ? '?tab=exercices' : ''
                    }`}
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
      ))}
    </div>
  );
}