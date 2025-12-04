# Django Query Autopsy

Small demo Django project that demonstrates query behavior and allows experimenting with ORM queries, optimization, and debugging.

## Project layout

- `manage.py` - Django CLI entrypoint.
- `db.sqlite3` - SQLite database used for development/testing.
- `query_optimizer/` - Django app containing models, views and tests used by the demo.
- `smart_django/` - Django project settings and URL configuration.

## Requirements

- Python 3.11+ (project used CPython 3.12 in workspace cache; 3.11 or 3.12 should work)
- pip
- virtualenv (optional but recommended)

## Setup (Windows - cmd.exe)

1. Create and activate a virtual environment:

```cmd
python -m venv .venv
.\.venv\Scripts\activate
```

2. Upgrade pip and install dependencies (this project uses Django). If you don't have a `requirements.txt`, install Django directly:

```cmd
python -m pip install --upgrade pip
pip install django
```

3. Ensure the database is migrated (this project includes migrations):

```cmd
python manage.py migrate
```

4. (Optional) Create a superuser to access the admin:

```cmd
python manage.py createsuperuser
```

## Running the development server

```cmd
python manage.py runserver
```

Open http://127.0.0.1:8000/ in your browser. The app's URLs are in `query_optimizer/urls.py` and project URLs in `smart_django/urls.py`.

## Running tests

Run the Django test suite for the `query_optimizer` app:

```cmd
python manage.py test query_optimizer
```

## Notes for contributors

- The app contains migrations under `query_optimizer/migrations/`.
- Database is SQLite by default. For heavier testing consider a different DB backend and update `smart_django/settings.py`.
- If you add dependencies, create a `requirements.txt` with `pip freeze > requirements.txt`.

## Troubleshooting

- If you see import errors, ensure the virtual environment is activated and Django is installed into it.
- If migrations fail, try deleting `db.sqlite3` and re-running `python manage.py migrate` (this will remove local data).

## Contact

If you need help, open an issue in the repository with the failing command and full traceback.
