# Changelog

All notable changes to Revisetech are recorded here.

## 2026-12-24 — Missing commit messages from 23–24 December

Seven commits landed with a single backslash as their message during the 23–24
December work. Their content is recorded here instead of rewriting published
history:

- `8a15fb7` — extract student views into domain modules (`quiz`, `home`,
  `sequences`, `sessions`, `suggestions`, `challenges`, `whiteboard`) and move
  badge rules to `apps/learning/badges.py`.
- `329ccea` — split classroom views into `classes.py` and `results.py`, and
  split the authoring, classroom, learning and pedagogy tests into packages.
- `3f2c9d9` — translate French comments and docstrings into English in
  accounts, authoring and classroom.
- `6d7eea3` — translate French comments and docstrings into English in core
  views and the visibility snapshot command.
- `29e2e42` — translate French comments and docstrings into English in
  learning, pedagogy, regulation and the frontend.
- `dcda300` — add the GitHub Actions workflow with backend, frontend and
  secret-scan jobs.
- `24784d8` — pass the process environment to the MCP server test subprocess.
