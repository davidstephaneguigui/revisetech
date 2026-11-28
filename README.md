# Revisetech

A Learning Management System for technology students (initially STI2D), built by a
contract teacher around everyday classroom constraints rather than institutional ones.

> **Status: early development.** One developer, no CI, no release. The sequence
> lifecycle is mid-refactor — see [Sequence lifecycle](#sequence-lifecycle).

## Two applications, one database

| | Atelier | Arena |
|---|---|---|
| Audience | teachers, designers, regulators | students |
| URLs | `/`, `/designer/`, `/regulation/` | `/eleve/` |
| Rendering | Django templates, server-side | React SPA |
| Styling | Bootstrap 5.3 (CDN) | project CSS |

Both run in the same Django process and share one PostgreSQL database. The SPA is
bundled by django-vite and mounted on `#arena-root`.

## Features by role

**Students** — only the content assigned to their class, interactive quizzes with
immediate scoring and feedback, badges.

**Teachers** — classes and invitation codes, progress tracking, session
completion, activity selection and ordering, class-local activities, shared
activity bank.

**Designers** — authoring workspace for subjects, chapters, sequences and
sessions; quizzes; submit a sequence for review.

**Regulators** — a single review workflow, second-review requests, devalidation
with a mandatory reason, aggregate statistics on validated sequences.

## Sequence lifecycle

Four states: `EN_COURS`, `SOUMISE`, `VALIDEE`, `ARCHIVEE`. Every transition goes
through `apps/regulation/workflow.py`. There is no publication step: validating a
sequence is what makes it prescribable. The full transition table lives in
[`AGENTS.md`](AGENTS.md).

## Tech stack

- Python 3.14, Django 6.1, Django REST Framework, PostgreSQL
- React 19, React Router 7, Vite 8 via django-vite
- Bootstrap 5.3 for the Atelier, oxlint for the frontend

## Getting started

Prerequisites: Python 3.14, Node.js 22+, a PostgreSQL server running locally.

### Backend

```bash
git clone https://github.com/davidstephaneguigui/revisetech.git
cd revisetech/backend

python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install "psycopg[binary]"   # required by settings.py, missing from requirements.txt
```

Create `backend/.env`:

```ini
SECRET_KEY=change-me
DEBUG=True
DB_NAME=revisetech_db
DB_USER=revisetech_user
DB_PASSWORD=change-me
DB_HOST=localhost
DB_PORT=5432
```

`SECRET_KEY` has no default: Django refuses to start without it. The database and
its role must exist before migrating.

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Run every backend command from `backend/`: `.env` is loaded from the process
working directory, so a command issued from the repository root finds no settings.

### Frontend

```bash
cd revisetech/frontend
npm install
npm run dev
```

`DJANGO_VITE` uses `dev_mode = DEBUG`, so with `DEBUG=True` the Django pages fetch
their assets from the Vite server. Keep both servers running, or the Atelier loads
no CSS.

`./servers.sh` starts the two of them, if it exists locally (it is gitignored).

- Atelier: <http://127.0.0.1:8000/>
- Arena: <http://127.0.0.1:8000/eleve/>
- Admin: <http://127.0.0.1:8000/admin/>

## Tests

```bash
cd backend
./.venv/bin/python manage.py test apps --settings=config.settings_test
```

Always pass `--settings=config.settings_test`, and always scope discovery to
`apps`: `backend/test_deepseek.py` and `backend/test_deepseek_stream.py` match
Django's `test*.py` pattern and call the live DeepSeek API at import time. The full
suite takes about ten minutes.

## Project layout

```text
backend/
  config/           settings and root URLs
  apps/             accounts, authoring, classroom, core, learning, pedagogy, regulation
  ai_services/      LLM helpers, inactive: DEEPSEEK_API_KEY is not defined in settings
frontend/
  src/main.jsx      mounts #arena-root, QuizPlayer and SlideViewer
  dist/             Vite build output, read by django-vite
misc/logs/          development journal (gitignored)
```

## Contributing

Operational rules, commands, architecture notes and known pitfalls live in
[`AGENTS.md`](AGENTS.md), in French. Read it before touching the code: it is more
current than this file.

## Roadmap

- [x] REST API for the Arena (DRF)
- [x] Student interface migrated to React
- [x] Backend and frontend split into two directories
- [ ] Finish the lifecycle refactor: archive metadata, authorship rule, fork service
- [ ] Scheduled archiving, with 7-day and 24-hour notice to regulators and designers
- [ ] Activate the AI endpoints
- [ ] PWA: service worker, offline mode
- [ ] CI and frontend tests

## License

No license file yet. Until one is added, treat the code as all rights reserved.

---

Developed by David Guigui.