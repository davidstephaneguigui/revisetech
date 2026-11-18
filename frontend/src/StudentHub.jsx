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
      url: "#"
    },
    {
      title: "Mes outils",
      icon: "🛠️",
      color: "linear-gradient(135deg, #00897b, #004d40)", // Sarcelle
      url: "#"
    },
    {
      title: "Ma progression",
      icon: "📊",
      color: "linear-gradient(135deg, #1976d2, #0d47a1)", // Bleu
      url: "#"
    }
  ];

  return (
    <div className="container py-3 px-2">
      
      {/* En-tête de bienvenue */}
      <div className="text-center mb-4">
        <h4 className="fw-bold mb-2" style={{ fontSize: 'clamp(1.2rem, 3vw, 2rem)' }}>
          Bonjour {userData.firstName} !
        </h4>
        <p className="text-muted small mb-0" style={{ fontSize: 'clamp(0.85rem, 1.5vw, 1.1rem)' }}>
          Prêt à apprendre quelque chose de nouveau aujourd'hui ?
        </p>
      </div>

      {/* LA GRILLE : Limitation de la largeur max à 600px pour les grands écrans */}
      <div 
        className="row g-2 g-md-3 justify-content-center mx-auto" 
        style={{ maxWidth: '600px' }}
      >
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
                    fontSize: 'clamp(0.9rem, 2vw, 1.3rem)', 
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

      {/* Phrase de motivation en bas */}
      <div className="text-center mt-5 mb-3">
        <p className="fst-italic text-muted" style={{ fontSize: 'clamp(0.8rem, 1.5vw, 1rem)' }}>
          "Chaque petit pas compte. <br/> Mais à ton rythme !"
        </p>
      </div>

    </div>
  );
}