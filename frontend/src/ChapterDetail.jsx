import { useParams, Link } from 'react-router-dom';

export default function ChapterDetail() {
  // On récupère l'ID du chapitre depuis l'URL
  const { chapterId } = useParams();

  // DONNÉES FICTIVES (Mock)
  const mockData = {
    chapterName: "Systèmes et conversions",
    activities: [
      { id: 101, type: 'cours', title: "Introduction aux systèmes", isDone: true },
      { id: 102, type: 'cours', title: "Les unités de mesure", isDone: false },
      { id: 103, type: 'quiz', title: "Quiz : Les bases", isDone: false },
      { id: 104, type: 'tp', title: "TP : Mesure de tension", isDone: false }
    ]
  };

  const getIcon = (type) => {
    switch(type) {
      case 'cours': return '📖';
      case 'quiz': return '🎯';
      case 'tp': return '🛠️';
      default: return '📄';
    }
  };

  return (
    <div className="container py-3 px-2">
      
      {/* Fil d'Ariane */}
      <div className="text-muted small fw-bold mb-3">
        Première &gt; Cours &gt; {mockData.chapterName}
      </div>

      {/* Bouton Retour vers le Classeur */}
      <div className="d-flex justify-content-between align-items-center mb-4">
        <Link to="/classeur" className="btn btn-outline-secondary btn-sm rounded-pill px-3">
          ← Retour
        </Link>
      </div>

      {/* Titre du chapitre */}
      <h4 className="fw-bold mb-4">{mockData.chapterName}</h4>

      {/* Liste des activités */}
      <div className="d-flex flex-column gap-3">
        {mockData.activities.map((activity) => (
          <div key={activity.id} className="card border-0 shadow-sm p-3 d-flex flex-row align-items-center justify-content-between"
            style={{ borderRadius: '12px' }}>
            
            {/* Partie gauche : Icône et Texte */}
            <div className="d-flex align-items-center gap-3">
              <span className="fs-3">{getIcon(activity.type)}</span>
              <div>
                <h6 className="fw-bold mb-0">{activity.title}</h6>
                <small className="text-muted text-capitalize">{activity.type}</small>
              </div>
            </div>
            
            {/* Partie droite : Le bouton d'action avec l'URL exacte attendue */}
            <Link 
              to={`/classeur/chapitre/${chapterId}/activite/${activity.id}`} 
              className="btn btn-sm btn-light rounded-pill px-3"
            >
              {activity.isDone ? '✅ Revoir' : '▶️ Ouvrir'}
            </Link>
            
          </div>
        ))}
      </div>
    </div>
  );
}