# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow==12.1.1"]
# ///
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src.guqin.pages import main

    main()
