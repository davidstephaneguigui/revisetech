import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

export default function StudentHub() {
  const [userData, setUserData] = useState({
    firstName: 'Élève'
  });

  useEffect(() => {
    const dataScript = document.getElementById('student-hub-data');
    if (dataScript) {
      setUserData(JSON.parse(dataScript.textContent));
    }
  }, []);

  const cards = [
    {
      title: "Mon classeur",
      icon: "📚",
      color: "linear-gradient(135deg, #7b1fa2, #4a148c)", // Violet
      url: "/classeur"
    },
    {
      title: "Mes défis",
      icon: "🎯",
      color: "linear-gradient(135deg, #d32f2f, #b71c1c)", // Rouge
      url: "/defis"
    },
    {
      title: "Mes outils",
      icon: "🛠️",
      color: "linear-gradient(135deg, #00897b, #004d40)", // Sarcelle
      url: "/outils"
    },
    {
      title: "Ma progression",
      icon: "📊",
      color: "linear-gradient(135deg, #1976d2, #0d47a1)", // Bleu
      url: "/progression"
    }
  ];

  const lastSequenceTitle = userData.lastSequenceTitle?.trim();

  return (
    <main className="container mx-auto py-3 py-md-4 px-3" style={{ maxWidth: '540px' }}>
      <header className="text-center mb-4">
        <h1 className="h4 fw-bold mb-2">Bonjour {userData.firstName} !</h1>
        <p className="text-muted mb-0 mx-auto" style={{ maxWidth: '36ch', fontSize: '0.95rem' }}>
          {lastSequenceTitle ? (
            <>Dernière séquence travaillée : <strong>{lastSequenceTitle}</strong>.</>
          ) : (
            'Prêt pour tes révisions ? Choisis une rubrique pour commencer.'
          )}
        </p>
      </header>

      <div className="row g-3 justify-content-center">
        {cards.map((card, index) => (
          <div className="col-6" key={index}>
            <Link 
              to={card.url} 
              className="text-decoration-none"
              style={{ display: 'block', height: '100%' }}
            >
              <div 
                className="card border-0 h-100 text-white text-center py-3 px-1 shadow-sm hub-card" 
                style={{ 
                  background: card.color, 
                  borderRadius: '16px',
                  transition: 'transform 0.2s, box-shadow 0.2s',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'center',
                  alignItems: 'center',
                  aspectRatio: '1 / 1'
                }}
              >
                {/* Icône : Taille fluide */}
                <div className="mb-2" style={{ fontSize: 'clamp(1.5rem, 4vw, 3rem)' }}>
                  {card.icon}
                </div>
                
                {/* Titre : Taille fluide et en GRAS */}
                <h6 
                  className="fw-bold mb-0 px-2" 
                  style={{ 
                    fontSize: 'clamp(1.125rem, 2vw, 1.3rem)', 
                    letterSpacing: '-0.3px',
                    lineHeight: '1.1'
                  }}
                >
                  {card.title}
                </h6>
              </div>
            </Link>
          </div>
        ))}
      </div>

      <p className="text-center fst-italic text-muted small mt-4 mb-0">
        Chaque petit pas compte. À ton rythme !
      </p>
    </main>
  );
}
