import { Link } from 'react-router-dom';
import Icon from '../../shared/Icon';

export default function StudentTools() {
  return (
    <main className="container py-3 px-2 mx-auto" style={{ maxWidth: '720px' }}>
      <Link to="/" className="btn btn-outline-secondary btn-sm rounded-pill px-3 mb-4">
        ← Accueil
      </Link>

      <h1 className="h2 fw-bold mb-4">Mes outils</h1>
        <div className="row row-cols-2 g-2 mx-auto" style={{ maxWidth: '520px' }}>
          {[
              { title: 'Calculatrice', icon: <Icon name="calculator" />, color: '#FF9B85', url: '/outils/calculatrice' },
              { title: 'Convertisseur', icon: <Icon name="hash" />, color: '#77E5BE', url: '/outils/convertisseur' },
              { title: 'Électricité', icon: <Icon name="bolt" />, color: '#FFD84D', url: '/outils/electricite' },
              { title: 'Logique', icon: <Icon name="puzzle" />, color: '#C9A3FF', url: '/outils/logique' },
            ].map(({ title, icon, color, url }) => {
            const Tile = url ? Link : 'div';

            return (
              <div className="col" key={title}>
                <Tile
                  to={url}
                  className="card border-0 shadow-sm rounded-4 d-flex justify-content-center align-items-center text-black text-decoration-none px-2"
                  style={{ backgroundColor: color, aspectRatio: '1 / 1' }}
                >
                  <span className="fs-1 mb-2" aria-hidden="true">
                    {icon}
                  </span>
                  <h2
                    className="fw-normal text-center mb-0"
                    style={{ fontSize: 'clamp(0.95rem, 1.6vw, 1.05rem)', lineHeight: '1.1' }}
                  >
                    {title}
                  </h2>
                </Tile>
              </div>
            );
          })}
        </div>
    </main>
  );
}