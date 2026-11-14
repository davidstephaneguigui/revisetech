# Revisetech

**Revisetech** is a modern, modular Learning Management System (LMS) designed for technology students (initially STI2D). Conceived by a contract teacher, it bridges the gap between rigid institutional frameworks and daily classroom reality. 

The project is designed as a "mobile-first" Progressive Web App (PWA), offering a fluid, app-like experience for students, while providing teachers and administrators with powerful, secure content management tools.

## 🏛️ The Core Philosophy: The Two Faces of Revisetech

Unlike traditional monolithic applications, Revisetech is built on a strict separation of concerns, effectively creating **two distinct applications sharing a single database**:

1.  **The Backend (The Atelier)**
    *   **Territory:** Teachers, Designers, Regulators (merged Referees/Supervisors).
    *   **Purpose:** Content creation, validation, workflow management, and statistics.
    *   **Tech:** Django (Server-Side Rendering, secure forms, Chart.js).
    *   **Philosophy:** Robustness, security, and pedagogical complexity.

2.  **The Frontend (The Arena)**
    *   **Territory:** Students.
    *   **Purpose:** Consuming courses, taking interactive quizzes, receiving immediate feedback, and gamification (badges, progress).
    *   **Tech:** React (Single Page Application, API-driven).
    *   **Philosophy:** Fluidity, reactivity, and seamless UX.

*These two faces communicate exclusively via a secure API.*

## ✨ Features by Role

### For Students (The Arena)
*   **Interactive Learning:** Consume customized content (only what the teacher has assigned).
*   **Dynamic Quizzes:** Real-time score calculation, immediate visual feedback, and badge rewards.
*   **PWA Ready:** Designed to be installable on mobile devices and usable offline (Roadmap).
*   **Personalized Follow-up:** Receive targeted revision suggestions from teachers.

### For Teachers
*   **Class Management:** Create classes, generate invitation codes, and track student progress.
*   **Pedagogical Freedom:** Track session completion, select/reorder activities, and create *local* activities specific to their class.
*   **Activity Bank:** Browse, import, and propose activities shared by other teachers.

### For Designers
*   **Workshop:** Dedicated space to create subjects, chapters, sequences, and sessions.
*   **Content Creation:** Build courses, practical work, and quizzes.
*   **AI-Assisted Generation:** (Upcoming) Use AI to generate course skeletons as a starting point.

### For Regulators (Formerly Referee & Supervisor)
*   **Unified Workflow:** A single, streamlined role responsible for both pedagogical validation and final publication.
*   **Quality Control:** Review, validate, or reject intentions and contents. Manage the "Second Review" process for objectivity.
*   **Analytics:** View aggregated statistics on published sequences without accessing individual student grades.

## 🏗️ Architecture & Tech Stack

The project follows the **Domain-Driven Design (DDD)** principles. All Django apps live inside `backend/apps/`:

*   `accounts`: Identity, users, and role hierarchy.
*   `pedagogy`: Pure data models (Subject, Chapter, Sequence, Session, Activity).
*   `authoring`: The Designer's workspace.
*   `regulation`: The unified validation and publication workflow (formerly `review` & `publishing`).
*   `classroom`: The Teacher's space (pedagogical freedom).
*   `learning`: The Student's data layer (API endpoints).
*   `core`: Cross-cutting dashboard views.

**Environment & Stack:**
*   **Backend:** Python 3.14, Django 6.x, SQLite (Dev).
*   **Frontend:** React, Vite, Bootstrap 5 (for the Atelier).
*   **Environment:** WSL 2 (Ubuntu) + VS Code (Remote).

## 🚀 Local Installation (WSL Environment)

The project is optimized to run in a Linux environment via WSL 2.

**Prerequisites:** Windows 11, WSL 2 (Ubuntu), VS Code with "Remote - WSL" extension.

### Steps

1. **Clone the repository:**
```bash
git clone https://github.com/davidstephaneguigui/revisetech.git
cd revisetech

1. **Clone the repository:**
```bash
git clone https://github.com/davidstephaneguigui/revisetech.git
cd revisetech
```

2. **Create and activate the virtual environment:**
```bash
python -m venv .venv

# On Windows:
.\.venv\Scripts\activate

# On Mac/Linux:
source .venv/bin/activate
```

3. **Install dependencies:**
```bash
pip install -r requirements.txt
```

4. **Apply database migrations:**
```bash
python manage.py migrate
```

5. **Create a superuser (Administrator):**
```bash
python manage.py createsuperuser
```

6. **Run the development server:**
```bash
python manage.py runserver
```

The application will be available at `http://127.0.0.1:8000/`.
The admin panel is available at `http://127.0.0.1:8000/admin/`.

## 📝 Development Rules

*   **Code and comments:** Written exclusively in English.
*   **User Interface:** Entirely in French.
*   **Methodology:** Step-by-step resolution mode for complex tasks.
*   **Versioning:** One commit per stable feature with a clear message in English.


🗺️ Roadmap (Next Steps)
☑ Secure the API and workflow (Audit fixes).
☑ Merge Referee/Supervisor into a single "Regulator" role.
□ Install Django REST Framework (DRF) for the Arena API.
□ Migrate the student interface to React (LessonRunner).
□ Integrate AI (LLM) for course skeleton generation.
□ PWA integration (Service Worker & Offline mode).


---
*Project developed by David Guigui.*