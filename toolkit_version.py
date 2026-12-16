#!/usr/bin/env python3
"""Public wrapper for :mod:`vibe_toolkit.version`.

The toolkit major version tracks the OpenCode line it is built for:
``1.x`` targets OpenCode v1, ``2.x`` adds native OpenCode v2 support while
remaining compatible with OpenCode v1. Compatibility is always determined by
``opencode --version``; never probe schema support with ``debug config --pure``
(removed in OpenCode v2).
"""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from vibe_toolkit.version import (  # noqa: E402,F401
    TOOLKIT_MAJOR,
    TOOLKIT_VERSION,
    OpenCodeInfo,
    detect_opencode,
    main,
    read_toolkit_version,
    summary,
)

if __name__ == "__main__":
    raise SystemExit(main())
