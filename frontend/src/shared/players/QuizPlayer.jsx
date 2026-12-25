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
  const [result, setResult] = useState({
    score: 0,
    max_score: 0,
    feedback: [],
    questions: [],
    bilan: null,
  });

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

  const focusPositionSlot = (questionId, index) => {
    const field = document.getElementById(`position-slot-${questionId}-${index}`);
    if (field) {
      field.focus();
      field.select();
    }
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
        if (!hasAnswered(question)) {
          continue;
        }
        const answer = answers[question.id];
        if (question.question_type === 'ORDER_WORDS' && Array.isArray(answer)) {
          submittedAnswers[question.id] = answer.map(
            (index) => question.items[index],
          );
        } else {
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
        setResult({
          score: data.score,
          max_score: data.max_score,
          feedback: data.feedback || [],
          questions: data.questions || [],
          bilan: data.bilan || null,
        });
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
    const percentage = result.max_score > 0
      ? (result.score / result.max_score) * 100
      : 0;
    const scoreColor = percentage >= 70 ? 'text-success' : (percentage >= 50 ? 'text-warning' : 'text-danger');
    const bilan = result.bilan;
    const statusStyles = {
      correct: { label: 'Juste', badge: 'success', border: 'success' },
      incorrect: { label: 'Erreur', badge: 'danger', border: 'danger' },
      skipped: { label: 'Non répondue', badge: 'secondary', border: 'secondary' },
      partial: { label: 'Partielle', badge: 'warning', border: 'warning' },
    };

    return (
      <div className="card shadow-sm border-0 p-3 p-md-4" style={{ borderRadius: '12px' }}>
        <div className="text-center mb-4">
          <h2 className="fw-bold mb-3">Quiz terminé !</h2>
          <div className={`display-5 fw-bold ${scoreColor} mb-2`}>
            {result.score} / {result.max_score}
          </div>
          <p className="text-muted mb-0">Ton score a bien été enregistré.</p>
        </div>

        {bilan && (
          <section
            className="rounded-3 p-3 mb-4"
            style={{ backgroundColor: '#f8f5ff', borderLeft: '4px solid #6a1b9a' }}
          >
            <h3 className="h6 fw-bold text-uppercase mb-2" style={{ color: '#6a1b9a' }}>
              Bilan
            </h3>
            <p className="fw-semibold mb-2">{bilan.summary}</p>
            <p className="small text-muted mb-2">
              {bilan.correct} bonne{bilan.correct > 1 ? 's' : ''} réponse{bilan.correct > 1 ? 's' : ''}
              {' · '}
              {bilan.incorrect + (bilan.partial || 0)} erreur{bilan.incorrect + (bilan.partial || 0) > 1 ? 's' : ''}
              {' · '}
              {bilan.skipped} question{bilan.skipped > 1 ? 's' : ''} passée{bilan.skipped > 1 ? 's' : ''}
            </p>
            {bilan.to_review?.length > 0 && (
              <div className="small">
                <div className="fw-semibold mb-1">À retravailler :</div>
                <ul className="mb-0 ps-3">
                  {bilan.to_review.map((item) => (
                    <li key={item.question_id} className="mb-1">
                      <strong>{item.notion}</strong>{' '}
                      <span className="text-muted">
                        ({item.status === 'skipped'
                          ? 'non répondue'
                          : item.status === 'partial'
                            ? 'partielle'
                            : 'à reprendre'})
                      </span>
                      {item.correction && <div>{item.correction}</div>}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        )}

        {result.questions?.length > 0 ? (
          <div className="d-flex flex-column gap-2 mb-4">
            <h3 className="h6 fw-bold text-muted text-uppercase mb-1">
              Détail des questions
            </h3>
            {result.questions.map((item) => {
              const style = statusStyles[item.status] || statusStyles.skipped;
              return (
                <article
                  key={item.question_id}
                  className={`border border-${style.border} rounded-3 p-3`}
                >
                  <div className="d-flex justify-content-between align-items-start gap-2 mb-1">
                    <div className="small fw-semibold">
                      {item.order}. {item.text}
                    </div>
                    <span className={`badge text-bg-${style.badge} flex-shrink-0`}>
                      {style.label}
                    </span>
                  </div>
                  {item.notion && (
                    <div className="small text-muted mb-1">
                      Notion : {item.notion}
                    </div>
                  )}
                  {item.status !== 'skipped' && item.submitted && (
                    <div className="small">
                      <strong>Ta réponse :</strong> {item.submitted}
                    </div>
                  )}
                  {item.status !== 'correct' && item.expected && (
                    <div className="small">
                      <strong>Réponse attendue :</strong> {item.expected}
                    </div>
                  )}
                  {item.errors?.length > 0 && (
                    <ul className="small mb-1 ps-3">
                      {item.errors.map((error, index) => (
                        <li key={index}>
                          <strong>{error.label} :</strong> {error.submitted}{' '}
                          (attendu : {error.expected})
                        </li>
                      ))}
                    </ul>
                  )}
                  {item.feedback && (
                    <div className="small text-muted mt-1">{item.feedback}</div>
                  )}
                  {item.correction && item.status !== 'correct' && (
                    <div className="small fst-italic mt-1">{item.correction}</div>
                  )}
                </article>
              );
            })}
          </div>
        ) : (
          result.feedback?.length > 0 && (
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
          )
        )}

        <div className="d-flex justify-content-center gap-3">
          <button
            onClick={onComplete}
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
  const currentAnswered = hasAnswered(currentQuestion);
  const answeredCount = questions.filter(hasAnswered).length;

  const orderAnswer = Array.isArray(answers[currentQuestion.id])
    ? answers[currentQuestion.id]
    : [];

  const blankAnswer = Array.isArray(answers[currentQuestion.id])
    ? answers[currentQuestion.id]
    : [];  

  return (
    <div className="card shadow-sm border-0 p-4" style={{ borderRadius: '12px' }}>
      <div className="d-flex justify-content-between align-items-center mb-2">
        <h5 className="fw-bold text-muted mb-0">Question {currentQuestionIndex + 1} / {questions.length}</h5>
      </div>
      <p className="small text-muted mb-3">
        Tu peux passer une question et y revenir avec « Précédent ».
      </p>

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
                <div className="small fw-semibold text-muted mb-1">{label}</div>
                <input
                  id={`position-slot-${currentQuestion.id}-${index}`}
                  type="text"
                  inputMode={currentQuestion.input_mode === 'text' ? 'text' : 'numeric'}
                  maxLength={1}
                  autoComplete="off"
                  className="form-control text-center"
                  style={{ width: '3.5rem' }}
                  value={blankAnswer[index] || ''}
                  onFocus={(event) => event.target.select()}
                  onChange={(event) => {
                    const value = event.target.value.trim().slice(0, 1);
                    handleBlankChange(currentQuestion.id, index, value);
                    if (
                      value
                      && index < currentQuestion.positions.length - 1
                    ) {
                      focusPositionSlot(currentQuestion.id, index + 1);
                    }
                  }}
                  onKeyDown={(event) => {
                    if (
                      event.key === 'Backspace'
                      && !(blankAnswer[index] || '')
                      && index > 0
                    ) {
                      focusPositionSlot(currentQuestion.id, index - 1);
                    }
                  }}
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
            className={`btn rounded-pill px-4 ${currentAnswered ? 'btn-primary' : 'btn-outline-secondary'}`}
            onClick={() => setCurrentQuestionIndex(currentQuestionIndex + 1)}
            disabled={isSubmitting}
            style={currentAnswered ? { backgroundColor: '#6a1b9a', borderColor: '#6a1b9a' } : undefined}
          >
            {currentAnswered ? 'Suivant' : 'Passer'}
          </button>
        ) : (
          <button
            className="btn btn-success rounded-pill px-4"
            onClick={handleSubmit}
            disabled={answeredCount === 0 || isSubmitting}
            title={answeredCount === 0 ? 'Réponds à au moins une question pour terminer.' : undefined}
          >
            {isSubmitting ? 'Envoi en cours...' : 'Terminer le quiz'}
          </button>
        )}
      </div>
      {currentQuestionIndex === questions.length - 1 && answeredCount === 0 && (
        <p className="small text-muted text-end mt-2 mb-0">
          Réponds à au moins une question pour terminer.
        </p>
      )}
    </div>
  );
}