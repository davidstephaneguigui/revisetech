import { Link } from 'react-router-dom';

export default function StudentProgression() {
  // DONNÉES FICTIVES (Mock) en attendant l'API Django
  const mockStats = {
    globalScore: 15.5,
    quizzesDone: 12,
    chaptersProgress: [
      { id: 1, name: "Systèmes et conversions", done: 4, total: 5, color: "#7b1fa2" },
      { id: 2, name: "Logique combinatoire", done: 2, total: 6, color: "#1976d2" },
      { id: 3, name: "Énergie et puissance", done: 6, total: 6, color: "#00897b" }
    ],
    badges: [
      { id: 1, icon: "🥇", name: "Premier Quiz", unlocked: true },
      { id: 2, icon: "🔥", name: "Série de 3", unlocked: true },
      { id: 3, icon: "🧠", name: "Sans faute", unlocked: true },
      { id: 4, icon: "🚀", name: "Rapide", unlocked: false },
      { id: 5, icon: "🏆", name: "Chapitre 1", unlocked: false },
      { id: 6, icon: "⭐", name: "Assidu", unlocked: false }
    ]
  };

  return (
    <div className="container py-3 px-2">
      
      {/* 1. En-tête */}
      <div className="d-flex align-items-center gap-2 mb-4">
        <Link to="/" className="btn btn-outline-secondary btn-sm rounded-pill px-3">
          ← Retour
        </Link>
        <span className="text-muted small fw-bold">Espace Élève &gt; Progression</span>
      </div>

      {/* 2. Carte du Score Global */}
      <div 
        className="card border-0 shadow-sm text-white text-center p-4 mb-4" 
        style={{ background: 'linear-gradient(135deg, #1976d2, #0d47a1)', borderRadius: '16px' }}
      >
        <h5 className="fw-normal mb-1" style={{ fontSize: 'clamp(1rem, 2vw, 1.2rem)' }}>Score moyen</h5>
        <div className="display-4 fw-bold mb-2" style={{ fontSize: 'clamp(2.5rem, 6vw, 4rem)' }}>
          {mockStats.globalScore} <span style={{ fontSize: '0.5em', opacity: 0.7 }}>/ 20</span>
        </div>
        <p className="mb-0" style={{ fontSize: 'clamp(0.85rem, 1.5vw, 1rem)' }}>
          Sur {mockStats.quizzesDone} quiz réalisés
        </p>
      </div>

      {/* 3. Progression par Chapitre */}
      <h5 className="fw-bold mb-3 mt-4" style={{ fontSize: 'clamp(1.1rem, 2.5vw, 1.3rem)' }}>
        Maîtrise des chapitres
      </h5>
      <div className="d-flex flex-column gap-3 mb-5">
        {mockStats.chaptersProgress.map((chapter) => {
          const percentage = Math.round((chapter.done / chapter.total) * 100);
          return (
            <div key={chapter.id} className="card border-0 shadow-sm p-3" style={{ borderRadius: '12px' }}>
              <div className="d-flex justify-content-between align-items-end mb-2">
                <span className="fw-bold" style={{ fontSize: 'clamp(0.9rem, 2vw, 1.1rem)' }}>
                  {chapter.name}
                </span>
                <span className="text-muted small">{chapter.done} / {chapter.total}</span>
              </div>
              <div className="progress" style={{ height: '10px', borderRadius: '5px' }}>
                <div 
                  className="progress-bar" 
                  role="progressbar" 
                  style={{ width: `${percentage}%`, backgroundColor: chapter.color }}
                  aria-valuenow={percentage} 
                  aria-valuemin="0" 
                  aria-valuemax="100"
                ></div>
              </div>
            </div>
          );
        })}
      </div>

      {/* 4. Mes Badges */}
      <h5 className="fw-bold mb-3 mt-4" style={{ fontSize: 'clamp(1.1rem, 2.5vw, 1.3rem)' }}>
        Mes badges
      </h5>
      <div className="row g-3 mb-5">
        {mockStats.badges.map((badge) => (
          <div className="col-4" key={badge.id}>
            <div 
              className="card border-0 shadow-sm text-center py-3 h-100"
              style={{ 
                borderRadius: '12px',
                filter: badge.unlocked ? 'none' : 'grayscale(100%) opacity(0.5)',
                backgroundColor: badge.unlocked ? '#f3e5f5' : '#f8f9fa',
                border: badge.unlocked ? '2px solid #6a1b9a' : '2px solid transparent'
              }}
            >
              <div className="fs-1 mb-1" style={{ fontSize: 'clamp(1.5rem, 4vw, 2.5rem)' }}>
                {badge.icon}
              </div>
              <small className="fw-bold text-dark" style={{ fontSize: 'clamp(0.65rem, 1.5vw, 0.85rem)' }}>
                {badge.name}
              </small>
            </div>
          </div>
        ))}
      </div>

    </div>
  );
}