import { Link, useSearchParams } from 'react-router-dom';
import { useEffect, useState } from 'react';
import Icon from '../../shared/Icon';

export default function StudentNotebook() {
  const [searchParams, setSearchParams] = useSearchParams();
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
          setError('Impossible de charger les chapitres.');
        }
      });

    return () => controller.abort();
  }, []);

  const isCours = searchParams.get('tab') !== 'exercices';
  const themeColor = isCours ? '#6a1b9a' : '#1565c0';

  const toggleTab = () => {
    const next = new URLSearchParams(searchParams);

    if (isCours) {
      next.set('tab', 'exercices');
    } else {
      next.delete('tab');
    }

    setSearchParams(next);
  };

  const chapters = [];

  for (const sequence of sequences ?? []) {
    if (!chapters.some((chapter) => chapter.id === sequence.chapter_id)) {
      chapters.push({ id: sequence.chapter_id, name: sequence.chapter_name });
    }
  }

  const requestedChapter = Number(searchParams.get('chapitre'));
  const activeChapter =
    chapters.find((chapter) => chapter.id === requestedChapter) ?? chapters[0];
  const visibleSequences = (sequences ?? []).filter(
    (sequence) => activeChapter && sequence.chapter_id === activeChapter.id
  );

  const selectChapter = (chapterId) => {
    const next = new URLSearchParams(searchParams);
    next.set('chapitre', chapterId);
    setSearchParams(next, { replace: true });
  };

  return (
    <div className="container py-3 px-2 mx-auto" style={{ maxWidth: '720px' }}>
      {/* 1. Fil d'Ariane tout en haut */}
      <div className="text-muted small fw-bold mb-3">
        {isCours ? 'Cours et TP' : 'Exercices et Quiz'}
      </div>

      {/* 2. Ligne de navigation : Retour (Gauche) et Bascule (Droite) */}
      <div className="d-flex justify-content-between align-items-center mb-3">
        <Link to="/" className="btn btn-outline-secondary btn-sm rounded-pill px-3">
          ← Retour
        </Link>

        <button
          onClick={toggleTab}
          className="btn btn-sm rounded-pill px-3 fw-bold shadow-sm"
          style={{
            backgroundColor: 'white',
            color: themeColor,
            border: `2px solid ${themeColor}`
          }}
        >
          {isCours ? (<><Icon name="target" /> Exercices et Quiz</>) : (<><Icon name="book-open" /> Cours et TP</>)}
        </button>
      </div>

      {error ? (
        <div role="alert" className="text-danger">{error}</div>
      ) : sequences === null ? (
        <div role="status" className="text-muted">Chargement des chapitres…</div>
      ) : chapters.length === 0 ? (
        <div className="text-center text-muted mt-5">Aucun chapitre disponible.</div>
      ) : (
        <>
          {/* 3. Onglets des chapitres */}
          <ul className="nav nav-pills flex-nowrap overflow-auto gap-2 mb-3 pb-1">
            {chapters.map((chapter) => {
              const isActive = chapter.id === activeChapter.id;

              return (
                <li className="nav-item" key={chapter.id}>
                  <button
                    type="button"
                    className="nav-link rounded-pill fw-semibold"
                    onClick={() => selectChapter(chapter.id)}
                    style={
                      isActive
                        ? { backgroundColor: themeColor, color: 'white' }
                        : { backgroundColor: 'white', color: themeColor }
                    }
                  >
                    {chapter.name}
                  </button>
                </li>
              );
            })}
          </ul>

          {/* 4. Séquences du chapitre */}
          {visibleSequences.length === 0 ? (
            <div className="text-center text-muted mt-4">
              Aucune séquence dans ce chapitre.
            </div>
          ) : (
            <ul className="list-unstyled d-flex flex-column gap-2">
              {visibleSequences.map((sequence) => (
                <li key={sequence.id}>
                  <Link
                    to={`/classeur/sequence/${sequence.id}${
                      isCours ? '' : '?tab=exercices'
                    }`}
                    className="card border-0 shadow-sm rounded-3 text-decoration-none text-reset"
                  >
                    <div className="card-body py-2 fw-semibold d-flex justify-content-between align-items-center gap-2">
                      <span>{sequence.name}</span>
                      {sequence.is_test && (
                        <span className="badge text-bg-warning text-dark">Version en test</span>
                      )}
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}