"""Stable command line entry point; legacy M0 options remain supported."""
import sys
from . import __version__

HELP = """Faultline — local crash-test laboratory for agent reliability

Commands:
  run [options]          Run the synthetic reference matrix
  agentswarm [options]   Probe a trusted local AgentSwarm executable
  sdk [options]          Run the optional pinned Agents SDK checkpoint matrix
  render REPORT [options]  Render existing JSON evidence as Markdown

Examples:
  faultline run --transport http --policy blind-retry --fault lost-ack --json report.json
  faultline render report.json --output report.md
  faultline run --policy keyed-retry --strict

No actual model, credentials or production endpoints are needed.
Legacy options such as faultline --policy keyed-retry still work.
Use COMMAND --help for command-specific options.
"""

def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--help"], ["-h"]):
        print(HELP)
        return 0
    if args == ["--version"]:
        print(__version__)
        return 0
    command = args.pop(0) if args and not args[0].startswith("-") else "run"
    if command == "run":
        from .lab import main as run
    elif command == "agentswarm":
        from .adapters.agentswarm import main as run
    elif command == "sdk":
        from .adapters.openai_agents import main as run
    elif command == "render":
        from .reporting import main as run
    else:
        print(f"Unknown command: {command}. Use faultline --help.", file=sys.stderr)
        return 2
    return run(args)
