/**
 * One icon of the shared sprite.
 *
 * The drawings live in templates/partials/icon_sprite.html, included once per
 * page, so this component only points at a symbol.
 */
export default function Icon({ name, label, className = '' }) {
  const classes = `icon ${className}`.trim();
  const common = {
    className: classes,
    width: '1em',
    height: '1em',
    viewBox: '0 0 24 24',
    style: { verticalAlign: '-0.125em' },
    focusable: 'false',
  };

  if (label) {
    return (
      <svg {...common} role="img" aria-label={label}>
        <use href={`#i-${name}`} />
      </svg>
    );
  }

  return (
    <svg {...common} aria-hidden="true">
      <use href={`#i-${name}`} />
    </svg>
  );
}
