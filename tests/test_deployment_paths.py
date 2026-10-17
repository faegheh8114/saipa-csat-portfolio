"""Regression test for a concrete issue found during LAN-deployment review:
StaticFiles/Jinja2Templates were originally constructed with relative paths
("app/static", "app/templates"), which only resolve correctly if the
process's current working directory happens to be the project root. A
Windows deployment started from a shortcut, a scheduled task, or any other
working directory would fail to find its own CSS/JS and templates. Fixed by
resolving both from Path(__file__), matching the pattern already used by
UPLOAD_DIR in app/importer.py."""
from pathlib import Path

from app.main import _STATIC_DIR
from app.templates_env import _TEMPLATES_DIR


def test_static_dir_is_absolute_not_cwd_dependent():
    assert _STATIC_DIR.is_absolute()
    assert _STATIC_DIR.name == "static"


def test_templates_dir_is_absolute_not_cwd_dependent():
    assert _TEMPLATES_DIR.is_absolute()
    assert _TEMPLATES_DIR.name == "templates"


def test_static_and_templates_dirs_actually_exist_on_disk():
    # Guards against the path resolving to *some* absolute path that's
    # simply wrong (e.g. pointing one directory too high).
    assert _STATIC_DIR.is_dir()
    assert _TEMPLATES_DIR.is_dir()
    assert (_STATIC_DIR / "css").is_dir()
    assert (_TEMPLATES_DIR / "base.html").is_file()
