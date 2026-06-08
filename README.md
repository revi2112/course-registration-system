# 🎓 Course Registration System

A full-stack web application built with **Django 6** that manages course registration for students, instructors, and administrators. The system enforces real-world academic constraints — prerequisite validation, schedule conflict detection, and capacity management — through a clean service layer with atomic database transactions.

---

## Features

### Role-Based Access
- **Students** — Browse course offerings by semester, enroll/drop courses, view active enrollments
- **Instructors** — Dashboard showing current semester's assigned course offerings and meeting schedules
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

All checks run inside a single `@transaction.atomic` block — either everything succeeds or nothing is written.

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
- Python 3.10+
- pip

### Setup

```bash
# Clone the repo
git clone https://github.com/revi2112/course-registration-system.git
cd course-registration-system

# Create and activate virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# Install dependencies
pip install django

# Apply migrations
python manage.py migrate

# Create a superuser (admin access)
python manage.py createsuperuser

# Run the development server
python manage.py runserver
```

Then open [http://localhost:8000](http://localhost:8000) in your browser.

### Creating Test Data

Use the Django Admin at [http://localhost:8000/admin](http://localhost:8000/admin) to:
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
