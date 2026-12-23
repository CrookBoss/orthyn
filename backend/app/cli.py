"""Command-line interface for Orthyn's architecture intelligence engine.

Provides terminal commands for scanning Python repositories against
``architecture.yaml`` rules, exporting deterministic ``ArchitectureSnapshot``
JSON payloads, and inspecting architectural violations with CI-friendly exit
codes.
"""

from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from app.core.models import EvidenceSource, Severity, Violation
from app.rules import ArchitectureConfigError
from app.services import AnalysisResult, run_architecture_analysis

app = typer.Typer(
    name="orthyn",
    help="Orthyn - Evidence-backend software architecture analyzer.",
    no_args_is_help=True,
)

_stdout_console = Console()
_stderr_console = Console(stderr=True)

_SEVERITY_RANK: dict[Severity, int] = {
    Severity.CRITICAL: 0,
    Severity.HIGH: 1,
    Severity.MEDIUM: 2,
    Severity.LOW: 3,
}

_SEVERITY_STYLE: dict[Severity, str] = {
    Severity.CRITICAL: "bold red",
    Severity.HIGH: "red",
    Severity.MEDIUM: "yellow",
    Severity.LOW: "cyan",
}


class OutputFormat(StrEnum):
    """Supported terminal output formats for CLI commands."""

    TABLE = "table"
    JSON = "json"


