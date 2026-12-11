from pathlib import Path

from typer.testing import CliRunner

from lead_enrichment.cli import app as cli_app
from lead_enrichment.config import Settings, get_settings
from lead_enrichment.discovery import extract_root_url, is_company_domain
from lead_enrichment.dns_verify import classify_mx_host
from lead_enrichment.pipeline import run_pipeline
from lead_enrichment.scraper import (
    decode_cfemail,
    discover_priority_subpages,
    parse_company_html,
)
from lead_enrichment.storage import LeadStorage


def test_decode_cfemail_and_obfuscated_emails() -> None:
    # 0x42 XOR key -> "ops@vanguardfreight.io"
    assert decode_cfemail("422d32310234232c25372330262430272b252a366c2b2d") == "ops@vanguardfreight.io"

    html = """
    <html>
      <head>
        <title>Acme RevOps — Outbound Agency</title>
        <meta property="og:site_name" content="Acme RevOps" />
        <script type="application/ld+json">
          {"@type": "Organization", "name": "Acme RevOps", "industry": "RevOps", "email": "founders@acme.io"}
        </script>
        <script src="https://js.hs-scripts.com/123.js"></script>
      </head>
      <body>
        <p>Reach us at sales [at] acme [dot] io or via <a href="https://calendly.com/acme/call">Calendly</a>.</p>
        <a href="/careers">Hiring SDR &amp; Lead Researcher</a>
        <span class="__cf_email__" data-cfemail="422d32310234232c25372330262430272b252a366c2b2d">protected</span>
      </body>
    </html>
    """
    sig = parse_company_html("https://www.acme.io", html, page_path="/")
    emails = {e.email: e.category for e in sig.emails}
    assert emails["founders@acme.io"] == "decision_maker"
    assert emails["sales@acme.io"] == "sales_ops"
    assert "ops@vanguardfreight.io" in emails
    assert sig.jsonld_org_name == "Acme RevOps"
    assert sig.jsonld_industry == "RevOps"
    assert "HubSpot" in sig.tech_stack
    assert "Calendly" in sig.booking_tools
    assert "SDR / Outbound" in sig.hiring_roles


def test_discover_priority_subpages_filters_external_and_orders() -> None:
    html = """
    <html><body>
      <a href="https://external.com/contact">External</a>
      <a href="/careers">Careers</a>
      <a href="/pricing">Pricing</a>
      <a href="/about-us">About</a>
      <a href="/contact">Contact Us</a>
    </body></html>
    """
    subpages = discover_priority_subpages("https://acme.io", html, max_subpages=3)
    assert subpages == [
        "https://acme.io/contact",
        "https://acme.io/about-us",
        "https://acme.io/pricing",
    ]


def test_discovery_filters_aggregators() -> None:
    assert is_company_domain("https://www.northstarrevops.co/pricing") is True
    assert is_company_domain("https://www.linkedin.com/company/northstar") is False
    assert is_company_domain("https://clutch.co/profile/agency") is False
    assert extract_root_url("https://www.vanguardfreight.io/about") == "https://vanguardfreight.io"
    assert extract_root_url("https://g2.com/products/hubspot") is None


def test_classify_mx_host() -> None:
    assert classify_mx_host(["aspmx.l.google.com"]) == "Google Workspace"
    assert classify_mx_host(["acme-io.mail.protection.outlook.com"]) == "Microsoft 365"
    assert classify_mx_host(["mx.zoho.com"]) == "Zoho Mail"
    assert classify_mx_host(["mail.customhost.io"]) == "Custom MX"
    assert classify_mx_host([]) == "No MX"


async def test_run_pipeline_demo_breakdown_and_runs_history(tmp_path: Path) -> None:
    db_path = tmp_path / "v2_leads.db"
    settings = Settings(lead_db_path=db_path)

    summary = await run_pipeline([], demo=True, settings=settings)
    assert summary.mode == "demo"
    assert summary.run_id == 1
    assert summary.total_targets >= 8
    assert summary.succeeded == summary.total_targets
    assert summary.high_icp_count >= 2

    top = summary.leads[0]
    sb = top.score_breakdown
    assert top.icp_score == sb.fit_signals + sb.tech_maturity + sb.growth_signals + sb.contactability
    assert top.cold_email.subject
    assert top.company_name in top.cold_email.body

    storage = LeadStorage(db_path)
    assert len(storage.list_runs()) == 1
    assert storage.get_lead(top.domain) is not None
    assert "cold_email_subject" in storage.export_csv(min_score=75)


def test_cli_demo_inspect_and_export(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "cli_v2.db"
    out_csv = tmp_path / "out.csv"
    monkeypatch.setenv("LEAD_DB_PATH", str(db_path))
    get_settings.cache_clear()

    runner = CliRunner()
    res_run = runner.invoke(cli_app, ["run", "--demo"])
    assert res_run.exit_code == 0, res_run.output
    assert "Enriched Leads" in res_run.output

    res_inspect = runner.invoke(cli_app, ["inspect", "northstarrevops.co"])
    assert res_inspect.exit_code == 0, res_inspect.output
    assert "Cold Email Draft" in res_inspect.output

    res_export = runner.invoke(cli_app, ["export", "--format", "csv", "--output", str(out_csv)])
    assert res_export.exit_code == 0, res_export.output
    assert out_csv.exists()
    assert "vanguardfreight.io" in out_csv.read_text(encoding="utf-8")
