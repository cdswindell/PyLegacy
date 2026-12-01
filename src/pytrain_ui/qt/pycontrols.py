"""Single-screen and widescreen layout launcher using the PyTrain lifecycle."""

import sys
from .pycab import main as cab_main


def main(args: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if args is None else args
    return cab_main(["--layout", "--width", "800", "--height", "480", *arguments])


if __name__ == "__main__":
    raise SystemExit(main())
