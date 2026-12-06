"""`python -m greenspec ...` from the repo root runs the decision CLI."""

import os
import sys

# The app modules (config, decision, core, ...) import each other as top-level names.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from decision.cli import main  # noqa: E402

sys.exit(main())
