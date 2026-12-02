# INVIGILIX – Upgraded Centralized Faculty Allocation System
working live link :-  https://invigilix-v2.onrender.com

This version adds the requested Duty Status & Faculty Availability features.

## Added features

1. Faculty without duty for a selected examination/date/time.
2. Edit an already scheduled duty.
3. Delete a scheduled duty after or before the examination.
4. Completed duties automatically disappear from active duty lists after the examination end time.
5. Completed duty history remains available instead of destroying the record.
6. Faculty portal can check faculty without duty and download a PDF.
7. Admin portal can also generate the no-duty PDF.
8. Conflict validation is re-run when editing a duty.
9. Existing faculty, exam, hall, timetable, notification and conflict functionality is retained in this standalone upgraded implementation.

## Demo login

Admin:
- Username: `admin`
- Password: `admin123`

Faculty:
- Username: `bhavitha01`
- Password: `Bhavi123`

For production, set `ADMIN_PASSWORD` and `SECRET_KEY` as environment variables.

## Run locally

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000

## Render

Use:
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app`

The application initializes the SQLite schema automatically on first start.

## Important deployment note

SQLite on an ephemeral web-service filesystem is suitable for demonstration/testing but is not a durable production database. For a production deployment, migrate the database to PostgreSQL or attach appropriate persistent storage.
