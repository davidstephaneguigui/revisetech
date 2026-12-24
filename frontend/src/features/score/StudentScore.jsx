import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

/** Display the student's quiz results, completed sequences, and badges. */
export default function StudentScore() {
  const [progress, setProgress] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();

    fetch('/eleve/api/score/', {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        return response.json();
      })
      .then(setProgress)
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Impossible de charger tes scores.');
        }
      });

    return () => controller.abort();
  }, []);

  const completionPercent = progress && progress.total_sequences > 0
  ? Math.round(100 * progress.completed_sequences / progress.total_sequences)
  : 0;

  return (
    <main className="container py-3 px-2 mx-auto" style={{ maxWidth: '720px' }}>
      <Link to="/" className="btn btn-outline-secondary btn-sm rounded-pill mb-3">
        ← Retour
      </Link>
      <h1 className="h4 fw-bold mb-4">Ma progression</h1>

      {error && <p role="alert" className="text-danger">{error}</p>}
      {!error && !progress && <p role="status">Chargement de ta progression…</p>}

      {progress && (
        <>
          <section
            className="card border-0 rounded-4 shadow-sm p-4 mb-3"
            style={{ borderLeft: `6px solid ${progress.color}` }}
          >
            <h2 className="h6 mb-1">Ma progression</h2>
            <p
              className="display-5 fw-bold mb-2"
              style={{ color: progress.color }}
            >
              {progress.has_results ? `${progress.percent} %` : '—'}
            </p>
            <p className="fw-semibold mb-1">
              {progress.has_results
                ? progress.band.label
                : 'Aucun résultat enregistré'}
            </p>
            {progress.has_results && (
              <p className="text-muted mb-0">
                {progress.points_earned} / {progress.points_total} points ·{' '}
                {progress.credits_earned} / {progress.credits_total} crédits
              </p>
            )}
            <p className="text-muted small mb-0 mt-1">
              {progress.quizzes_done}{' '}
              {progress.quizzes_done === 1 ? 'quiz réalisé' : 'quiz réalisés'}
            </p>
          </section>

          <section className="card border-0 rounded-4 shadow-sm p-3 mb-4">
            <div className="d-flex justify-content-between align-items-center gap-2 mb-2">
              <h2 className="h6 mb-0">Séquences terminées</h2>
              <span className="fw-bold">
                {progress.completed_sequences} / {progress.total_sequences}
              </span>
            </div>
            <div
              className="progress"
              role="progressbar"
              aria-label="Séquences terminées"
              aria-valuenow={completionPercent}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div
                className="progress-bar"
                style={{ width: `${completionPercent}%`, backgroundColor: '#7b1fa2' }}
              />
            </div>
          </section>

          <section>
            <h2 className="h5">Mes badges</h2>
            {progress.badges.length === 0 ? (
              <p className="text-muted">Tu n’as pas encore obtenu de badge.</p>
            ) : (
              <ul className="list-group">
                {progress.badges.map((badge) => (
                  <li key={badge.id} className="list-group-item">
                    <div className="fw-bold">{badge.sequence__name}</div>
                    <small className="text-muted">
                      Obtenu le {new Date(badge.date_obtained).toLocaleDateString('fr-FR')}
                    </small>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </main>
  );
}