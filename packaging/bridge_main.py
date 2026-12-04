"""Entry point of ukiyomi-bridge.exe: Yomitan API bridge, launched by the browser.

    ukiyomi-bridge.exe --uninstall    (launched by the uninstaller: removes Ukiyomi's bridge keys)
"""
import sys

from ukiyomi.bridge import main
from ukiyomi.native import uninstall_bridge

if __name__ == "__main__":
    if sys.argv[1:] == ["--uninstall"]:
        uninstall_bridge()
        sys.exit(0)
    sys.exit(main())
