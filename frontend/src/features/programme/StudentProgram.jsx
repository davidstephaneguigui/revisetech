import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

/** Display the sequences assigned to the student's classes. */
export default function StudentProgram() {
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
          setError('Impossible de charger le programme.');
        }
      });

    return () => controller.abort();
  }, []);

  const chaptersById = new Map();

  for (const sequence of sequences ?? []) {
    if (!chaptersById.has(sequence.chapter_id)) {
      chaptersById.set(sequence.chapter_id, {
        id: sequence.chapter_id,
        name: sequence.chapter_name,
        sequences: [],
      });
    }

    chaptersById.get(sequence.chapter_id).sequences.push(sequence);
  }

  const chapters = [...chaptersById.values()];

  return (
    <main className="container py-3 px-3" style={{ maxWidth: '540px' }}>
      <Link to="/" className="btn btn-outline-secondary btn-sm rounded-pill mb-3">
        ← Retour
      </Link>
      <h1 className="h4 fw-bold mb-4">Programme</h1>

      {error ? (
        <p role="alert" className="text-danger">{error}</p>
      ) : sequences === null ? (
        <p role="status" className="text-muted">Chargement du programme…</p>
      ) : chapters.length === 0 ? (
        <p className="text-muted">Aucune séquence au programme.</p>
      ) : (
        chapters.map((chapter) => (
          <section key={chapter.id} className="mb-4">
            <h2 className="h6 text-uppercase text-muted mb-2">{chapter.name}</h2>
            <ul className="list-group">
              {chapter.sequences.map((sequence) => (
                <li key={sequence.id} className="list-group-item">
                  {sequence.name}
                </li>
              ))}
            </ul>
          </section>
        ))
      )}
    </main>
  );
}