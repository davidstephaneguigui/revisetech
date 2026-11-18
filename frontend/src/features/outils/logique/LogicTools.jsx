import { useState } from 'react';
import { Link } from 'react-router-dom';

const gates = [
  { label: 'ET', rule: 'La sortie vaut 1 si les deux entrées valent 1.', evaluate: (a, b) => a & b },
  { label: 'OU', rule: 'La sortie vaut 1 si au moins une entrée vaut 1.', evaluate: (a, b) => a | b },
  { label: 'NON', rule: 'La sortie inverse la valeur de A.', evaluate: (a) => 1 - a },
  { label: 'OU exclusif', rule: 'La sortie vaut 1 si les deux entrées sont différentes.', evaluate: (a, b) => a ^ b },
];

export default function LogicTools() {
  const [gateIndex, setGateIndex] = useState(0);
  const [a, setA] = useState(0);
  const [b, setB] = useState(0);
  const gate = gates[gateIndex];
  const unary = gate.label === 'NON';
  const rows = unary ? [[0], [1]] : [[0, 0], [0, 1], [1, 0], [1, 1]];

  return (
    <main className="container py-3 px-3 mx-auto" style={{ maxWidth: '520px' }}>
      <Link to="/outils" className="btn btn-outline-secondary btn-sm rounded-pill mb-3">← Mes outils</Link>
      <h1 className="h2 fw-bold mb-3">Logique</h1>
      <section className="card border-0 rounded-4 shadow-sm p-3 mb-3">
        <label className="form-label fw-semibold" htmlFor="logic-gate">Porte logique</label>
        <select id="logic-gate" className="form-select mb-3" value={gateIndex}
          onChange={(event) => setGateIndex(Number(event.target.value))}>
          {gates.map(({ label }, index) => <option key={label} value={index}>{label}</option>)}
        </select>
        <p className="text-muted">{gate.rule}</p>
        <div className="d-flex gap-2 mb-3">
          <button type="button" className="btn btn-outline-dark" aria-pressed={a === 1}
            onClick={() => setA(1 - a)}>A = {a}</button>
          {!unary && (
            <button type="button" className="btn btn-outline-dark" aria-pressed={b === 1}
              onClick={() => setB(1 - b)}>B = {b}</button>
          )}
        </div>
        <output className="d-block rounded-3 bg-light p-3 fw-semibold" aria-live="polite">
          Sortie = {gate.evaluate(a, b)}
        </output>
      </section>

      <section className="card border-0 rounded-4 shadow-sm p-3">
        <h2 id="logic-truth-table" className="h5 fw-bold">Table de vérité</h2>
        <table className="table text-center mb-0" aria-labelledby="logic-truth-table">
          <thead>
            <tr>
              <th scope="col">A</th>
              {!unary && <th scope="col">B</th>}
              <th scope="col">Sortie</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([rowA, rowB], index) => {
              const active = rowA === a && (unary || rowB === b);
              return (
                <tr key={index} className={active ? 'table-primary fw-bold' : undefined}>
                  <td>{rowA}</td>
                  {!unary && <td>{rowB}</td>}
                  <td>{gate.evaluate(rowA, rowB)}{active && <span className="visually-hidden"> · Combinaison actuelle</span>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
    </main>
  );
}
