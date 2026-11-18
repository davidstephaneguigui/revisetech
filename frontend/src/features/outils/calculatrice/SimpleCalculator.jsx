import { useState } from 'react';
import { Link } from 'react-router-dom';
import { calculate } from './ScientificCalculator';

const operators = ['+', '−', '×', '÷'];
const keys = [
  '7', '8', '9', '÷',
  '4', '5', '6', '×',
  '1', '2', '3', '−',
  '0', ',', '⌫', '+',
];

export default function SimpleCalculator() {
  const [expression, setExpression] = useState('');
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');

  function pressKey(key) {
    setError('');

    if (key === 'AC' || key === '⌫') {
      setExpression(key === 'AC' ? '' : expression.slice(0, -1));
    } else {
      const start = result === null
        ? expression
        : operators.includes(key) ? result : '';

      setExpression((start + key).slice(0, 120));
    }

    setResult(null);
  }

  function showResult() {
    try {
      const value = calculate(expression);
      setResult(String(Number(value.toPrecision(12))).replace('.', ','));
      setError('');
    } catch (calculationError) {
      setResult(null);
      setError(calculationError.message);
    }
  }

  return (
    <main className="container py-3 px-2 mx-auto" style={{ maxWidth: '380px' }}>
        <div className="d-flex justify-content-between align-items-center gap-2 mb-3">
            <Link to="/outils" className="btn btn-outline-secondary btn-sm rounded-pill">
                ← Mes outils
            </Link>
            <Link
                to="/outils/calculatrice/scientifique"
                className="btn btn-outline-dark btn-sm rounded-pill"
            >
                Scientifique
            </Link>
        </div>

        <h1 className="h2 fw-bold mb-3">Calculatrice</h1>

        <section className="card border-0 rounded-4 shadow-sm p-3">
            <div className="bg-light border rounded-3 p-3 mb-3 text-end text-break">
            <div aria-label="Expression">{expression || '0'}</div>
            <output className="d-block fs-4 fw-bold" aria-live="polite">
                {result !== null && `= ${result}`}
            </output>
            {error && <p className="text-danger mb-0" role="alert">{error}</p>}
            </div>

            <div
            className="d-grid gap-2"
            style={{ gridTemplateColumns: 'repeat(4, minmax(0, 1fr))' }}
            >
            {keys.map((key) => (
                <button
                key={key}
                type="button"
                aria-label={key === '⌫' ? 'Effacer le dernier caractère' : undefined}
                className={`btn fw-semibold ${
                    operators.includes(key) ? 'btn-outline-dark' : 'btn-light border'
                }`}
                style={{ minHeight: '48px' }}
                onClick={() => pressKey(key)}
                >
                {key}
                </button>
            ))}

            <button
                type="button"
                className="btn btn-outline-secondary"
                aria-label="Tout effacer"
                onClick={() => pressKey('AC')}
            >
                AC
            </button>
            <button
                type="button"
                className="btn text-black fw-bold"
                style={{ gridColumn: 'span 3', backgroundColor: '#FF9B85', minHeight: '48px' }}
                aria-label="Calculer"
                onClick={showResult}
                disabled={!expression}
            >
                =
            </button>
            </div>
        </section>
    </main>
  );
}