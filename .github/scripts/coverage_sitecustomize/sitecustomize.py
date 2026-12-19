"""Enable coverage in subprocess Python processes when requested by CI."""

import os

if os.environ.get("COVERAGE_PROCESS_START"):
    import coverage

    coverage.process_startup()
