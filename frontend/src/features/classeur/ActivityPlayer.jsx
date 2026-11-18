import { useParams, Link, useNavigate } from 'react-router-dom';
import SlideViewer from '../../shared/players/SlideViewer';
import QuizPlayer from '../../shared/players/QuizPlayer';

export default function ActivityPlayer() {
  const { chapterId, id } = useParams();
  const navigate = useNavigate();

  // Fonction de redirection infaillible vers le chapitre
  const handleActivityComplete = () => {
    navigate(`/classeur/chapitre/${chapterId}`);
  };

  // DONNÉES FICTIVES (Mock)
  const mockActivity = {
    id: id,
    title: id === '103' ? "Quiz : Les bases" : "Introduction aux systèmes",
    type: id === '103' ? 'quiz' : 'cours', 
    slides: [
      { title: "Bienvenue", content: "<p>Voici le contenu de ta leçon.</p>", image_url: null },
      { title: "Étape 2", content: "<p>Tu peux naviguer librement avec les barres en haut.</p>", image_url: null }
    ],
    questions: [
      { id: 1, text: "Quelle est la formule de la loi d'Ohm ?", choices: [{id: 1, text: "U = R x I"}, {id: 2, text: "E = mc²"}] }
    ]
  };

  return (
    <div className="container py-3 px-2">
      <div className="d-flex justify-content-between align-items-center mb-4">
        <Link to={`/classeur/chapitre/${chapterId}`} className="btn btn-outline-secondary btn-sm rounded-pill px-3">
          ← Retour
        </Link>
        <span className="badge bg-secondary">{mockActivity.title}</span>
      </div>

      <div className="mt-3">
        {mockActivity.type === 'quiz' ? (
          <QuizPlayer 
            questions={mockActivity.questions} 
            activityId={mockActivity.id} 
            onComplete={handleActivityComplete} // <-- On passe la fonction
          />
        ) : (
          <SlideViewer 
            slides={mockActivity.slides} 
            onComplete={handleActivityComplete} // <-- On passe la fonction
          />
        )}
      </div>
    </div>
  );
}