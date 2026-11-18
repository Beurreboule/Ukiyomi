"""Point d'entrée d'ukiyomi-bridge.exe : pont de l'API Yomitan, lancé par le navigateur.

    ukiyomi-bridge.exe --uninstall    (lancé par le désinstallateur : retire les clés du pont d'Ukiyomi)
"""
import sys

from ukiyomi.bridge import main, uninstall

if __name__ == "__main__":
    if sys.argv[1:] == ["--uninstall"]:
        uninstall()
        sys.exit(0)
    sys.exit(main())
