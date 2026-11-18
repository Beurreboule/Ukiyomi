"""Point d'entrée d'Ukiyomi.exe : sans argument, lance l'application (sinon, mêmes commandes que python -m ukiyomi)."""
import sys

from ukiyomi.__main__ import main

if __name__ == "__main__":
    main(sys.argv[1:] or ["run"])
