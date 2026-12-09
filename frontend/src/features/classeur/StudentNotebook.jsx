import { Link, useSearchParams } from 'react-router-dom';
import { useEffect, useState } from 'react';

export default function StudentNotebook() {
  const [searchParams] = useSearchParams();

  const [chapters, setChapters] = useState(null);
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
      .then((sequences) => {
        const chaptersById = new Map();

        for (const sequence of sequences) {
          chaptersById.set(sequence.chapter_id, {
            id: sequence.chapter_id,
            name: sequence.chapter_name,
          });
        }

        setChapters([...chaptersById.values()]);
      })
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

  return (
    <div className="container py-3 px-2">
      
      {/* 1. Fil d'Ariane tout en haut */}
      <div className="text-muted small fw-bold mb-3">
        {isCours ? 'Cours' : 'Exercices'}
      </div>

      {/* 2. Ligne de navigation : Retour (Gauche) et Bascule (Droite) */}
      <div className="d-flex justify-content-between align-items-center mb-4">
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
          {isCours ? '🎯 Exercices' : '📖 Cours'}
        </button>
      </div>

      {/* 3. Liste des chapitres */}
      <div className="d-flex flex-column gap-3 mt-4">
        {error ? (
          <div role="alert" className="text-danger">{error}</div>
        ) : chapters === null ? (
          <div role="status" className="text-muted">Chargement des chapitres…</div>
        ) : chapters.length === 0 ? (
          <div className="text-center text-muted mt-5">Aucun chapitre disponible.</div>
        ) : (
          chapters.map((chapter) => {
            return (
              <Link 
                key={chapter.id} 
                to={`/classeur/chapitre/${chapter.id}${
                  isCours ? '' : '?tab=exercices'
                }`}
                className="text-decoration-none"
              >
                <div 
                  className="card border-0 shadow-sm p-4 text-white"
                  style={{ 
                    backgroundColor: themeColor, 
                    borderRadius: '12px',
                    transition: 'transform 0.1s'
                  }}
                >
                  <h5 className="fw-bold mb-0">{chapter.name}</h5>
                </div>
              </Link>
            );
          })
        )}
      </div>
    </div>
  );
}