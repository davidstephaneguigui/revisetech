# Revisetech

A Learning Management System for technology students (initially STI2D), built by
David Guigui, a contract teacher, around everyday classroom constraints rather
than institutional ones.

> **Live instance:** <https://revisetech.palneo.fr> — deployed on AWS EC2
> with HTTPS (Caddy / Let's Encrypt), persistent PostgreSQL and daily S3
> backups.
>
> **Status: active development.** The sequence lifecycle refactor is delivered;
> see [Roadmap](#roadmap). GitHub Actions runs the backend tests, frontend
> lint/build and secret scanning on every pull request.

## Two applications, one database

| | Atelier | Arena |
|---|---|---|
| Audience | teachers, designers, regulators | students |
| URLs | `/teacher/`, `/designer/`, `/regulation/` | `/eleve/` |
| Rendering | Django templates, server-side | React SPA |
| Styling | Bootstrap 5.3 (CDN) | project CSS |

`/` is not a space: it redirects to the account's primary space
(`primary_space`, `apps/accounts/decorators.py`).

Both run in the same Django process and share one PostgreSQL database. The SPA is
bundled by django-vite and mounted on `#arena-root`.

## Features by role

**Students** — only the content assigned to their class, interactive quizzes with
immediate scoring and feedback, badges.

**Teachers** — classes and invitation codes, progress tracking, session
completion, activity selection and ordering, class-local activities, shared
activity bank, a sequence library with direct assignment.

**Designers** — authoring workspace for subjects, chapters, sequences and
sessions; quizzes; submit a sequence for review; fork a rejected sequence.

**Regulators** — a single review workflow, second-review requests, devalidation
with a mandatory reason, aggregate statistics on validated sequences.

## Sequence lifecycle

A sequence moves through four states (`SequenceStatus`, `apps/pedagogy/models.py`):
`DRAFT`, `SUBMITTED`, `VALIDATED`, `ARCHIVED`. Every transition goes through
`workflow.apply()` (`apps/regulation/workflow.py`), which checks the caller's role
and the starting state, stamps the dates and writes a `ReviewAction`:

| Action | From | To | Role |
|---|---|---|---|
| `submit_content` | DRAFT | SUBMITTED | Concepteur |
| `cancel_submission` | SUBMITTED | DRAFT | Concepteur |
| `request_second_review` | SUBMITTED | SUBMITTED | Régulateur |
| `validate_content` | SUBMITTED | VALIDATED | Régulateur |
| `reject_content` | SUBMITTED | ARCHIVED | Régulateur |
| `invalidate_content` | VALIDATED | DRAFT | Régulateur |
| `abandon` | VALIDATED | ARCHIVED | Régulateur |
| `auto_archive` | SUBMITTED | ARCHIVED | — |

A rejection archives the sequence; to rework it, fork it. Validation makes a
sequence prescriptible, so there is no separate publication step. Chapters,
sessions and activities have no status of their own: they follow their sequence.

## Roles

Roles are Django Groups with fixed French names: `Élève`, `Enseignant`,
`Concepteur`, `Régulateur`, `Administrateur`. Read them only through
`get_user_roles` and the `role_required` / `is_teacher` / `is_designer` /
`is_regulator` helpers (`apps/accounts/decorators.py`), never by querying groups
directly. There is no inheritance: a regulator account also carries the
`Concepteur` group because it was granted at creation (`ROLE_DEFAULTS`). Accounts
are created in `/admin/`, where the add form asks for a single role.

## What a student sees

A sequence is visible only if it is assigned to one of the student's classes
(`can_student_access_sequence`, `apps/classroom/utils.py`): `VALIDATED` for
everyone, `SUBMITTED` only to the class's main teacher, when they created it. An
activity is reachable when it is selected for the class or local to it, its
sequence is visible and its session is included. Outside the preview of a
`SUBMITTED` sequence, the session must also be validated, as must the
session-activity link.

## Getting started

Requires Python, PostgreSQL and Node. From `backend/`:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

Copy `backend/.env.example` to `backend/.env`, then fill in `SECRET_KEY` and the
`DB_*` values. Create the PostgreSQL role and database they name:

```bash
sudo -u postgres createuser --pwprompt revisetech_user
sudo -u postgres createdb -O revisetech_user revisetech_db
```
Run the migrations and the server:

```bash
./.venv/bin/python manage.py migrate
./.venv/bin/python manage.py runserver
```
In development, Django pages load their assets from Vite (`DJANGO_VITE` uses
`dev_mode = DEBUG`), so start it too:

```bash
cd frontend
npm install
npm run dev
```


## AI assistant (MCP)

The designer workspace exposes a Model Context Protocol server over stdio. Start it from `backend/` with a designer account:

```bash
./.venv/bin/python manage.py mcp --user Concepteur1
```

`--user` defaults to the `MCP_USER` environment variable. Register the command
in the MCP client; for example:

```json
{
  "mcpServers": {
    "revisetech": {
      "command": "/path/to/revisetech/backend/.venv/bin/python",
      "args": ["manage.py", "mcp", "--user", "Concepteur1"],
      "cwd": "/path/to/revisetech/backend"
    }
  }
}
```

The read tools are `get_schema`, `get_prompt`, `list_chapters`, `list_sequences`
and `get_sequence`. Three import tools (`import_sequence_plan`,
`append_sessions`, `import_session_detail`) validate a plan against its schema
and write it as a draft owned by the connected designer. `append_sessions`
needs a draft sequence and `import_session_detail` a session of a draft
sequence; nothing is ever submitted, validated or deleted.


## AI generation

Designers and teachers can generate a sequence, a batch of sessions, a session
outline or an activity from an editable document (`.docx`, `.pptx`, `.tex` or
`.xml`). Generation is disabled by default: set `AI_GENERATION_ENABLED=True` and
`DEEPSEEK_API_KEY` in `backend/.env`. The document is sent to DeepSeek, outside
the European Union; it must not contain any student's personal data.

The advanced method remains available: copy a prompt from the prompt library,
join its JSON schema and paste the model's answer into the matching "Schéma et
prompt" page. Designer generation creates draft content; teacher generation
prefills the local activity form before saving.

AI use is governed by [docs/ai.md](docs/ai.md). Written-answer grading is
disabled by default (`AI_WRITTEN_GRADING_ENABLED=False`) and must remain off
until the data protection officer has given an opinion and students and their
families have been informed.


## Tests and checks

```bash
cd backend && ./.venv/bin/python manage.py test apps --settings=config.settings_test
cd backend && ./.venv/bin/ruff check .
cd frontend && npm run lint
cd frontend && npm run build
```

Always pass `--settings=config.settings_test` and scope discovery to `apps`. 
The test settings replace PostgreSQL with in-memory SQLite and PBKDF2 with MD5, 
so the full suite runs in seconds. While iterating, run only the app or module you changed:

```bash
cd backend && ./.venv/bin/python manage.py test apps.learning --settings=config.settings_test
```

The build writes `frontend/dist/manifest.json`, which django-vite reads outside `DEBUG`.

## Project layout

```text
backend/
  config/      Django project: settings, URLs, WSGI
  apps/        accounts, authoring, classroom, core, learning, pedagogy, regulation
  templates/   Django templates for the Atelier
frontend/      React SPA for the Arena, bundled by Vite
docs/schema.md database schema reference
```
`misc/` holds the journals and local scripts; it is ignored by Git.

## Roadmap

The lifecycle refactor and the J13 designer workspace are closed. What remains:

- **J5** — deployment: database, backup and restore drill, Docker image, static
  files, legal notice.
- **J14–J15** — notifications: the suggestion bell persists and clears per
  student; the J-7 and J-24h archiving notices are still to come.
- **J16–J20** — AI: provider key, prompt-generated activities and quizzes, local
  model study.
