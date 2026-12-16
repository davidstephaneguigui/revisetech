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

async function fetchSuggestions(signal) {
  const response = await fetch('/eleve/api/suggestions/', {
    headers: { Accept: 'application/json' },
    signal,
  });

  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }

  return response.json();
}

/** La cloche des suggestions de l'arène, avec son reste à lire. */
export default function SuggestionBell() {
  const [suggestions, setSuggestions] = useState([]);
  const [isOpen, setIsOpen] = useState(false);

  useEffect(() => {
    const controller = new AbortController();

    fetchSuggestions(controller.signal).then(setSuggestions).catch(() => {});

    return () => controller.abort();
  }, []);

  const unreadCount = suggestions.filter((item) => !item.is_read).length;
  const readCount = suggestions.filter((item) => item.is_read).length;

  const markRead = async (suggestion) => {
    if (suggestion.is_read) {
      return;
    }

    try {
      const response = await fetch(
        `/eleve/api/suggestions/${suggestion.id}/read/`,
        {
          method: 'POST',
          headers: { 'X-CSRFToken': getCookie('csrftoken') },
          keepalive: true,
        },
      );

      if (!response.ok) {
        return;
      }

      const data = await response.json();

      if (data.updated > 0) {
        setSuggestions((current) =>
          current.map((item) =>
            item.id === suggestion.id ? { ...item, is_read: true } : item,
          ),
        );
      }
    } catch {
      // Leaving the page cancels the update; the next load reads the server.
    }
  };

  const clearRead = async () => {
    try {
      const response = await fetch('/eleve/api/suggestions/clear/', {
        method: 'POST',
        headers: { 'X-CSRFToken': getCookie('csrftoken') },
      });

      if (!response.ok) {
        return;
      }

      setSuggestions((current) => current.filter((item) => !item.is_read));
    } catch {
      // Le prochain chargement lira l'état du serveur.
    }
  };

  return (
    <>
      <button
        type="button"
        className="btn btn-light border-0 position-relative p-0"
        aria-label={
          unreadCount > 0
            ? `Suggestions, ${unreadCount} non lues`
            : 'Suggestions'
        }
        onClick={() => setIsOpen(true)}
      >
        <i
          className="bi bi-bell-fill"
          aria-hidden="true"
          style={{ color: '#1565c0', fontSize: '1rem' }}
        />
        {unreadCount > 0 && (
          <span className="position-absolute top-0 start-100 translate-middle badge rounded-pill text-bg-primary">
            {unreadCount}
          </span>
        )}
      </button>

      {isOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Suggestions de l'enseignant"
          className="position-fixed top-0 start-0 w-100 h-100 d-flex align-items-center justify-content-center p-3"
          style={{ backgroundColor: 'rgba(0, 0, 0, 0.45)', zIndex: 1050 }}
          onClick={() => setIsOpen(false)}
        >
          <div
            className="bg-white rounded-3 shadow p-3 w-100"
            style={{ maxWidth: '460px', maxHeight: '80vh', overflowY: 'auto' }}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="d-flex align-items-center justify-content-between mb-2">
              <h2 className="h6 fw-bold mb-0">Suggestions</h2>
              <div className="d-flex align-items-center gap-2">
                {readCount > 0 && (
                  <button
                    type="button"
                    className="btn btn-link btn-sm text-secondary p-0"
                    onClick={clearRead}
                  >
                    Effacer les lues
                  </button>
                )}
                <button
                  type="button"
                  className="btn-close"
                  aria-label="Fermer"
                  onClick={() => setIsOpen(false)}
                />
              </div>
            </div>

            {suggestions.length === 0 ? (
              <p className="text-muted small mb-0">
                Aucune suggestion pour le moment.
              </p>
            ) : (
              <ul className="list-unstyled mb-0">
                {suggestions.map((suggestion) => (
                  <li
                    key={suggestion.id}
                    className={`border-top py-2 px-2 ${
                      suggestion.is_read
                        ? 'text-muted bg-secondary-subtle rounded'
                        : ''
                    }`}
                  >
                    <div className="fw-semibold small">
                      {suggestion.activity_title}
                      {suggestion.is_read && (
                        <span className="badge text-bg-light border ms-2 fw-normal">
                          Lu
                        </span>
                      )}
                    </div>
                    <div className="small text-muted">
                      {suggestion.sequence_name} · {suggestion.teacher_name}
                    </div>
                    {suggestion.message && (
                      <p className="small mb-1">{suggestion.message}</p>
                    )}
                    <div className="d-flex align-items-center justify-content-between mt-2">
                      <span className="small text-muted">
                        {new Date(suggestion.created_at).toLocaleDateString('fr-FR')}
                      </span>
                      {suggestion.target === 'session' ? (
                        <Link
                          to={`/classeur/sequence/${suggestion.sequence_id}?session=${suggestion.session_id}`}
                          className={`btn btn-sm ${
                            suggestion.is_read ? 'btn-secondary' : 'btn-primary'
                          }`}
                          onClick={() => {
                            markRead(suggestion);
                            setIsOpen(false);
                          }}
                        >
                          Ouvrir la séance
                        </Link>
                      ) : suggestion.sequence_id
                        && ['QUIZ', 'EXERCISE', 'EVALUATION'].includes(suggestion.activity_type) ? (
                          <Link
                            to={`/classeur/sequence/${suggestion.sequence_id}/activite/${suggestion.activity_id}`}
                            className={`btn btn-sm ${
                              suggestion.is_read ? 'btn-secondary' : 'btn-primary'
                            }`}
                            onClick={() => {
                              markRead(suggestion);
                              setIsOpen(false);
                            }}
                          >
                            Ouvrir l&apos;exercice
                          </Link>
                        ) : (
                          <a
                            href={`/activite/${suggestion.activity_id}/`}
                            className={`btn btn-sm ${
                              suggestion.is_read
                                ? 'btn-outline-secondary'
                                : 'btn-outline-primary'
                            }`}
                            onClick={() => markRead(suggestion)}
                          >
                            Ouvrir l&apos;activité
                          </a>
                        )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </>
  );
}