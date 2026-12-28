# 🎓 Course Registration System

[![Tests](https://github.com/revi2112/course-registration-system/actions/workflows/tests.yml/badge.svg)](https://github.com/revi2112/course-registration-system/actions/workflows/tests.yml)

A full-stack web application built with **Django 6** that manages course registration for students, instructors, and administrators. The system enforces real-world academic constraints — prerequisite validation, schedule conflict detection, and capacity management — through a clean service layer with atomic database transactions.

---

## Features

### Role-Based Access
- **Students** — Browse course offerings by semester, enroll/drop courses, join waitlists for full sections, view their weekly timetable and transcript (GPA and credits earned)
- **Instructors** — Dashboard of current and upcoming semesters' course offerings with meeting times, enrolled roster and waitlist count; download any roster as CSV
- **Admins** — Full Django Admin interface with inline editing, autocomplete search, and cross-model filtering across all entities

### Enrollment Business Logic (Service Layer)
Every enrollment request is validated against five independent checks before any data is written:

| Check | Description |
|---|---|
| Already Enrolled | Prevents duplicate enrollment or waitlist entries |
| Offering Status | Blocks enrollment if section is `CLOSED` or `CANCELLED` |
| Capacity | Rejects enrollment when `enrolled_count >= max_capacity` |
| Prerequisites | Verifies all required courses appear in student's completed course history |
| Schedule Conflict | Detects day/time overlaps against all active enrollments in the same semester |

Each semester also has a credit limit (`max_credits`, default 18) that applies to enrolling, joining a waitlist, and promotion from a waitlist.

Enrollment and drop requests are also rejected outside the semester's registration window, and failing grades (`F`, `W`, `I`, `NP`) do not satisfy prerequisites.

All checks run inside a single `@transaction.atomic` block with the offering row locked (`select_for_update`) — either everything succeeds or nothing is written, and two students can never take the same last seat.

### Waitlist
- When a section is full, a student can **join the waitlist** (prerequisite and schedule checks still apply).
- When an enrolled student drops, the seat goes to the **first waitlisted student without a schedule conflict**; students who now have a conflict keep their place.
- Students see their waitlist position and can leave the waitlist at any time during registration.

### Course Cancellation
- Setting an offering to **Cancelled** in the admin (or using the "Cancel selected offerings" action) drops every enrolled and waitlisted student and frees all seats.
- Each affected student sees a one-time notice the next time they open the portal.

### Smart Data Modeling
- Self-referential `CoursePrerequisite` join table with a `CheckConstraint` preventing a course from being its own prerequisite and a `UniqueConstraint` preventing duplicate prerequisite entries
- `CourseOffering` scoped per semester with instructor/classroom assignment and real-time capacity tracking using Django's `F()` expressions for concurrency-safe counter updates
- `CourseMeeting` stores day-of-week + time slots per offering, enabling schedule conflict detection at enrollment time

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python, Django 6 |
| Database | SQLite (dev) / PostgreSQL-compatible |
| Auth | Django built-in authentication (session-based) |
| Admin | Django Admin with TabularInline, autocomplete_fields |
| Templates | Django Templates (server-rendered) |

---

## Project Structure

```
course-registration-system/
├── backend/                    # Django project config
│   ├── settings.py
│   ├── urls.py                 # Root URL config (auth + app routes)
│   ├── wsgi.py
│   └── asgi.py
├── course_registration/        # Main app
│   ├── models.py               # All domain models
│   ├── views.py                # Role-based view logic
│   ├── admin.py                # Admin configuration
│   ├── urls.py                 # App URL patterns
│   ├── apps.py
│   ├── services/
│   │   └── enrollment_service.py   # Business logic layer
│   ├── templates/
│   │   ├── base/
│   │   ├── student/
│   │   └── instructor/
│   └── migrations/
├── manage.py
└── db.sqlite3
```

---

## Getting Started

### Prerequisites
- Python 3.12+ (required by Django 6)
- pip

### Setup

```bash
# Clone the repo
git clone https://github.com/revi2112/course-registration-system.git
cd course-registration-system

# Create and activate virtual environment
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Apply migrations and load demo data
python manage.py migrate
python manage.py seed_demo

# Run the development server
python manage.py runserver
```

Then open [http://localhost:8000](http://localhost:8000) and log in as `student1`, `student2`, `prof1`, or `admin` (password `demo12345`).

### Configuration

Settings are read from environment variables (see `.env.example`):

| Variable | Default | Purpose |
|---|---|---|
| `DJANGO_DEBUG` | `1` via `manage.py`, `0` via `wsgi`/`asgi` | `1` for development, `0` for production |
| `DJANGO_SECRET_KEY` | dev key (only when `DEBUG=1`) | Required in production — startup fails without it |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated host names |
| `DJANGO_TIME_ZONE` | `UTC` | School's time zone (e.g. `America/New_York`); registration dates open and close at local midnight |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | *(empty)* | Comma-separated origins such as `https://courses.example.edu`; needed when served over HTTPS |

In production, run `python manage.py collectstatic` (files go to `staticfiles/`) so the admin keeps its styling.

### Running Tests

```bash
python manage.py test course_registration
```

GitHub Actions runs the same suite (plus a missing-migrations check) on every push and pull request — see `.github/workflows/tests.yml`.

### Creating Your Own Data

Beyond `seed_demo`, use the Django Admin at [http://localhost:8000/admin](http://localhost:8000/admin) to:
1. Create a **Department**
2. Create **Courses** and link prerequisites
3. Create a **Semester** with registration open/close dates
4. Create **Classrooms** and **CourseOfferings**
5. Create **Users** and assign **StudentProfile** or **InstructorProfile**

---

## Data Model Overview

```
User (Django built-in)
 ├── StudentProfile       (OneToOne)
 └── InstructorProfile    (OneToOne)

Department
 └── Course               (FK → Department)
      └── CoursePrerequisite  (self-referential join table)

Semester
CourseOffering            (FK → Course, Semester, InstructorProfile, Classroom)
 └── CourseMeeting        (FK → CourseOffering)

Enrollment                (FK → StudentProfile, CourseOffering)
CompletedCourse           (FK → StudentProfile, Course, Semester)
```
**Revathi Bhojanapalli**
[GitHub](https://github.com/revi2112) · [LinkedIn](https://www.linkedin.com/in/bhojanapalli-revathi-b595111b8/)
