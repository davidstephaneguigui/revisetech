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

  const sections = [
    { key: 'cours', label: 'Apprendre', color: '#6a1b9a', tab: '' },
    {
      key: 'exercices',
      label: 'Pratiquer',
      color: '#1565c0',
      tab: '?tab=exercices',
    },
    {
      key: 'evaluations',
      label: 'Évaluations',
      color: '#f57f17',
      tab: '?tab=evaluations',
    },
  ];
  const requestedTab = searchParams.get('tab');
  const sectionKey =
    requestedTab === 'exercices' || requestedTab === 'evaluations'
      ? requestedTab
      : 'cours';
  const currentSection = sections.find(
    (section) => section.key === sectionKey
  );
  const themeColor = currentSection.color;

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
        {currentSection.label}
      </div>

      {/* 2. Ligne de navigation : Retour (Gauche) et Bascule (Droite) */}
      <div className="d-flex justify-content-between align-items-center mb-3">
        <Link to="/" className="btn btn-outline-secondary btn-sm rounded-pill px-3">
          ← Retour
        </Link>

        <div className="d-flex flex-wrap gap-2 justify-content-end">
          {sections.map((section) => {
            const isActive = section.key === currentSection.key;

            return (
              <Link
                key={section.key}
                to={`/classeur${section.tab}`}
                className="btn btn-sm rounded-pill px-3 fw-bold shadow-sm"
                style={{
                  backgroundColor: isActive ? section.color : 'white',
                  color: isActive ? 'white' : section.color,
                  border: `2px solid ${section.color}`,
                }}
              >
                {section.label}
              </Link>
            );
          })}
        </div>
      </div>

      {currentSection.key === 'exercices' && (
        <Link
          to="/defis"
          className="card border-0 shadow-sm rounded-3 text-decoration-none text-reset mb-3"
          style={{ borderLeft: '4px solid #d32f2f' }}
        >
          <div className="card-body py-2 d-flex align-items-center gap-3">
            <span className="fs-4 text-danger" aria-hidden="true">
              <Icon name="target" />
            </span>
            <div className="flex-grow-1">
              <div className="fw-semibold">Défis</div>
              <div className="small text-muted">
                Des exercices transversaux pour tester tes connaissances.
              </div>
            </div>
            <span className="text-danger" aria-hidden="true">→</span>
          </div>
        </Link>
      )}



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
                    to={`/classeur/sequence/${sequence.id}${currentSection.tab}`}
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