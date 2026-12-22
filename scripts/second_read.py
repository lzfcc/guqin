from pathlib import Path
import sys

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src.guqin.second_read import main

    main()
