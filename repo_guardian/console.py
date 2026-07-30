"""Readable, colored console output. Falls back to plain print() if rich isn't installed."""
try:
    from rich.console import Console
    _console = Console()
    _HAS_RICH = True
except ImportError:
    _HAS_RICH = False


def info(msg: str) -> None:
    if _HAS_RICH:
        _console.print(f"[cyan]->[/cyan] {msg}")
    else:
        print(f"-> {msg}")


def success(msg: str) -> None:
    if _HAS_RICH:
        _console.print(f"[green]OK[/green]  {msg}")
    else:
        print(f"OK  {msg}")


def warn(msg: str) -> None:
    if _HAS_RICH:
        _console.print(f"[yellow]WARN[/yellow] {msg}")
    else:
        print(f"WARN {msg}")


def error(msg: str) -> None:
    if _HAS_RICH:
        _console.print(f"[red]FAIL[/red] {msg}")
    else:
        print(f"FAIL {msg}")


def rule(title: str = "") -> None:
    if _HAS_RICH:
        _console.rule(title)
    else:
        print("=" * 60)
        if title:
            print(title)


def short_error(exc: Exception, max_len: int = 200) -> str:
    """Collapse a (possibly huge) exception into a one-line summary instead of a raw dump."""
    text = str(exc)
    # Pull out an HTTP status code if present (e.g. "429 RESOURCE_EXHAUSTED...")
    first_line = text.strip().splitlines()[0] if text.strip() else type(exc).__name__
    if len(first_line) > max_len:
        first_line = first_line[:max_len].rstrip() + "..."
    return first_line
