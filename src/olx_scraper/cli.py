"""CLI entrypoint for OLX → Trukker pipeline."""

import argparse
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

from olx_scraper.ai_structure import structure_offer
from olx_scraper.models import RawOffer
from olx_scraper.scrape_olx import scrape_offer
from olx_scraper.storage import add_offer, is_duplicate, update_offer_status
from olx_scraper.trukker_client import post_job

console = Console()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="OLX job offer → AI structuring → Trukker posting pipeline"
    )
    parser.add_argument("--url", required=True, help="OLX offer URL")
    parser.add_argument("--dry-run", action="store_true", help="Scrape + structure only, do not post")
    parser.add_argument("--headful", action="store_true", help="Show browser window")
    parser.add_argument("--force", action="store_true", help="Ignore deduplication")
    parser.add_argument("--save-html", action="store_true", help="Save HTML snapshot for debugging")
    args = parser.parse_args()

    url = args.url.strip()
    if "olx.pl" not in url and "olx." not in url:
        console.print("[red]URL should be an OLX offer page (olx.pl, etc.)[/red]")
        sys.exit(1)

    # Dedupe check
    source_id = _parse_source_id(url)
    if is_duplicate(url, source_id, force=args.force):
        console.print("[yellow]Offer already processed. Use --force to reprocess.[/yellow]")
        sys.exit(0)

    # Step 1: Scrape
    console.print(Panel("[bold]Step 1: Scraping OLX offer[/bold]", style="blue"))
    save_html = f"debug_{source_id or 'offer'}.html" if args.save_html else None
    save_screenshot = f"debug_{source_id or 'offer'}.png" if args.save_html else None

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Launching browser...", total=None)
        try:
            raw = scrape_offer(
                url,
                headful=args.headful,
                save_html_path=save_html,
                save_screenshot_path=save_screenshot,
            )
            progress.update(task, description="[green]Scrape complete[/green]")
        except Exception as e:
            console.print(f"[red]Scrape failed: {e}[/red]")
            add_offer(
                source_url=url,
                source_id=source_id,
                raw=RawOffer(source_url=url).model_dump(),
                status="failed",
                error=str(e),
            )
            sys.exit(1)

    raw_dict = raw.model_dump()
    console.print(f"  Title: {raw.title or '(none)'}")
    console.print(f"  Location: {raw.location or '(none)'}")
    console.print(f"  Phone: {raw.phone or '(not revealed)'}")
    if args.save_html:
        console.print(f"  Saved: {save_html}, {save_screenshot}")

    add_offer(
        source="olx",
        source_url=url,
        source_id=source_id,
        raw=raw_dict,
        status="scraped",
    )

    # Step 2: AI structure
    console.print(Panel("[bold]Step 2: AI structuring[/bold]", style="blue"))
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Calling OpenRouter...", total=None)
        try:
            structured = structure_offer(raw)
            progress.update(task, description="[green]Structuring complete[/green]")
        except Exception as e:
            console.print(f"[red]AI structuring failed: {e}[/red]")
            update_offer_status(url, status="failed", error=str(e))
            sys.exit(1)

    structured_dict = structured.model_dump()
    update_offer_status(url, status="structured", structured=structured_dict)
    console.print(Panel(json.dumps(structured_dict, indent=2, ensure_ascii=False), title="Structured payload"))

    if args.dry_run:
        console.print("[yellow]Dry-run: skipping Trukker POST[/yellow]")
        return

    # Step 3: Post to Trukker
    console.print(Panel("[bold]Step 3: Posting to Trukker[/bold]", style="blue"))
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Posting...", total=None)
        try:
            result = post_job(structured)
            progress.update(task, description="[green]Post complete[/green]")
        except Exception as e:
            console.print(f"[red]Post failed: {e}[/red]")
            update_offer_status(url, status="failed", error=str(e))
            sys.exit(1)

    if result.get("success"):
        job_id = result.get("data", {}).get("id") or result.get("data", {}).get("job_id")
        update_offer_status(
            url,
            status="posted",
            trukker_job_id=str(job_id) if job_id else None,
        )
        console.print(f"[green]Success! Job ID: {job_id}[/green]")
    else:
        update_offer_status(url, status="failed", error=result.get("error", "Unknown error"))
        console.print(f"[red]Post failed: {result.get('error', result)}[/red]")
        sys.exit(1)


def _parse_source_id(url: str) -> str | None:
    import re
    from urllib.parse import urlparse
    path = urlparse(url).path
    match = re.search(r"/oferta/(?:[^/]+-)?([a-zA-Z0-9]+)(?:\.html)?", path)
    return match.group(1) if match else None


if __name__ == "__main__":
    main()
