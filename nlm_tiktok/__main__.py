from __future__ import annotations

import argparse
import sys

from . import common
from .common import CliError


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="nlm-tiktok",
        description="NotebookLM video -> TikTok: create, optionally edit, then publish via Buffer, "
                    "browser, or manual export. Nothing is published without --confirm.")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="<command>")
    from . import notebook, edit, manual, buffer, browser, doctor
    for mod in (doctor, notebook, edit, manual, buffer, browser):
        mod.register(sub)
    return p


def main(argv: list[str] | None = None) -> int:
    common.setup_io()
    args = build_parser().parse_args(argv)
    try:
        rc = args.func(args)
        return int(rc or 0)
    except CliError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return e.code
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return common.ERROR


if __name__ == "__main__":
    sys.exit(main())
