"""Entry point of the packaged executables (D-108): see ``chancellor.app.frozen``."""

import sys

from chancellor.app.frozen import launch

if __name__ == "__main__":
    sys.exit(launch())
