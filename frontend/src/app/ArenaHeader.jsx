import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import StudentProfileModal from './StudentProfileModal';
import SuggestionBell from './SuggestionBell';
import Icon from '../shared/Icon';

export default function ArenaHeader({ student = {} }) {
  const profileDialog = useRef(null);
  const profileButton = useRef(null);
  const menu = useRef(null);
  const menuButton = useRef(null);
  const nameParts = [student.firstName, student.lastName].map((part) => part?.trim()).filter(Boolean);
  const initials = (nameParts.map((part) => [...part][0]).join('')
    || [...(student.username || 'É')].slice(0, 2).join('')).toLocaleUpperCase('fr');
  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const [isProfileOpen, setIsProfileOpen] = useState(false);

  const toggleMenu = () => {
    if (profileDialog.current?.open) {
      profileDialog.current.close();
    }
    setIsMenuOpen((open) => !open);
  };
  const closeMenu = () => setIsMenuOpen(false);

  useEffect(() => {
    if (!isMenuOpen) {
      return undefined;
    }

    const handleOutsidePointer = (event) => {
      if (
        menu.current?.contains(event.target)
        || menuButton.current?.contains(event.target)
      ) {
        return;
      }
      setIsMenuOpen(false);
    };

    document.addEventListener('pointerdown', handleOutsidePointer, true);
    return () => document.removeEventListener(
      'pointerdown',
      handleOutsidePointer,
      true,
    );
  }, [isMenuOpen]);

  useEffect(() => {
    if (!isProfileOpen) {
      return undefined;
    }

    const handleOutsidePointer = (event) => {
      const dialog = profileDialog.current;
      if (!dialog) {
        return;
      }
      if (
        dialog.contains(event.target)
        || profileButton.current?.contains(event.target)
      ) {
        return;
      }
      if (dialog.open) {
        dialog.close();
      }
    };

    document.addEventListener('pointerdown', handleOutsidePointer, true);
    return () => document.removeEventListener(
      'pointerdown',
      handleOutsidePointer,
      true,
    );
  }, [isProfileOpen]);

  // Retrieve the CSRF token
  const getCookie = (name) => {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
      const cookies = document.cookie.split(';');
      for (let i = 0; i < cookies.length; i++) {
        const cookie = cookies[i].trim();
        if (cookie.substring(0, name.length + 1) === (name + '=')) {
          cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
          break;
        }
      }
    }
    return cookieValue;
  };

  // Secure logout (POST)
  const handleLogout = async (e) => {
    e.preventDefault();
    const csrfToken = getCookie('csrftoken');
    
    try {
      // Send the POST to the correct URL
      await fetch('/logout/', {
        method: 'POST',
        headers: {
          'X-CSRFToken': csrfToken,
          'Content-Type': 'application/json'
        }
      });
      // Redirect to the existing login page (without /accounts/)
      window.location.href = '/login/'; 
    } catch (error) {
      console.error("Erreur lors de la déconnexion", error);
      window.location.href = '/login/';
    }
  };
  
  return (
    <header
      className="bg-white shadow-sm position-relative z-3 mb-3"
      style={{ marginTop: '0.75rem' }}
    >
      <div
        className="d-flex justify-content-between align-items-center"
        style={{ padding: '0.75rem' }}
      >
        
        <div className="d-flex align-items-center gap-3">
          <button
            ref={menuButton}
            onClick={toggleMenu}
            aria-label={isMenuOpen ? 'Fermer le menu' : 'Ouvrir le menu'}
            aria-expanded={isMenuOpen}
            className="btn btn-light border-0 p-0 fs-5"
            style={{ lineHeight: 1 }}
          >
            {isMenuOpen ? <Icon name="close" /> : <Icon name="menu" />}
          </button>
          <Link to="/" className="text-decoration-none" onClick={closeMenu}>
            <h5 className="fw-bold mb-0" style={{ color: '#6a1b9a' }}>Revisetech</h5>
          </Link>
        </div>

        <div className="d-flex align-items-center gap-3">
          <SuggestionBell />
          <button
            ref={profileButton}
            type="button"
            aria-label="Mon profil"
            aria-haspopup="dialog"
            className="btn rounded-circle text-white fw-bold p-0"
            style={{
              width: '34px',
              height: '34px',
              fontSize: '0.9rem',
              backgroundColor: '#6a1b9a',
            }}
            onClick={(event) => {
              closeMenu();

              const button = event.currentTarget.getBoundingClientRect();
              const dialog = profileDialog.current;
              if (dialog.open) {
                dialog.close();
                return;
              }
              const top = button.bottom + 8;
              dialog.style.top = `${top}px`;
              dialog.style.right = 'max(1rem, calc((100% - 420px) / 2))';
              dialog.style.maxHeight = `calc(100dvh - ${top + 16}px)`;
              dialog.show();
              setIsProfileOpen(true);
            }}
          >
            {initials}
          </button>
        </div>
      </div>

      <StudentProfileModal
        dialogRef={profileDialog}
        onClose={() => {
          setIsProfileOpen(false);
          profileButton.current?.focus();
        }}
        student={student}
        name={nameParts.join(' ') || student.username || 'Élève'}
        initials={initials}
      />

      {isMenuOpen && (
        <div ref={menu} className="position-absolute w-100 bg-white shadow border-top border-bottom">
          <div className="d-flex flex-column p-3 gap-3">

            {/* Installer l'application */}
            <button
              type="button"
              onClick={closeMenu}
              data-pwa-install
              className="d-flex justify-content-between align-items-center border-bottom pb-2 bg-transparent border-0 w-100 text-start text-dark"
            >
              <span className="text-muted fw-bold">Installer l’application</span>
            </button>

            {/* Langue */}
            <div className="d-flex justify-content-between align-items-center border-bottom pb-2">
              <span className="text-muted fw-bold">Langue</span>
              <div>
                <a href="/i18n/setlang/?language=fr" className="btn btn-sm btn-outline-secondary me-1" onClick={closeMenu}>FR</a>
                <a href="/i18n/setlang/?language=en" className="btn btn-sm btn-outline-secondary" onClick={closeMenu}>EN</a>
              </div>
            </div>

            {/* Aide */}
            <a href="/help/" className="d-flex justify-content-between align-items-center border-bottom pb-2 text-decoration-none text-dark" onClick={closeMenu}>
              <span className="text-muted fw-bold">Aide</span>
              <span className="btn btn-light rounded-circle p-2 fs-5"><Icon name="help" /></span>
            </a>

            {/* Logout */}
            <a
              href="/accounts/logout/"
              onClick={handleLogout}
              className="d-flex justify-content-between align-items-center border-bottom pb-2 text-danger fw-bold text-decoration-none"
            >
              Déconnexion
            </a>

          </div>
        </div>
      )}
    </header>
  );
}