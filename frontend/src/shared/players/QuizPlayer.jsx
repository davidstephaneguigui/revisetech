import { useState, useEffect } from 'react';

export default function QuizPlayer({
  questions: propsQuestions,
  activityId: propsActivityId,
  onComplete,
  completionLabel = 'Retour au chapitre',
}) {
  const [questions, setQuestions] = useState([]);
  const [activityId, setActivityId] = useState(null);
  const [currentQuestionIndex, setCurrentQuestionIndex] = useState(0);
  const [answers, setAnswers] = useState({});
  const [isFinished, setIsFinished] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [result, setResult] = useState({ score: 0, max_score: 0, feedback: [] });

  useEffect(() => {
    if (propsQuestions) {
      setQuestions(propsQuestions);
    } else {
      const dataScript = document.getElementById('quiz-data');
      if (dataScript) {
        setQuestions(JSON.parse(dataScript.textContent));
      }
    }

    if (propsActivityId) {
      setActivityId(propsActivityId);
    } else {
      const rootElement = document.getElementById('react-quiz-root');
      if (rootElement) {
        setActivityId(rootElement.dataset.activityId);
      }
    }
  }, [propsQuestions, propsActivityId]);

  const handleChoiceSelect = (questionId, choiceId) => {
    setAnswers(prev => ({ ...prev, [questionId]: choiceId }));
  };

  const handleTextChange = (questionId, value) => {
    setAnswers(prev => ({ ...prev, [questionId]: value }));
  };

    const handleOrderWordSelect = (questionId, itemIndex) => {
    setAnswers((prev) => {
      const selected = Array.isArray(prev[questionId]) ? prev[questionId] : [];
      if (selected.includes(itemIndex)) {
        return prev;
      }
      return { ...prev, [questionId]: [...selected, itemIndex] };
    });
  };

  const handleOrderWordRemove = (questionId, position) => {
    setAnswers((prev) => {
      const selected = Array.isArray(prev[questionId]) ? prev[questionId] : [];
      return {
        ...prev,
        [questionId]: selected.filter((_, index) => index !== position),
      };
    });
  };

  const handleBlankChange = (questionId, index, value) => {
    setAnswers((prev) => {
      const current = Array.isArray(prev[questionId]) ? prev[questionId] : [];
      const next = [...current];
      next[index] = value;
      return { ...prev, [questionId]: next };
    });
  };

  const hasAnswered = (question) => {
    const answer = answers[question.id];
    if (question.question_type === 'WRITTEN') {
      return typeof answer === 'string' && answer.trim().length > 0;
    }
    if (question.question_type === 'ORDER_WORDS') {
      return Array.isArray(answer) && answer.length === question.items.length;
    }
    if (question.question_type === 'FILL_BLANK') {
      return (
        Array.isArray(answer)
        && answer.length === question.blank_count
        && answer.every(
          (value) => typeof value === 'string' && value.trim().length > 0,
        )
      );
    }
    if (question.question_type === 'POSITION_SLOTS') {
      return (
        Array.isArray(answer)
        && answer.length === question.positions.length
        && answer.every(
          (value) => typeof value === 'string' && value.trim().length > 0,
        )
      );
    }
    return Boolean(answer);
  };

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

  const handleSubmit = async () => {
    setIsSubmitting(true);
    const csrfToken = getCookie('csrftoken');

    try {
      const submittedAnswers = {};
      for (const question of questions) {
        const answer = answers[question.id];
        if (question.question_type === 'ORDER_WORDS' && Array.isArray(answer)) {
          submittedAnswers[question.id] = answer.map(
            (index) => question.items[index],
          );
        } else if (answer !== undefined) {
          submittedAnswers[question.id] = answer;
        }
      }

      const response = await fetch(`/eleve/api/quiz/${activityId}/submit/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
        body: JSON.stringify({ answers: submittedAnswers })
      });
      
      const data = await response.json();
      
      if (data.status === 'success') {
        setResult({ score: data.score, max_score: data.max_score, feedback: data.feedback || [] });
        setIsFinished(true);
      } else {
        alert(data.message || "Une erreur est survenue lors de l'envoi du quiz.");
      }
    } catch (error) {
      console.error("Erreur réseau", error);
      alert("Erreur de connexion au serveur.");
    } finally {
      setIsSubmitting(false);
    }
  };

  if (questions.length === 0) return <div className="text-center p-5">Chargement du quiz...</div>;

  if (isFinished) {
    const percentage = (result.score / result.max_score) * 100;
    const scoreColor = percentage >= 70 ? 'text-success' : (percentage >= 50 ? 'text-warning' : 'text-danger');
    
    return (
      <div className="card shadow-sm border-0 p-5 text-center" style={{ borderRadius: '12px' }}>
        <h2 className="fw-bold mb-4">Quiz terminé !</h2>
        <div className={`display-1 fw-bold ${scoreColor} mb-3`}>
          {result.score} / {result.max_score}
        </div>
        <p className="text-muted mb-4">Ton score a bien été enregistré.</p>

        {result.feedback?.length > 0 && (
          <div className="text-start mb-4">
            <h3 className="h6 fw-bold text-muted text-uppercase mb-2">Commentaires</h3>
            <ul className="list-unstyled d-flex flex-column gap-2 mb-0">
              {result.feedback.map((item) => {
                const question = questions.find((candidate) => candidate.id === item.question_id);
                if (!question) return null;
                return (
                  <li key={item.question_id} className="border rounded-3 px-3 py-2 bg-light">
                    <div className="small fw-semibold mb-1">{question.text}</div>
                    <div className="small text-muted">{item.feedback}</div>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
        
        <div className="d-flex justify-content-center gap-3">
           <button 
             onClick={onComplete} // <-- Uses the onComplete prop
             className="btn btn-primary rounded-pill px-4"
             style={{ backgroundColor: '#6a1b9a', borderColor: '#6a1b9a' }}
           >
             {completionLabel}
           </button>
        </div>
      </div>
    );
  }

  const currentQuestion = questions[currentQuestionIndex];

  const orderAnswer = Array.isArray(answers[currentQuestion.id])
    ? answers[currentQuestion.id]
    : [];

  const blankAnswer = Array.isArray(answers[currentQuestion.id])
    ? answers[currentQuestion.id]
    : [];  

  return (
    <div className="card shadow-sm border-0 p-4" style={{ borderRadius: '12px' }}>
      <div className="d-flex justify-content-between align-items-center mb-4">
        <h5 className="fw-bold text-muted mb-0">Question {currentQuestionIndex + 1} / {questions.length}</h5>
      </div>

      <div
        className="rounded-3 p-3 p-md-4 mb-4"
        style={{
          backgroundColor: '#f8f5ff',
          borderLeft: '4px solid #6a1b9a',
          fontSize: '1.05rem',
          lineHeight: 1.55,
        }}
      >
      {currentQuestion.question_type !== 'FILL_BLANK' && (
        <h4 className="fw-bold mb-3">{currentQuestion.text}</h4>
      )}

      {currentQuestion.question_type === 'ORDER_WORDS' ? (
        <div className="mb-4">
          <div
            className="d-flex flex-wrap gap-2 mb-3 p-3 border rounded-3 bg-light"
            style={{ minHeight: '60px' }}
          >
            {orderAnswer.length === 0 && (
              <span className="text-muted small">
                Clique sur les mots dans le bon ordre.
              </span>
            )}
            {orderAnswer.map((itemIndex, position) => (
              <button
                key={`${itemIndex}-${position}`}
                type="button"
                className="btn btn-primary rounded-pill"
                onClick={() => handleOrderWordRemove(currentQuestion.id, position)}
                disabled={isSubmitting}
              >
                {currentQuestion.items[itemIndex]}
              </button>
            ))}
          </div>
          <div className="d-flex flex-wrap gap-2">
            {currentQuestion.items.map((word, index) => (
              <button
                key={index}
                type="button"
                className="btn btn-outline-secondary rounded-pill"
                onClick={() => handleOrderWordSelect(currentQuestion.id, index)}
                disabled={orderAnswer.includes(index) || isSubmitting}
              >
                {word}
              </button>
            ))}
          </div>
        </div>
      ) : currentQuestion.question_type === 'FILL_BLANK' ? (
        <div className="mb-2 fw-semibold lh-lg">
          {currentQuestion.text.split('___').map((part, index, parts) => (
            <span
              key={index}
              className="d-inline-flex align-items-center flex-wrap gap-2 me-2"
            >
              <span>{part}</span>
              {index < parts.length - 1 && (
                <input
                  type="text"
                  inputMode={currentQuestion.input_mode === 'numeric' ? 'numeric' : 'text'}
                  className="form-control d-inline-block text-center"
                  style={{ width: '8rem' }}
                  value={blankAnswer[index] || ''}
                  onChange={(event) =>
                    handleBlankChange(
                      currentQuestion.id,
                      index,
                      event.target.value,
                    )
                  }
                  disabled={isSubmitting}
                  aria-label={`Trou ${index + 1}`}
                />
              )}
            </span>
          ))}
        </div>
      ) : currentQuestion.question_type === 'POSITION_SLOTS' ? (
        <div className="mb-2">
          <div className="d-flex flex-wrap align-items-end justify-content-center gap-2">
            {currentQuestion.positions.map((label, index) => (
              <label key={index} className="text-center">
                <div className="small fw-semibold mb-1">{label}</div>
                <input
                  type="text"
                  inputMode={currentQuestion.input_mode === 'text' ? 'text' : 'numeric'}
                  className="form-control text-center"
                  style={{ width: '3.5rem' }}
                  value={blankAnswer[index] || ''}
                  onChange={(event) =>
                    handleBlankChange(
                      currentQuestion.id,
                      index,
                      event.target.value,
                    )
                  }
                  disabled={isSubmitting}
                  aria-label={`Position ${label}`}
                />
              </label>
            ))}
          </div>
        </div>
      ) : currentQuestion.question_type === 'WRITTEN' ? (
        <textarea
          className="form-control mb-4"
          rows={5}
          value={answers[currentQuestion.id] || ''}
          onChange={(event) => handleTextChange(currentQuestion.id, event.target.value)}
          placeholder="Écris ta réponse."
          aria-label="Ta réponse"
          disabled={isSubmitting}
        />
      ) : (
        <div className="d-flex flex-column gap-3 mb-4">
          {currentQuestion.choices.map((choice) => {
            const isSelected = answers[currentQuestion.id] === choice.id;
            return (
              <button
                key={choice.id}
                onClick={() => handleChoiceSelect(currentQuestion.id, choice.id)}
                className={`btn text-start p-3 ${isSelected ? 'btn-primary' : 'btn-outline-secondary'}`}
                style={{ borderRadius: '12px', transition: 'all 0.2s' }}
              >
                {choice.text}
              </button>
            );
          })}
        </div>
      )}
      </div>

      <div className="d-flex justify-content-between mt-4 border-top pt-3">
        <button 
          className="btn btn-outline-secondary rounded-pill" 
          onClick={() => setCurrentQuestionIndex(currentQuestionIndex - 1)}
          disabled={currentQuestionIndex === 0 || isSubmitting}
        >
          Précédent
        </button>

        {currentQuestionIndex < questions.length - 1 ? (
          <button 
            className="btn btn-primary rounded-pill px-4" 
            onClick={() => setCurrentQuestionIndex(currentQuestionIndex + 1)}
            disabled={!hasAnswered(currentQuestion) || isSubmitting}
            style={{ backgroundColor: '#6a1b9a', borderColor: '#6a1b9a' }}
          >
            Suivant
          </button>
        ) : (
          <button 
            className="btn btn-success rounded-pill px-4" 
            onClick={handleSubmit}
            disabled={!hasAnswered(currentQuestion) || isSubmitting}
          >
            {isSubmitting ? 'Envoi en cours...' : 'Terminer le quiz'}
          </button>
        )}
      </div>
    </div>
  );
}