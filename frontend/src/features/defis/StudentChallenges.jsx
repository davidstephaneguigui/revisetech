import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import QuizPlayer from '../../shared/players/QuizPlayer';
import Icon from '../../shared/Icon';



function stars(difficulty) {
  const filled = Math.min(Math.max(difficulty ?? 0, 0), 3);

  return (
    <>
      {Array.from({ length: 3 }, (_, index) => (
        <Icon key={index} name={index < filled ? 'star' : 'star-outline'} />
      ))}
    </>
  );
}

function formatDate(value) {
  return new Intl.DateTimeFormat('fr-FR', { dateStyle: 'short' }).format(
    new Date(value),
  );
}

export default function StudentChallenges() {
  const [challenges, setChallenges] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();

    fetch('/eleve/api/defis/', {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        return response.json();
      })
      .then(setChallenges)
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Impossible de charger les défis.');
        }
      });

    return () => controller.abort();
  }, []);

  return (
    <main className="container py-3 px-2 mx-auto" style={{ maxWidth: '720px' }}>
      <Link to="/classeur?tab=exercices" className="btn btn-outline-secondary btn-sm rounded-pill px-3 mb-4">
        ← Pratiquer
      </Link>
      <h1 className="h2 fw-bold mb-2">Mes défis</h1>
      <p className="text-muted mb-4">Choisis un défi pour tester tes connaissances.</p>

      {error ? (
        <p role="alert" className="text-danger">{error}</p>
      ) : challenges === null ? (
        <p role="status" className="text-muted">Chargement des défis…</p>
      ) : challenges.length === 0 ? (
        <p className="text-muted">Aucun défi pour le moment.</p>
      ) : (
        <ul className="list-unstyled d-grid gap-3">
          {challenges.map((challenge) => (
            <li key={challenge.id}>
              {challenge.is_locked ? (
                <div className="card border-start border-secondary border-4 rounded-3 px-3 py-3 bg-light text-muted">
                  <div className="d-flex align-items-center gap-3">
                    <span className="fs-3" aria-hidden="true"><Icon name="lock" /></span>
                    <div className="flex-grow-1">
                      <div
                        className="small fw-semibold"
                        aria-label={`Difficulté ${challenge.difficulty} sur 3`}
                      >
                        {stars(challenge.difficulty)}
                      </div>
                      <h2 className="h5 fw-bold mb-1">{challenge.title}</h2>
                      <div className="small">
                        Ce défi sera accessible après avoir abordé le cours et les
                        exercices de la séquence {challenge.sequence_name}.
                      </div>
                    </div>
                  </div>
                </div>
              ) : (
                <Link
                  to={`/defis/quiz/${challenge.id}`}
                  className="card shadow-sm border-top-0 border-end-0 border-bottom-0 border-start border-danger border-4 rounded-3 px-3 py-3 text-decoration-none text-body"
                >
                  <div className="d-flex align-items-center gap-3">
                    <span className="fs-3" aria-hidden="true"><Icon name="target" /></span>
                    <div className="flex-grow-1">
                      <div
                        className="small fw-semibold text-danger"
                        aria-label={`Difficulté ${challenge.difficulty} sur 3`}
                      >
                        {stars(challenge.difficulty)}
                      </div>
                      <h2 className="h5 fw-bold mb-1">{challenge.title}</h2>
                      {challenge.objective && (
                        <div className="small text-muted mb-1">{challenge.objective}</div>
                      )}
                      <div className="small text-muted">{challenge.sequence_name}</div>
                      {challenge.attempts > 0 && (
                        <div className="small text-muted">
                          Meilleur : {challenge.best_score} / {challenge.max_score}
                          {' · '}
                          {challenge.attempts} essai{challenge.attempts > 1 ? 's' : ''}
                        </div>
                      )}
                    </div>
                    <span className="text-danger fs-5" aria-hidden="true">→</span>
                  </div>
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}

export function ChallengeQuiz() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [quiz, setQuiz] = useState(null);
  const [error, setError] = useState('');
  const [attempts, setAttempts] = useState([]);

  useEffect(() => {
    const controller = new AbortController();

    fetch(`/eleve/api/quiz/${id}/`, {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        return response.json();
      })
      .then(setQuiz)
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Ce défi est introuvable ou ne t’est pas accessible.');
        }
      });

    return () => controller.abort();
  }, [id]);

  useEffect(() => {
  const controller = new AbortController();

  fetch(`/eleve/api/defis/${id}/attempts/`, {
    headers: { Accept: 'application/json' },
    signal: controller.signal,
  })
    .then((response) => (response.ok ? response.json() : []))
    .then(setAttempts)
    .catch(() => {
      if (!controller.signal.aborted) {
        setAttempts([]);
      }
    });

  return () => controller.abort();
}, [id]);

  return (
    <main className="container py-3 px-2 mx-auto" style={{ maxWidth: '720px' }}>
      <Link to="/defis" className="btn btn-outline-secondary btn-sm rounded-pill px-3 mb-4">
        ← Mes défis
      </Link>

      {error ? (
        <>
          <h1 className="h3">Défi introuvable</h1>
          <p role="alert" className="text-danger">{error}</p>
        </>
      ) : quiz === null ? (
        <p role="status" className="text-muted">Chargement du défi…</p>
      ) : quiz.questions.length === 0 ? (
        <p>Ce défi ne contient aucune question.</p>
      ) : (
        <>
          <h1 className="h2 fw-bold mb-3">{quiz.title}</h1>
          {attempts.length > 0 && (
            <section className="card border-0 shadow-sm rounded-3 px-3 py-2 mb-3">
              <h2 className="h6 text-uppercase text-muted mb-2">Tes tentatives</h2>
              <ul className="list-unstyled small mb-0">
                {attempts.slice(0, 5).map((attempt, index) => (
                  <li
                    key={`${attempt.date}-${index}`}
                    className="d-flex justify-content-between border-bottom py-1"
                  >
                    <span>{formatDate(attempt.date)}</span>
                    <span className="fw-semibold">
                      {attempt.score} / {attempt.max_score}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <QuizPlayer
            key={id}
            activityId={quiz.id}
            questions={quiz.questions}
            onComplete={() => navigate('/defis')}
            completionLabel="Retour aux défis"
          />
        </>
      )}
    </main>
  );
}