class FailThreshold(StrEnum):
    """Minimum violation severity that causes ``orthyn scan`` to exit with code 1."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


def _has_failing_violation(
    violations: list[Violation],
    threshold: FailThreshold,
) -> bool:
    """Return True if any violation meets or exceeds ``threshold``."""
    if threshold == FailThreshold.NONE:
        return False
    max_rank = _SEVERITY_RANK[Severity(threshold.value)]
    return any(_SEVERITY_RANK[v.severity] <= max_rank for v in violations)


def _format_violation_evidences(violation: Violation) -> str:
    """Format code-level file:line evidences for compact table display."""
    locations: list[str] = []
    for ev in violation.evidences:
        if ev.source_type != EvidenceSource.CODE:
            continue
        if ev.file_path and ev.line_number is not None:
            label = f"{ev.file_path}:{ev.line_number}"
        elif ev.file_path:
            label = ev.file_path
        else:
            label = ev.observed_value
        if label not in locations:
            locations.append(label)
    return "\n".join(locations) if locations else "-"


def _render_scan_table(result: AnalysisResult, console: Console) -> None:
    """Render a human-readable Rich summary panel and violation table."""
    snapshot = result.snapshot
    summary = snapshot.summary
    config_label = str(result.config_path) if result.config_path else "None (graph-only mode)"

    violation_color = "bold red" if summary.violation_count > 0 else "bold green"
    cycle_color = "bold yellow" if summary.cycle_count > 0 else "green"

    summary_lines = [
        f"[bold]Project:[/bold] {escape(snapshot.project_name)}",
        f"[bold]Root:[/bold]    {escape(str(result.project_path))}",
        f"[bold]Config:[/bold]  {escape(config_label)}",
        (
            f"[bold]Files:[/bold] {result.files_scanned}  |  "
            f"[bold]Nodes:[/bold] {summary.node_count}  |  "
            f"[bold]Edges:[/bold] {summary.edge_count}  |  "
            f"[bold]Cycles:[/bold] [{cycle_color}]{summary.cycle_count}[/{cycle_color}]  |  "
            f"[bold]Violation:[/bold] "
            f"[{violation_color}]{summary.violation_count}[/{violation_color}]"
        ),
    ]
    console.print(Panel("\n".join(summary_lines), title="Orthyn Architecture Scan", expand=False))

    if result.warnings:
        console.print(f"[yellow]Parse warnings ({len(result.warnings)}):[/yellow]")
        for warning in result.warnings:
            console.print(f"  [yellow]- {escape(warning)}[/yellow]")

    if not snapshot.violations:
        if result.config is None:
            console.print("[yellow]No architecture.yaml found - skipped rule evaluation.[/yellow]")
        else:
            console.print("[bold green]No architectural violations detected.[/bold green]")
        return

    table = Table(title="Architectural Violations", show_lines=True)
    table.add_column("Severity", no_wrap=True)
    table.add_column("Rule ID", style="bold")
    table.add_column("Dependency")
    table.add_column("Evidence")

    for violation in snapshot.violations:
        sev_style = _SEVERITY_STYLE[violation.severity]
        severity_cell = f"[{sev_style}]{violation.severity.value.upper()}[/{sev_style}]"
        if violation.source_id and violation.target_id:
            dep_cell = f"{escape(violation.source_id)} -> {escape(violation.target_id)}"
        else:
            dep_cell = escape(violation.source_id or violation.target_id or "-")
        evidence_cell = escape(_format_violation_evidences(violation))
        table.add_row(severity_cell, escape(violation.rule_id), dep_cell, evidence_cell)

    console.print(table)


@app.callback()
def main() -> None:
    """Orthyn — Evidence-backed software architecture analyzer."""


@app.command()
def scan(
    project_path: Annotated[
        Path,
        typer.Argument(
            help="Root directory of the Python project to scan.",
        ),
    ],
    config: Annotated[
        Path | None,
        typer.Option(
            "--config",
            "-c",
            help="Explicit path to architecture.yaml (defaults to <project_path>/architecture.yaml).",
        ),
    ] = None,
    output_format: Annotated[
        OutputFormat,
        typer.Option(
            "--format",
            "-f",
            case_sensitive=False,
            help="Terminal output format: 'table' or 'json'.",
        ),
    ] = OutputFormat.TABLE,
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            help="Write the ArchitectureSnapshot JSON payload to this file path.",
        ),
    ] = None,
    fail_on: Annotated[
        FailThreshold,
        typer.Option(
            "--fail-on",
            case_sensitive=False,
            help="Exit with code 1 when violations at or above this severity exist (or 'none').",
        ),
    ] = FailThreshold.LOW,
    strict_allow: Annotated[
        bool,
        typer.Option(
            "--strict-allow/--no-strict-allow",
            help="Enforce declared 'allow' rules as exclusive allowlists.",
        ),
    ] = True,
    include_external: Annotated[
        bool,
        typer.Option(
            "--include-external/--no-external",
            help="Include third-party imports as EXTERNAL nodes in the graph.",
        ),
    ] = True,
    include_stdlib: Annotated[
        bool,
        typer.Option(
            "--include-stdlib/--no-stdlib",
            help="Include Python standard-library import as EXTERNAL nodes.",
        ),
    ] = False,
) -> None:
    """Scan a Python codebase and report architectural violations."""
    try:
        result = run_architecture_analysis(
            project_path,
            config_path=config,
            include_external=include_external,
            include_stdlib=include_stdlib,
            strict_allow=strict_allow,
        )
    except (
        FileNotFoundError,
        NotADirectoryError,
        IsADirectoryError,
        ArchitectureConfigError,
    ) as exc:
        _stderr_console.print(f"[bold red]Error:[/bold red] {escape(str(exc))}")
        raise typer.Exit(code=2) from exc

    snapshot_json = result.snapshot.model_dump_json(indent=2)

    if output is not None:
        try:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(f"{snapshot_json}\n", encoding="utf-8")
        except OSError as exc:
            _stderr_console.print(
                f"[bold red]Error:[/bold red] Failed to write snapshot to '{escape(str(output))}': "
                f"{escape(str(exc))}"
            )
            raise typer.Exit(code=2) from exc

    if output_format == OutputFormat.JSON:
        typer.echo(snapshot_json)
        if output is not None:
            _stderr_console.print(f"[dim]Snapshot written to {escape(str(output))}[/dim]")
    else:
        _render_scan_table(result, _stdout_console)
        if output is not None:
            _stdout_console.print(f"[dim]Snapshot written to {escape(str(output))}[/dim]")

    if _has_failing_violation(result.snapshot.violations, fail_on):
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
