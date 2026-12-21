web: python -m database.manage_migrations --apply && gunicorn --bind 0.0.0.0:${PORT:-8000} --workers 2 --threads 4 --timeout 60 wsgi:app
