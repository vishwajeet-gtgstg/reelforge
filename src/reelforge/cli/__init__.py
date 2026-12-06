"""ReelForge CLI."""

__all__ = ["app"]


def __getattr__(name: str):  # noqa: ANN001, D103
    # Lazy: importing main eagerly made `python -m reelforge.cli.main` warn about
    # double-import (runpy found it in sys.modules before executing it as __main__).
    if name == "app":
        from reelforge.cli.main import app as _app

        return _app
    raise AttributeError(name)
