"""Make worker output deterministic UTF-8 when Tauri captures its pipes."""

import sys


def _configure_utf8(stream):
    try:
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError):
        # Some embedding environments expose streams that cannot be reconfigured.
        pass


_configure_utf8(sys.stdout)
_configure_utf8(sys.stderr)
