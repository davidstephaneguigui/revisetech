import { useState } from 'react';
import { Link } from 'react-router-dom';

export default function ArenaHeader({ userInitials = "JD" }) {
  const [isMenuOpen, setIsMenuOpen] = useState(false);

  const toggleMenu = () => setIsMenuOpen(!isMenuOpen);
  const closeMenu = () => setIsMenuOpen(false);

  // Fonction pour récupérer le CSRF Token de Django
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

  // Fonction de déconnexion sécurisée (POST)
  const handleLogout = async (e) => {
    e.preventDefault(); // Empêche le lien de recharger la page bêtement
    const csrfToken = getCookie('csrftoken');
    
    try {
      await fetch('/accounts/logout/', {
        method: 'POST',
        headers: {
          'X-CSRFToken': csrfToken,
          'Content-Type': 'application/json'
        }
      });
      // Une fois déconnecté, on redirige vers la page d'accueil ou de login Django
      window.location.href = '/login/'; 
    } catch (error) {
      console.error("Erreur lors de la déconnexion", error);
      // En cas d'erreur, on force le rechargement vers l'URL de logout
      window.location.href = '/accounts/logout/';
    }
  };

  return (
    <header className="bg-white shadow-sm position-relative z-3 mb-3">
      {/* La barre supérieure (Burger + Logo + Profil) */}
      <div className="d-flex justify-content-between align-items-center p-3">
        
        {/* Côté gauche : Burger + Logo */}
        <div className="d-flex align-items-center gap-3">
          <button 
            onClick={toggleMenu} 
            className="btn btn-light border-0 p-1 fs-3"
            style={{ lineHeight: 1 }}
          >
            {isMenuOpen ? '✕' : '☰'}
          </button>
          <Link to="/" className="text-decoration-none" onClick={closeMenu}>
            <h4 className="fw-bold mb-0" style={{ color: '#6a1b9a' }}>Revisetech</h4>
          </Link>
        </div>

        {/* Côté droit : Initiales de l'élève */}
        <Link 
          to="/profil"
          onClick={closeMenu}
          className="rounded-circle text-white d-flex justify-content-center align-items-center fw-bold text-decoration-none"
          style={{ width: '40px', height: '40px', backgroundColor: '#6a1b9a' }}
        >
          {userInitials}
        </Link>
      </div>

      {/* Le Menu déroulant (Drawer) */}
      {isMenuOpen && (
        <div className="position-absolute w-100 bg-white shadow border-top border-bottom">
          <div className="d-flex flex-column p-3 gap-3">
            
            {/* Langue (balise <a> classique pour sortir de React) */}
            <div className="d-flex justify-content-between align-items-center border-bottom pb-2">
              <span className="text-muted fw-bold">Langue</span>
              <div>
                <a href="/i18n/setlang/?language=fr" className="btn btn-sm btn-outline-secondary me-1" onClick={closeMenu}>FR</a>
                <a href="/i18n/setlang/?language=en" className="btn btn-sm btn-outline-secondary" onClick={closeMenu}>EN</a>
              </div>
            </div>

            {/* Notifications (si la page n'existe pas encore côté Django, on met un #) */}
            <a href="#" onClick={(e) => { e.preventDefault(); alert("Les notifications arrivent bientôt !"); }} className="d-flex justify-content-between align-items-center border-bottom pb-2 text-decoration-none text-dark">
              <span className="text-muted fw-bold">Notifications</span>
              <span className="btn btn-light rounded-circle p-2 fs-5">🔔</span>
            </a>

            {/* Aide (balise <a> classique pour charger la page Django) */}
            <a href="/help/" className="d-flex justify-content-between align-items-center border-bottom pb-2 text-decoration-none text-dark">
              <span className="text-muted fw-bold">Aide</span>
              <span className="btn btn-light rounded-circle p-2 fs-5">❓</span>
            </a>

            {/* Déconnexion (bouton qui déclenche la fonction POST) */}
            <div className="d-flex justify-content-between align-items-center pt-2">
              <a 
                href="/accounts/logout/" 
                onClick={handleLogout} 
                className="text-danger fw-bold text-decoration-none"
              >
                Déconnexion
              </a>
            </div>

          </div>
        </div>
      )}
    </header>
  );
}