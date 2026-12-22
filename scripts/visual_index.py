# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src.guqin.visual_index import main

    main()
