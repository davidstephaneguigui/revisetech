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
      url: "/classeur" // Lien interne React Router
    },
    {
      title: "Mes défis",
      icon: "🎯",
      color: "linear-gradient(135deg, #d32f2f, #b71c1c)", // Rouge
      url: "#" // En attente
    },
    {
      title: "Mes outils",
      icon: "🛠️",
      color: "linear-gradient(135deg, #00897b, #004d40)", // Sarcelle
      url: "#" // En attente
    },
    {
      title: "Ma progression",
      icon: "📊",
      color: "linear-gradient(135deg, #1976d2, #0d47a1)", // Bleu
      url: "#" // En attente
    }
  ];

  return (
    <div className="container py-3 px-2">
      
      {/* En-tête de bienvenue avec phrase d'accroche */}
      <div className="text-center mb-4">
        <h4 className="fw-bold mb-2">Bonjour {userData.firstName} !</h4>
        <p className="text-muted mb-2">Prêt pour tes révisions ?</p>
      </div>

      {/* La grille 2x2 - Espacement réduit (g-2) */}
      <div className="row g-2 justify-content-center">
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
                {/* Icône réduite */}
                <div className="fs-3 mb-1">{card.icon}</div>
                
                {/* Titre plus petit et sans gras */}
                <h6 className="fw-normal mb-0" style={{ fontSize: '0.9rem', letterSpacing: '-0.3px' }}>
                  {card.title}
                </h6>
              </div>
            </Link>
          </div>
        ))}
      </div>

      {/* Phrase de motivation en bas */}
      <div className="text-center mt-5 mb-3">
        <p className="fst-italic text-muted" style={{ fontSize: '0.85rem' }}>
          "Chaque petit pas compte. <br/> Mais à ton rythme !"
        </p>
      </div>

    </div>
  );
}