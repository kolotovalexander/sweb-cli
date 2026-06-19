"""__main__.py — Package entry point for `python -m sweb_cli`.

Delegates entirely to cli.main() as specified in ARCHITECTURE.md §9.
"""

from sweb_cli.cli import main

if __name__ == "__main__":
    main()
