"""Allow ``python -m focus_exe``."""

import sys

from focus_exe.main import main

if __name__ == "__main__":
    sys.exit(main())
