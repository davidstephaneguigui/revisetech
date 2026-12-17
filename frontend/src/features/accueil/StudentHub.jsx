import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import Icon from '../../shared/Icon';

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
      title: "Cours et TP",
      icon: <Icon name="book-open" />,
      color: "linear-gradient(135deg, #7b1fa2, #4a148c)", // Violet
      url: "/classeur"
    },
    {
      title: "Exercices et Quiz",
      icon: <Icon name="pencil" />,
      color: "linear-gradient(135deg, #1976d2, #0d47a1)", // Bleu
      url: "/classeur?tab=exercices"
    },
    {
      title: "Évaluations",
      icon: <Icon name="clipboard" />,
      color: "linear-gradient(135deg, #f9a825, #f57f17)", // Ambre
      url: "/classeur?tab=evaluations"
    },
    {
      title: "Défis",
      icon: <Icon name="target" />,
      color: "linear-gradient(135deg, #d32f2f, #b71c1c)", // Rouge
      url: "/defis"
    },
    {
      title: "Progression",
      icon: <Icon name="folder" />,
      color: "linear-gradient(135deg, #00897b, #004d40)", // Sarcelle
      url: "/progression"
    },
    {
      title: "Outils",
      icon: <Icon name="toolbox" />,
      color: "linear-gradient(135deg, #ef6c00, #e65100)", // Orange
      url: "/outils"
    },
    {
      title: "Score",
      icon: <Icon name="chart" />,
      color: "linear-gradient(135deg, #388e3c, #1b5e20)", // Vert
      url: "/score"
    }
  ];

  const lastSequenceTitle = userData.lastSequenceTitle?.trim();

  return (
    <main className="hub-page px-3 py-3 py-md-4">
      <header className="text-center mb-4">
        <h1 className="h4 fw-bold mb-2">Bonjour {userData.firstName} !</h1>
        <p className="text-muted mb-0 mx-auto" style={{ maxWidth: '36ch', fontSize: '0.95rem' }}>
          {lastSequenceTitle ? (
            <>Dernière séquence travaillée : <strong>{lastSequenceTitle}</strong>.</>
          ) : (
            'Choisis une rubrique.'
          )}
        </p>
      </header>

      <div className="hub-grid">
        {cards.map((card, index) => (
          <div key={index}>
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
                  aspectRatio: '4 / 3'
                }}
              >
                {/* Icône : Taille fluide */}
                <div className="mb-2" style={{ fontSize: 'clamp(1.5rem, 4vw, 3rem)' }}>
                  {card.icon}
                </div>
                
                {/* Titre : fluide, une taille en moins et graisse normale */}
                <h6
                  className="fw-normal mb-0 px-2"
                  style={{
                    fontSize: 'clamp(0.95rem, 1.6vw, 1.05rem)',
                    lineHeight: '1.1',
                    maxWidth: '100%',
                    overflowWrap: 'break-word'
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
        Va à ton rythme !
      </p>
      <p className="text-center fst-italic text-muted small mt-2 mb-0">
        Chaque petit pas compte.
      </p>
    </main>
  );
}
