import { useState } from 'react';
import { Link } from 'react-router-dom';

export default function StudentNotebook() {
  const [activeTab, setActiveTab] = useState('cours');
  
  // DONNÉES FICTIVES EN DUR (Pour tester le design en attendant l'API)
  const [data, setData] = useState({ 
    level: 'Première', 
    chapters: [
      { id: 1, name: "Numération" },
      { id: 2, name: "Logique combinatoire" },
    ] 
  });

  const isCours = activeTab === 'cours';
  const themeColor = isCours ? '#6a1b9a' : '#1565c0';

  const toggleTab = () => {
    setActiveTab(isCours ? 'exercices' : 'cours');
  };

  return (
    <div className="container py-3 px-2">
      
      {/* 1. Fil d'Ariane tout en haut */}
      <div className="text-muted small fw-bold mb-3">
        {data.level} &gt; {isCours ? 'Cours' : 'Exercices'}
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
        {data.chapters.length === 0 ? (
          <div className="text-center text-muted mt-5">Aucun chapitre disponible.</div>
        ) : (
          data.chapters.map((chapter) => {
            return (
              <Link 
                key={chapter.id} 
                to={`/classeur/chapitre/${chapter.id}`} 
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