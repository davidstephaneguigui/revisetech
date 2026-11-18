import { useState } from 'react';
import { Link } from 'react-router-dom';

const voltage = { label: 'Tension U', units: [['V', 1], ['mV', 0.001]] };
const current = { label: 'Intensité I', units: [['A', 1], ['mA', 0.001]] };
const resistance = { label: 'Résistance R', units: [['Ω', 1], ['kΩ', 1000]] };
const power = { label: 'Puissance P', units: [['W', 1], ['mW', 0.001], ['kW', 1000]] };

const groups = [
  { title: 'Loi d’Ohm', calculations: [
    { target: voltage, inputs: [resistance, current], formula: 'U = R × I', operation: (r, i) => r * i },
    { target: current, inputs: [voltage, resistance], formula: 'I = U ÷ R', operation: (u, r) => u / r },
    { target: resistance, inputs: [voltage, current], formula: 'R = U ÷ I', operation: (u, i) => u / i },
  ] },
  { title: 'Puissance électrique', calculations: [
    { target: power, inputs: [voltage, current], formula: 'P = U × I', operation: (u, i) => u * i },
    { target: voltage, inputs: [power, current], formula: 'U = P ÷ I', operation: (p, i) => p / i },
    { target: current, inputs: [power, voltage], formula: 'I = P ÷ U', operation: (p, u) => p / u },
  ] },
  { title: 'Deux résistances', calculations: [
    { label: 'En série', target: resistance, inputs: [resistance, resistance], formula: 'Rₑ = R₁ + R₂', operation: (a, b) => a + b },
    { label: 'En parallèle', target: resistance, inputs: [resistance, resistance], formula: 'Rₑ = 1 ÷ (1/R₁ + 1/R₂)', operation: (a, b) => a === 0 || b === 0 ? 0 : 1 / (1 / a + 1 / b) },
  ] },
];

const format = new Intl.NumberFormat('fr-FR', { maximumSignificantDigits: 8 });
const scientific = new Intl.NumberFormat('fr-FR', { notation: 'scientific', maximumSignificantDigits: 8 });

function CalculationFields({ calculation }) {
  const [values, setValues] = useState(['', '']);
  const [units, setUnits] = useState([0, 0]);
  const parsed = values.map((value, index) => {
    const normalized = value.trim().replace(',', '.');
    return /^(?:\d+(?:\.\d*)?|\.\d+)$/.test(normalized)
      ? Number(normalized) * calculation.inputs[index].units[units[index]][1]
      : NaN;
  });
  const hasInvalidValue = values.some((value, index) => value.trim() && !Number.isFinite(parsed[index]));
  const result = parsed.every(Number.isFinite) ? calculation.operation(...parsed) : null;
  const resultUnit = calculation.target.units[0][0];

  return (
    <>
      <p className="fw-semibold mb-3">{calculation.formula}</p>
      {calculation.inputs.map((field, index) => {
        const label = calculation.inputs[0] === calculation.inputs[1]
          ? `Résistance R${index === 0 ? '₁' : '₂'}`
          : field.label;
        return (
          <div className="mb-3" key={label}>
            <label className="form-label" htmlFor={`electricity-value-${index}`}>{label}</label>
            <div className="input-group">
              <input
                id={`electricity-value-${index}`}
                className="form-control"
                inputMode="decimal"
                value={values[index]}
                onChange={(event) => setValues(values.map((value, i) => i === index ? event.target.value : value))}
              />
              <select
                className="form-select flex-grow-0 w-auto"
                aria-label={`Unité · ${label}`}
                value={units[index]}
                onChange={(event) => setUnits(units.map((unit, i) => i === index ? Number(event.target.value) : unit))}
              >
                {field.units.map(([symbol], i) => <option key={symbol} value={i}>{symbol}</option>)}
              </select>
            </div>
          </div>
        );
      })}
      <output className="d-block rounded-3 bg-light p-3 fw-semibold text-break" aria-live="polite">
        {hasInvalidValue && 'Saisis des nombres positifs ou nuls.'}
        {result === null && !hasInvalidValue && 'Résultat · —'}
        {result !== null && (Number.isFinite(result)
          ? `Résultat · ${(result !== 0 && (result < 0.001 || result >= 1e9) ? scientific : format).format(result)} ${resultUnit}`
          : 'Résultat indéfini ou hors limites. Vérifie les valeurs, en particulier le diviseur.')}
      </output>
    </>
  );
}

export default function ElectricityTools() {
  const [groupIndex, setGroupIndex] = useState(0);
  const [calculationIndex, setCalculationIndex] = useState(0);
  const group = groups[groupIndex];

  return (
    <main className="container py-3 px-3 mx-auto" style={{ maxWidth: '520px' }}>
      <Link to="/outils" className="btn btn-outline-secondary btn-sm rounded-pill mb-3">← Mes outils</Link>
      <h1 className="h2 fw-bold mb-3">Électricité</h1>
      <section className="card border-0 rounded-4 shadow-sm p-3">
        <label className="form-label fw-semibold" htmlFor="electricity-tool">Outil</label>
        <select id="electricity-tool" className="form-select mb-3" value={groupIndex} onChange={(event) => {
          setGroupIndex(Number(event.target.value));
          setCalculationIndex(0);
        }}>
          {groups.map(({ title }, index) => <option key={title} value={index}>{title}</option>)}
        </select>

        <label className="form-label fw-semibold" htmlFor="electricity-calculation">
          {groupIndex === 2 ? 'Montage' : 'Grandeur à calculer'}
        </label>
        <select id="electricity-calculation" className="form-select mb-3" value={calculationIndex}
          onChange={(event) => setCalculationIndex(Number(event.target.value))}>
          {group.calculations.map(({ label, target }, index) => (
            <option key={index} value={index}>{label || target.label}</option>
          ))}
        </select>
        <CalculationFields key={`${groupIndex}-${calculationIndex}`} calculation={group.calculations[calculationIndex]} />
      </section>
    </main>
  );
}
