"""Entry point for hosting (PythonAnywhere, gunicorn, etc.).

PythonAnywhere: point the WSGI file at this module (see DEPLOY.md).
gunicorn:       gunicorn wsgi:application
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app as application  # noqa: E402
