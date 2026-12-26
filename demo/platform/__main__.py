"""Allow ``python -m demo.platform`` to run the demo platform CLI."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
