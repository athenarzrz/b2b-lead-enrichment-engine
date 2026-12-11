import asyncio
import json
from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from lead_enrichment.config import get_settings
from lead_enrichment.models import RunSummary
from lead_enrichment.pipeline import run_pipeline
from lead_enrichment.storage import LeadStorage

app = typer.Typer(help="B2B Lead Intelligence, Discovery & AI Enrichment CLI")
console = Console()


def _print_summary(summary: RunSummary, db_path: Path) -> None:
    table = Table(
        title=f"Enriched Leads ({summary.succeeded}/{summary.total_targets} succeeded | {summary.duration_ms}ms)"
    )
    table.add_column("Company", style="bold cyan")
    table.add_column("Industry")
    table.add_column("ICP", justify="right", style="bold green")
    table.add_column("MX")
    table.add_column("Emails")
    table.add_column("Stack")
    table.add_column("Cold Email Subject")

    for lead in summary.leads:
        mx_label = f"OK ({lead.mx_provider})" if lead.mx_valid else lead.mx_provider
        emails = ", ".join(e.email for e in lead.emails[:2]) or "-"
        stack = ", ".join(lead.tech_stack[:4]) or "-"
        table.add_row(
            f"{lead.company_name}\n[dim]{lead.domain} ({len(lead.pages_crawled)}p)[/dim]",
            lead.industry,
            str(lead.icp_score),
            mx_label,
            emails,
            stack,
            lead.cold_email.subject,
        )

    console.print(table)
    console.print(
        f"[green]Saved to[/green] {db_path} | Run #{summary.run_id} ({summary.mode}) | "
        f"High-ICP (>=75): [bold]{summary.high_icp_count}[/bold]"
    )


@app.command()
def discover(
    query: Annotated[str, typer.Argument(help="Niche query, e.g. 'B2B hubspot revops agency'.")],
    limit: Annotated[int, typer.Option("--limit", "-n", help="Max unique company domains.")] = 8,
    concurrency: Annotated[
        int | None, typer.Option("--concurrency", "-c", help="Max concurrent requests.")
    ] = None,
) -> None:
    """Discover real B2B companies for a niche query, crawl them, verify MX, and score ICP."""
    settings = get_settings()
    summary = asyncio.run(
        run_pipeline([], query=query, limit=limit, concurrency=concurrency, settings=settings)
    )
    _print_summary(summary, settings.lead_db_path)


@app.command()
def run(
    demo: Annotated[
        bool, typer.Option("--demo", help="Run on built-in offline B2B demo dataset.")
    ] = False,
    url: Annotated[
        list[str] | None, typer.Option("--url", "-u", help="Target URL/domain (repeatable).")
    ] = None,
    input_file: Annotated[
        Path | None,
        typer.Option("--input", "-i", help="Text file with one target domain/URL per line."),
    ] = None,
    concurrency: Annotated[
        int | None, typer.Option("--concurrency", "-c", help="Max concurrent requests.")
    ] = None,
) -> None:
    """Scrape target URLs or built-in demo fixtures, enrich leads, and store in SQLite."""
    urls: list[str] = list(url or [])
    if input_file is not None:
        if not input_file.exists():
            console.print(f"[red]Input file not found:[/red] {input_file}")
            raise typer.Exit(code=1)
        urls.extend(
            line.strip()
            for line in input_file.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        )

    if not demo and not urls:
        console.print("[yellow]Provide --demo, --url <url>, or --input <file>.[/yellow]")
        raise typer.Exit(code=1)

    settings = get_settings()
    summary = asyncio.run(run_pipeline(urls, demo=demo, concurrency=concurrency, settings=settings))
    _print_summary(summary, settings.lead_db_path)


@app.command()
def inspect(
    domain: Annotated[str, typer.Argument(help="Domain stored in SQLite, e.g. northstarrevops.co")],
) -> None:
    """Display full 4-axis breakdown, signals, and cold email draft for a stored lead."""
    settings = get_settings()
    lead = LeadStorage(settings.lead_db_path).get_lead(domain)
    if lead is None:
        console.print(f"[red]Lead not found in {settings.lead_db_path}:[/red] {domain}")
        raise typer.Exit(code=1)

    sb = lead.score_breakdown
    info = (
        f"[bold]{lead.company_name}[/bold] ({lead.domain}) | Industry: {lead.industry}\n"
        f"ICP Score: [bold green]{lead.icp_score}/100[/bold green] "
        f"(Fit {sb.fit_signals}/35 · Tech {sb.tech_maturity}/25 · "
        f"Growth {sb.growth_signals}/20 · Contact {sb.contactability}/20)\n"
        f"MX: {lead.mx_provider} (valid={lead.mx_valid}) | Pages: {', '.join(lead.pages_crawled)}\n"
        f"Emails: {', '.join(f'{e.email} [{e.category}]' for e in lead.emails) or 'None'}\n"
        f"Stack: {', '.join(lead.tech_stack) or 'None'} | Booking: {', '.join(lead.booking_tools) or 'None'}\n"
        f"Hiring Roles: {', '.join(lead.hiring_roles) or 'None'}\n\n"
        f"[bold cyan]Cold Email Draft[/bold cyan]\n"
        f"Subject: {lead.cold_email.subject}\n\n{lead.cold_email.body}"
    )
    console.print(Panel(info, title="Lead Inspector", expand=False))


@app.command()
def web(
    host: Annotated[str, typer.Option("--host", help="Bind host.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Bind port.")] = 8000,
) -> None:
    """Start the FastAPI SaaS dashboard and n8n webhook server."""
    uvicorn.run("lead_enrichment.web:app", host=host, port=port, reload=False)


@app.command()
def export(
    fmt: Annotated[str, typer.Option("--format", "-f", help="Export format: csv or json.")] = "csv",
    output: Annotated[
        Path, typer.Option("--output", "-o", help="Output file path.")
    ] = Path("exports/leads.csv"),
    min_score: Annotated[int, typer.Option("--min-score", help="Minimum ICP score.")] = 0,
) -> None:
    """Export stored leads to CSV or JSON."""
    settings = get_settings()
    storage = LeadStorage(settings.lead_db_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    fmt_lower = fmt.lower()
    if fmt_lower == "csv":
        output.write_text(storage.export_csv(min_score=min_score), encoding="utf-8")
    elif fmt_lower == "json":
        leads = storage.list_leads(min_score=min_score)
        output.write_text(
            json.dumps([item.model_dump(mode="json") for item in leads], indent=2),
            encoding="utf-8",
        )
    else:
        console.print(f"[red]Unsupported format:[/red] {fmt}. Use csv or json.")
        raise typer.Exit(code=1)

    console.print(f"[green]Exported leads to[/green] {output}")


if __name__ == "__main__":
    app()
