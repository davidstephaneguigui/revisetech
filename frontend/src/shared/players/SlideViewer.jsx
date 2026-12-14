import DOMPurify from 'dompurify';
import { useState, useEffect } from 'react';
import Icon from '../Icon';

export default function SlideViewer({ slides: propsSlides, onComplete }) {
  const [slides, setSlides] = useState([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    if (propsSlides) {
      setSlides(propsSlides);
    } else {
      const dataScript = document.getElementById('slide-data');
      if (dataScript) {
        setSlides(JSON.parse(dataScript.textContent));
      }
    }
    setIsLoading(false);
  }, [propsSlides]);

  const handleComplete = () => {
    alert("Félicitations, tu as terminé cette lecture !");
    
    // On déclenche la redirection passée par le parent
    if (onComplete) {
      onComplete();
    }
  };

  if (isLoading) return <div className="text-center p-5">Chargement du contenu...</div>;
  if (slides.length === 0) return <div className="alert alert-warning">Aucun contenu à afficher.</div>;

  const currentSlide = slides[currentIndex];
  const isFirst = currentIndex === 0;
  const isLast = currentIndex === slides.length - 1;

  return (
    <div className="card shadow-sm border-0 p-4" style={{ borderRadius: '12px', minHeight: '400px', display: 'flex', flexDirection: 'column' }}>
      <div className="d-flex justify-content-between align-items-center mb-4">
        <h4 className="fw-bold text-dark mb-0">{currentSlide.title || "Lecture"}</h4>
        <span className="badge bg-light text-dark border fs-6">
          {currentIndex + 1} / {slides.length}
        </span>
      </div>

      <div className="d-flex gap-1 mb-4">
        {slides.map((_, index) => (
          <div 
            key={index}
            onClick={() => setCurrentIndex(index)}
            style={{
              height: '8px', flex: 1, borderRadius: '4px', cursor: 'pointer',
              backgroundColor: index <= currentIndex ? '#6a1b9a' : '#e0e0e0',
              transition: 'background-color 0.3s'
            }}
          />
        ))}
      </div>

      <div className="flex-grow-1 mb-4">
        {currentSlide.image_url && (
          <div className="text-center mb-4">
            <img 
              src={currentSlide.image_url} 
              alt={currentSlide.title} 
              className="img-fluid rounded shadow-sm" 
              style={{ maxHeight: '350px', objectFit: 'contain' }}
            />
          </div>
        )}
        <div 
          className="text-dark" 
          style={{ fontSize: '1.1rem', lineHeight: '1.6' }}
          dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(currentSlide.content || '') }} 
        />
      </div>

      <div className="d-flex justify-content-between align-items-center mt-auto pt-3 border-top">
        <button 
          className="btn btn-outline-secondary rounded-pill px-4" 
          onClick={() => setCurrentIndex(currentIndex - 1)} 
          disabled={isFirst}
        >
          ← Préc.
        </button>

        {isLast ? (
          <button 
            className="btn btn-success rounded-pill px-4" 
            onClick={handleComplete}
          >
            Terminer <Icon name="check" />
          </button>
        ) : (
          <button 
            className="btn btn-primary rounded-pill px-4" 
            onClick={() => setCurrentIndex(currentIndex + 1)}
            style={{ backgroundColor: '#6a1b9a', borderColor: '#6a1b9a' }}
          >
            Suiv. →
          </button>
        )}
      </div>
    </div>
  );
}