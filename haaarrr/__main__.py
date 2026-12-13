"""Entry point. [GIVEN] All the logic lives in cli.py so it can be tested.

Run with:  python -m haaarrr   (or just `haaarrr` after `pip install -e .`)
"""

import asyncio
import sys

from haaarrr.cli import main


def run() -> None:
    try:
        code = asyncio.run(main(sys.argv[1:]))
    except KeyboardInterrupt:
        code = 130
    sys.exit(code)


if __name__ == "__main__":
    run()
