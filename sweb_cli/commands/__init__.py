"""
commands — subcommand modules for sweb-cli.

Each module exposes a register(subparsers, client_factory) function that
wires up its argparse sub-parser(s) and sets args.func to the handler.
"""
