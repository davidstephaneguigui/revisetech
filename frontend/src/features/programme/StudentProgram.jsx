import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

function getCookie(name) {
  const cookies = document.cookie ? document.cookie.split(';') : [];

  for (const cookie of cookies) {
    const trimmed = cookie.trim();
    if (trimmed.startsWith(`${name}=`)) {
      return decodeURIComponent(trimmed.slice(name.length + 1));
    }
  }

  return null;
}

async function fetchProgram(signal) {
  const response = await fetch('/eleve/api/programme/', {
    headers: { Accept: 'application/json' },
    signal,
  });

  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }

  return response.json();
}

/** Display the student's programme, ordered, with a separate waiting list. */
export default function StudentProgram() {
  const [sequences, setSequences] = useState(null);
  const [error, setError] = useState('');
  const [draggedId, setDraggedId] = useState(null);
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    const controller = new AbortController();

    fetchProgram(controller.signal)
      .then(setSequences)
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Impossible de charger le programme.');
        }
      });

    return () => controller.abort();
  }, []);

  const refresh = async () => {
    try {
      setSequences(await fetchProgram());
    } catch {
      setError('Impossible de recharger le programme.');
    }
  };

  const saveOrder = async (ordered) => {
    setIsSaving(true);
    setError('');

    try {
      const response = await fetch('/eleve/api/programme/order/', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCookie('csrftoken'),
        },
        body: JSON.stringify({ sequences: ordered.map((item) => item.id) }),
      });

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
    } catch {
      setError("L'ordre n'a pas pu être enregistré.");
      await refresh();
    } finally {
      setIsSaving(false);
    }
  };

  const togglePostponed = async (sequence, postponed) => {
    setIsSaving(true);
    setError('');

    try {
      const response = await fetch(
        `/eleve/api/programme/${sequence.id}/postpone/`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken'),
          },
          body: JSON.stringify({ postponed }),
        },
      );

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      await refresh();
    } catch {
      setError("Le changement n'a pas pu être enregistré.");
    } finally {
      setIsSaving(false);
    }
  };

  const drop = (event, targetId) => {
    event.preventDefault();

    if (draggedId === null || draggedId === targetId || sequences === null) {
      return;
    }

    const active = sequences.filter((item) => !item.is_postponed);
    const postponed = sequences.filter((item) => item.is_postponed);
    const dragged = active.find((item) => item.id === draggedId);

    if (!dragged) {
      return;
    }

    const rect = event.currentTarget.getBoundingClientRect();
    const after = event.clientY > rect.top + rect.height / 2;
    const without = active.filter((item) => item.id !== draggedId);
    const targetIndex = without.findIndex((item) => item.id === targetId);

    if (targetIndex === -1) {
      return;
    }

    without.splice(after ? targetIndex + 1 : targetIndex, 0, dragged);

    const ordered = [...without, ...postponed];
    setSequences(ordered);
    saveOrder(ordered);
  };

  const active = (sequences ?? []).filter((item) => !item.is_postponed);
  const postponed = (sequences ?? []).filter((item) => item.is_postponed);

  return (
    <main className="container py-3 px-3" style={{ maxWidth: '540px' }}>
      <Link to="/" className="btn btn-outline-secondary btn-sm rounded-pill mb-3">
        ← Retour
      </Link>
      <h1 className="h4 fw-bold mb-1">Programme</h1>
      <p className="text-muted small mb-4">
        Glisse les séquences pour choisir ton ordre ; il vaut aussi pour Cours
        et Exercices.
      </p>

      {error && <p role="alert" className="text-danger small">{error}</p>}

      {sequences === null && !error && (
        <p role="status" className="text-muted">Chargement du programme…</p>
      )}

      {sequences !== null && active.length === 0 && postponed.length === 0 && (
        <p className="text-muted">Aucune séquence au programme.</p>
      )}

      {active.length > 0 && (
        <ul className="list-unstyled mb-2">
          {active.map((sequence) => (
            <li
              key={sequence.id}
              draggable={!isSaving}
              onDragStart={() => setDraggedId(sequence.id)}
              onDragEnd={() => setDraggedId(null)}
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => drop(event, sequence.id)}
              className={`card shadow-sm border-0 rounded-3 mb-2 ${
                draggedId === sequence.id ? 'opacity-50' : ''
              }`}
            >
              <div className="card-body py-2">
                <div className="d-flex align-items-center gap-2">
                  <span className="text-muted" aria-hidden="true">⠿</span>
                  <span className="fw-semibold">{sequence.name}</span>
                  <span className="ms-auto small text-uppercase text-muted">
                    {sequence.chapter_name}
                  </span>
                </div>
                <label
                  className="d-flex align-items-center justify-content-end gap-1 mt-1 mb-0 fst-italic"
                  style={{ color: '#e65100', fontSize: '0.75rem' }}
                >
                  <input
                    type="checkbox"
                    className="form-check-input mt-0"
                    style={{ accentColor: '#e65100' }}
                    checked={false}
                    disabled={isSaving}
                    onChange={() => togglePostponed(sequence, true)}
                  />
                  Mettre en attente
                </label>
              </div>
            </li>
          ))}
        </ul>
      )}

      {sequences !== null && active.length === 0 && postponed.length > 0 && (
        <p className="text-muted">Aucune séquence active.</p>
      )}

      {postponed.length > 0 && (
        <details className="mt-4">
          <summary className="text-muted fw-semibold">
            En attente ({postponed.length})
          </summary>
          <ul className="list-unstyled mt-2 mb-0">
            {postponed.map((sequence) => (
              <li
                key={sequence.id}
                className="card border-0 bg-light rounded-3 mb-2"
              >
                <div className="card-body py-2">
                  <div className="d-flex align-items-center gap-2">
                    <span className="fw-semibold">{sequence.name}</span>
                    <span className="ms-auto small text-uppercase text-muted">
                      {sequence.chapter_name}
                    </span>
                  </div>
                  <label
                    className="d-flex align-items-center justify-content-end gap-1 mt-1 mb-0 fst-italic"
                    style={{ color: '#1565c0', fontSize: '0.75rem' }}
                  >
                    <input
                      type="checkbox"
                      className="form-check-input mt-0"
                      style={{ accentColor: '#1565c0' }}
                      checked={false}
                      disabled={isSaving}
                      onChange={() => togglePostponed(sequence, false)}
                    />
                    Remettre au programme
                  </label>
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}
    </main>
  );
}