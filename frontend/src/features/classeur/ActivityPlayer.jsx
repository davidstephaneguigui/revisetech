import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import QuizPlayer from '../../shared/players/QuizPlayer';

/** Load the quiz for the current activity and display its questions. */
export default function ActivityPlayer() {
  const { sequenceId, activityId } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [result, setResult] = useState(null);

  const requestedTab = searchParams.get('tab');
  const tab = requestedTab === 'exercices' ? '?tab=exercices' : '';
  const sequencePath = `/classeur/sequence/${sequenceId}${tab}`;
  const currentResult = result?.activityId === activityId ? result : null;

  useEffect(() => {
    const controller = new AbortController();

    fetch(`/eleve/api/quiz/${activityId}/`, {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }

        return response.json();
      })
      .then((quiz) => setResult({ activityId, quiz }))
      .catch(() => {
        if (!controller.signal.aborted) {
          setResult({ activityId, error: 'Impossible de charger ce quiz.' });
        }
      });

    return () => controller.abort();
  }, [activityId]);

  return (
    <div className="container py-3 px-2 mx-auto" style={{ maxWidth: '720px' }}>
      <Link to={sequencePath} className="btn btn-outline-secondary btn-sm rounded-pill px-3 mb-3">
        ← Retour
      </Link>

      {currentResult === null ? (
        <p role="status">Chargement du quiz…</p>
      ) : currentResult.error ? (
        <p role="alert" className="text-danger">{currentResult.error}</p>
      ) : currentResult.quiz.questions.length === 0 ? (
        <p>Ce quiz ne contient aucune question.</p>
      ) : (
        <>
          <h4 className="fw-bold mb-2">{currentResult.quiz.title}</h4>
          {currentResult.quiz.context && (
            <p className="text-muted mb-3">{currentResult.quiz.context}</p>
          )}
          <QuizPlayer
            key={activityId}
            activityId={currentResult.quiz.id}
            questions={currentResult.quiz.questions}
            onComplete={() => navigate(sequencePath)}
          />
        </>
      )}
    </div>
  );
}