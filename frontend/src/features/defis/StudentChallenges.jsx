import { Link, useNavigate, useParams } from 'react-router-dom';
import QuizPlayer from '../../shared/players/QuizPlayer';

const challenges = [
  {
    id: 'numeration',
    label: 'Défi du jour',
    icon: '🎯',
    title: 'Numération binaire',
    difficulty: 'Facile',
    questions: [
      { text: 'Quelle est la valeur décimale de 1010₂ ?', options: ['8', '10', '12'], correct: 1 },
      { text: 'Comment écrit-on 7 en binaire ?', options: ['101', '110', '111'], correct: 2 },
      { text: 'Combien de valeurs différentes peut-on coder sur 4 bits ?', options: ['16', '8', '4'], correct: 0 },
    ],
  },
  {
    id: 'logique',
    label: 'Quiz de révision',
    icon: '🧩',
    title: 'Logique combinatoire',
    difficulty: 'Intermédiaire',
    questions: [
      { text: 'Quand la sortie d’une porte ET à deux entrées vaut-elle 1 ?', options: ['Une seule entrée vaut 1', 'Les deux entrées valent 1', 'Les deux entrées valent 0'], correct: 1 },
      { text: 'Que renvoie une porte NON si son entrée vaut 1 ?', options: ['1', '2', '0'], correct: 2 },
      { text: 'Que renvoie une porte OU avec les entrées 0 et 0 ?', options: ['0', '1', '2'], correct: 0 },
      { text: 'Que renvoie une porte OU exclusif avec les entrées 1 et 1 ?', options: ['1', '0', '2'], correct: 1 },
    ],
  },
  {
    id: 'electricite',
    label: 'Quiz express',
    icon: '⚡',
    title: 'Les bases de l’électricité',
    difficulty: 'Facile',
    questions: [
      { text: 'Quelle formule exprime la loi d’Ohm ?', options: ['U = R × I', 'U = R + I', 'U = I / R'], correct: 0 },
      { text: 'Quelle tension obtient-on avec une résistance de 10 Ω traversée par un courant de 0,5 A ?', options: ['20 V', '5 V', '10,5 V'], correct: 1 },
    ],
  },
];

export default function StudentChallenges() {
  return (
    <main className="container py-3 px-2 mx-auto" style={{ maxWidth: '720px' }}>
      <Link to="/" className="btn btn-outline-secondary btn-sm rounded-pill px-3 mb-4">
        ← Accueil
      </Link>
      <h1 className="h2 fw-bold mb-2">Mes défis</h1>
      <p className="text-muted mb-4">Choisis un quiz pour tester tes connaissances.</p>
      <ul className="list-unstyled d-grid gap-3">
        {challenges.map((challenge) => (
          <li key={challenge.id}>
            <Link
              to={`/defis/quiz/${challenge.id}`}
              className="card shadow-sm border-top-0 border-end-0 border-bottom-0 border-start border-danger border-4 rounded-3 px-3 py-3 text-decoration-none text-body"
            >
              <div className="d-flex align-items-center gap-3">
                <span className="fs-3" aria-hidden="true">{challenge.icon}</span>
                <div className="flex-grow-1">
                  <div className="small fw-semibold text-danger">{challenge.label}</div>
                  <h2 className="h5 fw-bold mb-1">{challenge.title}</h2>
                  <div className="small text-muted">
                    {challenge.questions.length} questions · {challenge.difficulty}
                  </div>
                </div>
                <span className="text-danger fs-5" aria-hidden="true">→</span>
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}

export function ChallengeQuiz() {
  const { id } = useParams();
  const navigate = useNavigate();
  const challenge = challenges.find((item) => item.id === id);

  if (!challenge) {
    return (
      <main className="container py-3">
        <h1 className="h3">Défi introuvable</h1>
        <Link to="/defis" className="btn btn-outline-secondary rounded-pill">
          ← Mes défis
        </Link>
      </main>
    );
  }

  const questions = challenge.questions.map((question, index) => ({
    id: index + 1,
    text: question.text,
    choices: question.options.map((text, option) => ({ id: option + 1, text })),
  }));

  function scoreAnswers(answers) {
    const score = challenge.questions.filter((question, index) => (
      answers[index + 1] === question.correct + 1
    )).length;
    return { score, max_score: questions.length };
  }

  return (
    <main className="container py-3 px-2 mx-auto" style={{ maxWidth: '720px' }}>
      <Link to="/defis" className="btn btn-outline-secondary btn-sm rounded-pill px-3 mb-4">
        ← Mes défis
      </Link>
      <h1 className="h2 fw-bold mb-3">{challenge.title}</h1>
      <QuizPlayer
        key={id}
        questions={questions}
        scoreAnswers={scoreAnswers}
        onComplete={() => navigate('/defis')}
        completionLabel="Retour aux défis"
      />
    </main>
  );
}
