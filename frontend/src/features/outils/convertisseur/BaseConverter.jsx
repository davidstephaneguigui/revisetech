import { useState } from 'react';
import { Link } from 'react-router-dom';

const bases = [
  { value: 2, label: 'Binaire', pattern: /^[01]+$/, prefix: '0b', digits: '0 et 1', example: '1010' },
  { value: 10, label: 'Décimal', pattern: /^[0-9]+$/, prefix: '', digits: '0 à 9', example: '10' },
  { value: 16, label: 'Hexadécimal', pattern: /^[0-9A-F]+$/i, prefix: '0x', digits: '0 à 9 et A à F', example: 'A' },
  { value: 8, label: 'Octal', pattern: /^[0-7]+$/, prefix: '0o', digits: '0 à 7', example: '12' },
];

function parseInteger(input, base) {
  const digits = input.replace(/^[+-]/, '');
  if (!base.pattern.test(digits)) return null;

  const magnitude = BigInt(base.prefix + digits);
  return input.startsWith('-') ? -magnitude : magnitude;
}

export default function BaseConverter() {
  const [baseIndex, setBaseIndex] = useState(0);
  const [input, setInput] = useState('');
  const base = bases[baseIndex];
  const value = input.trim();
  const integer = parseInteger(value, base);
  const digits = value.replace(/^[+-]/, '');
  const negative = value.startsWith('-');
  const invalid = Boolean(value && value !== '-' && value !== '+' && integer === null);

  return (
    <main className="container py-3 px-3 mx-auto" style={{ maxWidth: '520px' }}>
      <Link to="/outils" className="btn btn-outline-secondary btn-sm rounded-pill mb-3">
        ← Mes outils
      </Link>

      <h1 className="h2 fw-bold mb-3">Convertisseur de bases</h1>

      <section className="card border-0 rounded-4 shadow-sm p-3 mb-3">
        <label className="form-label fw-semibold" htmlFor="converter-base">Base de départ</label>
        <select
          className="form-select mb-3"
          id="converter-base"
          value={baseIndex}
          onChange={(event) => setBaseIndex(Number(event.target.value))}
        >
          {bases.map((option, index) => (
            <option key={option.value} value={index}>{option.label} · base {option.value}</option>
          ))}
        </select>

        <label className="form-label fw-semibold" htmlFor="converter-value">Nombre entier</label>
        <input
          id="converter-value"
          className={`form-control font-monospace${invalid ? ' is-invalid' : ''}`}
          autoComplete="off"
          autoCapitalize="off"
          spellCheck={false}
          maxLength={256}
          placeholder={`Ex. ${base.example}`}
          aria-describedby="converter-help"
          aria-invalid={invalid}
          value={input}
          onChange={(event) => setInput(event.target.value)}
        />
        <div id="converter-help" className={invalid ? 'form-text text-danger' : 'form-text'} aria-live="polite">
          {invalid ? `En base ${base.value}, utilise uniquement ${base.digits} après le signe éventuel.`
            : `Caractères autorisés après le signe éventuel · ${base.digits}`}
        </div>
      </section>

      <section className="card border-0 rounded-4 shadow-sm p-3" aria-labelledby="converter-results">
        <h2 id="converter-results" className="h5 fw-bold mb-3">Résultats</h2>
        <dl className="mb-0">
          {bases.map((option) => (
            <div className="d-flex justify-content-between align-items-baseline gap-3 py-2 border-top" key={option.value}>
              <dt className="flex-shrink-0">{option.label} <span className="fw-normal text-muted">· {option.value}</span></dt>
              <dd className="mb-0 text-end text-break font-monospace">
                {integer === null ? '—' : integer.toString(option.value).toUpperCase()}
              </dd>
            </div>
          ))}
        </dl>
      </section>

      {integer !== null && (
        <details className="card border-0 rounded-4 shadow-sm p-3 mt-3">
          <summary className="fw-semibold">Voir le calcul</summary>
          <p className="small text-muted mt-3 mb-2">
            De droite à gauche, les positions commencent à 0. Multiplie la valeur
            de chaque chiffre par {base.value} élevé à la puissance de sa position,
            puis additionne les termes.
          </p>
          {/[A-F]/i.test(digits) && (
            <p className="small text-muted mb-2">En hexadécimal, A vaut 10, B vaut 11, et ainsi de suite jusqu’à F qui vaut 15.</p>
          )}
          <div className="d-flex flex-wrap gap-2 align-items-baseline font-monospace text-break">
            {negative && <span>−(</span>}
            {[...digits].map((digit, index) => (
              <span key={index} className="text-nowrap">
                {index > 0 && '+ '}
                {Number.parseInt(digit, base.value)} × {base.value}<sup>{digits.length - index - 1}</sup>
              </span>
            ))}
            {negative && <span>)</span>}
            <strong>= {integer.toString()}</strong>
          </div>
        </details>
      )}
    </main>
  );
}
