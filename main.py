"""Entry point: ``python main.py`` starts the Keyboard Acoustic Analyzer.

Adds ``src/`` to the import path so the app runs without installing the package.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from kaa.gui.main_window import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
