import { useState } from 'react';
import { Link } from 'react-router-dom';

const mathFunctions = {
  sqrt: Math.sqrt,
  log: Math.log10,
  ln: Math.log,
  exp: Math.exp,
};

export function calculate(expression) {
  const source = expression
    .replace(/\s+/g, '')
    .replaceAll(',', '.')
    .replaceAll('×', '*')
    .replaceAll('÷', '/')
    .replaceAll('−', '-')
    .toLowerCase();

  const tokens = source.match(
    /(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?|sqrt|log|ln|exp|[()+\-*/^]/g,
  ) ?? [];

  if (!source || tokens.join('') !== source) {
    throw new Error('Vérifie les nombres et les symboles saisis.');
  }

  let position = 0;

  function take(token) {
    if (tokens[position] !== token) return false;
    position += 1;
    return true;
  }

  function readParentheses() {
    const value = readSum();
    if (!take(')')) throw new Error('Il manque une parenthèse fermante.');
    return value;
  }

  function readValue() {
    if (take('(')) return readParentheses();

    const token = tokens[position++];
    if (Object.hasOwn(mathFunctions, token)) {
      if (!take('(')) throw new Error(`Écris ${token}(nombre).`);
      const result = mathFunctions[token](readParentheses());
      if (!Number.isFinite(result)) {
        throw new Error(`Cette valeur est hors du domaine de ${token} ou le résultat est trop grand.`);
      }
      return result;
    }

    const value = Number(token);
    if (!Number.isFinite(value)) throw new Error('Vérifie les nombres saisis.');
    return value;
  }

  function readSignedPower() {
    if (take('+')) return readSignedPower();
    if (take('-')) return -readSignedPower();

    const base = readValue();
    return take('^') ? base ** readSignedPower() : base;
  }

  function readProduct() {
    let value = readSignedPower();

    while (tokens[position] === '*' || tokens[position] === '/') {
      const operator = tokens[position++];
      const operand = readSignedPower();

      if (operator === '/' && operand === 0) {
        throw new Error('La division par zéro est impossible.');
      }

      value = operator === '*' ? value * operand : value / operand;
    }

    return value;
  }

  function readSum() {
    let value = readProduct();

    while (tokens[position] === '+' || tokens[position] === '-') {
      const operator = tokens[position++];
      const operand = readProduct();
      value = operator === '+' ? value + operand : value - operand;
    }

    return value;
  }

  const result = readSum();

  if (position !== tokens.length) throw new Error('Vérifie les opérateurs et les parenthèses.');
  if (!Number.isFinite(result)) throw new Error('Résultat non réel ou trop grand.');

  return result;
}

export default function ScientificCalculator() {
  const [expression, setExpression] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState(false);

  function updateExpression(value) {
    setExpression(value);
    setMessage('');
    setError(false);
  }

  function handleSubmit(event) {
    event.preventDefault();

    try {
      const result = calculate(expression);
      setMessage(String(Number(result.toPrecision(12))).replace('.', ','));
      setError(false);
    } catch (calculationError) {
      setMessage(calculationError.message);
      setError(true);
    }
  }

  return (
    <main className="container py-3 px-2 mx-auto" style={{ maxWidth: '520px' }}>
      <div className="d-flex justify-content-between align-items-center gap-2 mb-3">
        <Link to="/outils" className="btn btn-outline-secondary btn-sm rounded-pill">
          ← Mes outils
        </Link>
        <Link
          to="/outils/calculatrice"
          className="btn btn-outline-dark btn-sm rounded-pill"
        >
          Simple
        </Link>
      </div>

      <h1 className="h2 fw-bold mb-3">Calculatrice scientifique</h1>

      <form
        onSubmit={handleSubmit}
        className="card border-0 rounded-4 shadow-sm p-3"
        style={{ maxWidth: '380px' }}
      >
        <label htmlFor="calculator-expression" className="visually-hidden">
          Expression à calculer
        </label>
        <div className="bg-light border rounded-3 p-2 mb-3">
          <input
            id="calculator-expression"
            className="form-control bg-transparent border-0 text-end fs-4"
            value={expression}
            onChange={(event) => updateExpression(event.target.value)}
            placeholder="0"
            autoComplete="off"
            maxLength={256}
          />
          <output
            htmlFor="calculator-expression"
            aria-live="polite"
            className={`d-block text-end text-break px-2 fw-semibold ${
              error ? 'text-danger' : 'fs-4'
            }`}
            style={{ minHeight: '2rem' }}
          >
            {message && (error ? message : `= ${message}`)}
          </output>
        </div>

        <div
          className="d-grid gap-2"
          style={{ gridTemplateColumns: 'repeat(4, minmax(0, 1fr))' }}
        >
          {[
            ['AC', 'Tout effacer', 'clear'],
            ['⌫', 'Effacer le dernier caractère', 'delete'],
            ['(', 'Parenthèse ouvrante', '('],
            [')', 'Parenthèse fermante', ')'],
            ['√', 'Racine carrée', 'sqrt('],
            ['xʸ', 'Puissance', '^'],
            ['log', 'Logarithme décimal', 'log('],
            ['ln', 'Logarithme naturel', 'ln('],
            ['7', '7', '7'],
            ['8', '8', '8'],
            ['9', '9', '9'],
            ['÷', 'Diviser', '÷'],
            ['4', '4', '4'],
            ['5', '5', '5'],
            ['6', '6', '6'],
            ['×', 'Multiplier', '×'],
            ['1', '1', '1'],
            ['2', '2', '2'],
            ['3', '3', '3'],
            ['−', 'Soustraire', '−'],
            ['0', '0', '0'],
            [',', 'Virgule décimale', ','],
            ['EXP', 'Exposant en notation scientifique', 'e'],
            ['+', 'Additionner', '+'],
            ['eˣ', 'Exponentielle', 'exp('],
          ].map(([label, description, value]) => (
            <button
              key={label}
              type="button"
              aria-label={description}
              className={`btn px-0 fw-semibold ${
                /^[0-9,]$/.test(label) ? 'btn-light border' : 'btn-outline-dark'
              }`}
              style={{ minHeight: '44px' }}
              onClick={() => {
                if (value === 'clear') {
                  updateExpression('');
                } else if (value === 'delete') {
                  updateExpression(expression.slice(0, -1));
                } else {
                  updateExpression((expression + value).slice(0, 256));
                }
              }}
            >
              {label}
            </button>
          ))}

          <button
            type="submit"
            aria-label="Calculer"
            className="btn fw-bold text-black"
            style={{ gridColumn: 'span 3', backgroundColor: '#FF9B85' }}
            disabled={!expression.trim()}
          >
            =
          </button>
        </div>
      </form>
    </main>
  );
}   