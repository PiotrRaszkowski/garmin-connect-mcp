"""Command-line entry point for Garmin Connect MCP."""

import argparse
import sys
from collections.abc import Sequence

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_PATH = "/mcp"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="garmin-connect-mcp",
        description="Model Context Protocol server for Garmin Connect.",
    )
    parser.add_argument(
        "command",
        nargs="?",
        choices=["auth", "help"],
        help="'auth' runs the interactive authentication setup instead of the server",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default="stdio",
        help="transport to serve on (default: stdio)",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"bind address for --transport http (default: {DEFAULT_HOST})",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"bind port for --transport http (default: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--path",
        default=DEFAULT_PATH,
        help=f"url path for --transport http (default: {DEFAULT_PATH})",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    """Run the MCP server or a supported subcommand."""
    parser = _build_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))

    if args.command == "help":
        parser.print_help()
        return

    if args.command == "auth":
        from .scripts.setup_auth import main as auth_main

        auth_main()
        return

    from .server import main as server_main

    server_main(
        transport=args.transport,
        host=args.host,
        port=args.port,
        path=args.path,
    )


if __name__ == "__main__":
    main()
