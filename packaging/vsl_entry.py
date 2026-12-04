"""Frozen entry point (absolute import, unlike ``python -m vsl``)."""

import sys

from vsl.main import main

if __name__ == "__main__":
    sys.exit(main())
