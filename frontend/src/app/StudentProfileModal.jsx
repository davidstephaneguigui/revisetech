export default function StudentProfileModal({ dialogRef, onClose, student, name, initials }) {
  const classes = student.classes ?? [];

  return (
    <dialog
      ref={dialogRef}
      onClose={onClose}
      onKeyDown={(event) => {
        if (event.key === 'Escape') {
          event.currentTarget.close();
        }
      }}
      aria-labelledby="student-profile-title"
      className="border-0 rounded-4 shadow p-0"
      style={{
        position: 'fixed',
        left: 'auto',
        bottom: 'auto',
        margin: 0,
        width: 'min(420px, calc(100% - 2rem))',
      }}
    >
      <div className="modal-header px-3 py-3">
        <h2 id="student-profile-title" className="modal-title fs-5">Mon profil</h2>
        <button
          type="button"
          className="btn-close"
          aria-label="Fermer le profil"
          onClick={() => dialogRef.current.close()}
        />
      </div>

      <div className="modal-body p-4">
        <div className="d-flex align-items-center gap-3 mb-4">
          <span
            aria-hidden="true"
            className="rounded-circle text-white fw-bold d-grid flex-shrink-0"
            style={{ width: '48px', height: '48px', backgroundColor: '#6a1b9a', placeItems: 'center' }}
          >
            {initials}
          </span>
          <p className="fw-bold fs-5 mb-0 text-break">{name}</p>
        </div>
        <dl className="mb-0">
          <dt>{classes.length > 1 ? 'Classes' : 'Classe'}</dt>
          <dd className="text-break">{classes.join(', ') || 'Aucune classe renseignée'}</dd>
          {student.username && (
            <>
              <dt>Identifiant</dt>
              <dd className="mb-0 text-break">{student.username}</dd>
            </>
          )}
        </dl>
      </div>

      <form method="dialog" className="modal-footer px-3 py-3">
        <button type="submit" className="btn btn-outline-secondary">Fermer</button>
      </form>
    </dialog>
  );
}
