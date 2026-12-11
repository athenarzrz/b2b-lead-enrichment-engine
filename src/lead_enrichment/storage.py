import csv
import io
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from lead_enrichment.models import (
    ColdEmailDraft,
    ContactEmail,
    EnrichedLead,
    RunRecord,
    ScoreBreakdown,
)


class LeadStorage:
    """WAL-enabled SQLite persistence layer for enriched B2B leads and run history."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(leads)").fetchall()
            }
            if cols and "score_breakdown_json" not in cols:
                conn.execute("DROP TABLE leads")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS leads (
                    domain TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    company_name TEXT NOT NULL,
                    industry TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    pages_crawled_json TEXT NOT NULL,
                    emails_json TEXT NOT NULL,
                    social_links_json TEXT NOT NULL,
                    tech_stack_json TEXT NOT NULL,
                    booking_tools_json TEXT NOT NULL,
                    hiring_roles_json TEXT NOT NULL,
                    pain_points_json TEXT NOT NULL,
                    mx_valid INTEGER,
                    mx_provider TEXT NOT NULL,
                    icp_score INTEGER NOT NULL,
                    score_breakdown_json TEXT NOT NULL,
                    outreach_angle TEXT NOT NULL,
                    cold_email_json TEXT NOT NULL,
                    source_mode TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mode TEXT NOT NULL,
                    query_or_source TEXT NOT NULL,
                    total_targets INTEGER NOT NULL,
                    succeeded INTEGER NOT NULL,
                    failed INTEGER NOT NULL,
                    high_icp_count INTEGER NOT NULL,
                    duration_ms INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def _row_to_lead(self, row: sqlite3.Row) -> EnrichedLead:
        mx_raw = row["mx_valid"]
        mx_valid = None if mx_raw is None else bool(mx_raw)
        return EnrichedLead(
            domain=row["domain"],
            url=row["url"],
            company_name=row["company_name"],
            industry=row["industry"],
            summary=row["summary"],
            pages_crawled=json.loads(row["pages_crawled_json"]),
            emails=[ContactEmail.model_validate(e) for e in json.loads(row["emails_json"])],
            social_links=json.loads(row["social_links_json"]),
            tech_stack=json.loads(row["tech_stack_json"]),
            booking_tools=json.loads(row["booking_tools_json"]),
            hiring_roles=json.loads(row["hiring_roles_json"]),
            pain_points=json.loads(row["pain_points_json"]),
            mx_valid=mx_valid,
            mx_provider=row["mx_provider"],
            icp_score=row["icp_score"],
            score_breakdown=ScoreBreakdown.model_validate_json(row["score_breakdown_json"]),
            outreach_angle=row["outreach_angle"],
            cold_email=ColdEmailDraft.model_validate_json(row["cold_email_json"]),
            source_mode=row["source_mode"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def upsert_many(self, leads: list[EnrichedLead]) -> None:
        """Insert or update leads keyed by domain."""
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO leads (
                    domain, url, company_name, industry, summary,
                    pages_crawled_json, emails_json, social_links_json,
                    tech_stack_json, booking_tools_json, hiring_roles_json,
                    pain_points_json, mx_valid, mx_provider, icp_score,
                    score_breakdown_json, outreach_angle, cold_email_json,
                    source_mode, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(domain) DO UPDATE SET
                    url = excluded.url,
                    company_name = excluded.company_name,
                    industry = excluded.industry,
                    summary = excluded.summary,
                    pages_crawled_json = excluded.pages_crawled_json,
                    emails_json = excluded.emails_json,
                    social_links_json = excluded.social_links_json,
                    tech_stack_json = excluded.tech_stack_json,
                    booking_tools_json = excluded.booking_tools_json,
                    hiring_roles_json = excluded.hiring_roles_json,
                    pain_points_json = excluded.pain_points_json,
                    mx_valid = excluded.mx_valid,
                    mx_provider = excluded.mx_provider,
                    icp_score = excluded.icp_score,
                    score_breakdown_json = excluded.score_breakdown_json,
                    outreach_angle = excluded.outreach_angle,
                    cold_email_json = excluded.cold_email_json,
                    source_mode = excluded.source_mode,
                    created_at = excluded.created_at
                """,
                [
                    (
                        lead.domain,
                        lead.url,
                        lead.company_name,
                        lead.industry,
                        lead.summary,
                        json.dumps(lead.pages_crawled),
                        json.dumps([e.model_dump() for e in lead.emails]),
                        json.dumps(lead.social_links),
                        json.dumps(lead.tech_stack),
                        json.dumps(lead.booking_tools),
                        json.dumps(lead.hiring_roles),
                        json.dumps(lead.pain_points),
                        None if lead.mx_valid is None else int(lead.mx_valid),
                        lead.mx_provider,
                        lead.icp_score,
                        lead.score_breakdown.model_dump_json(),
                        lead.outreach_angle,
                        lead.cold_email.model_dump_json(),
                        lead.source_mode,
                        lead.created_at.isoformat(),
                    )
                    for lead in leads
                ],
            )

    def save_run(
        self,
        *,
        mode: str,
        query_or_source: str,
        total_targets: int,
        succeeded: int,
        failed: int,
        high_icp_count: int,
        duration_ms: int,
    ) -> int:
        """Persist a pipeline run record and return its ID."""
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO runs (
                    mode, query_or_source, total_targets, succeeded, failed,
                    high_icp_count, duration_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (mode, query_or_source, total_targets, succeeded, failed, high_icp_count, duration_ms, now),
            )
            return int(cur.lastrowid or 0)

    def list_runs(self, limit: int = 15) -> list[RunRecord]:
        """Return recent pipeline runs ordered newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [
            RunRecord(
                id=row["id"],
                mode=row["mode"],
                query_or_source=row["query_or_source"],
                total_targets=row["total_targets"],
                succeeded=row["succeeded"],
                failed=row["failed"],
                high_icp_count=row["high_icp_count"],
                duration_ms=row["duration_ms"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    def list_leads(
        self,
        *,
        min_score: int = 0,
        query: str = "",
        industry: str = "",
        mx_only: bool = False,
    ) -> list[EnrichedLead]:
        """Return leads sorted by ICP score descending, with optional filters."""
        sql = "SELECT * FROM leads WHERE icp_score >= ?"
        params: list[object] = [min_score]

        if mx_only:
            sql += " AND mx_valid = 1"

        if industry.strip():
            sql += " AND LOWER(industry) = ?"
            params.append(industry.strip().lower())

        if query.strip():
            like = f"%{query.strip().lower()}%"
            sql += (
                " AND (LOWER(domain) LIKE ? OR LOWER(company_name) LIKE ? "
                "OR LOWER(industry) LIKE ? OR LOWER(tech_stack_json) LIKE ? "
                "OR LOWER(emails_json) LIKE ?)"
            )
            params.extend([like, like, like, like, like])

        sql += " ORDER BY icp_score DESC, company_name ASC"

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_lead(row) for row in rows]

    def get_lead(self, domain: str) -> EnrichedLead | None:
        """Fetch a single lead by domain."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM leads WHERE domain = ?", (domain.lower(),)).fetchone()
        return self._row_to_lead(row) if row else None

    def delete_lead(self, domain: str) -> bool:
        """Delete a lead by domain; return True if deleted."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM leads WHERE domain = ?", (domain.lower(),))
            return cur.rowcount > 0

    def get_stats(self) -> dict[str, object]:
        """Compute KPI aggregates and distinct industries."""
        with self._connect() as conn:
            agg = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN icp_score >= 75 THEN 1 ELSE 0 END) AS high_icp,
                    SUM(CASE WHEN mx_valid = 1 THEN 1 ELSE 0 END) AS mx_verified,
                    COALESCE(ROUND(AVG(icp_score), 1), 0) AS avg_score
                FROM leads
                """
            ).fetchone()
            runs_count = conn.execute("SELECT COUNT(*) AS c FROM runs").fetchone()["c"]
            industries = [
                r["industry"]
                for r in conn.execute("SELECT DISTINCT industry FROM leads ORDER BY industry ASC").fetchall()
            ]
        return {
            "total_leads": int(agg["total"] or 0),
            "high_icp_count": int(agg["high_icp"] or 0),
            "mx_verified_count": int(agg["mx_verified"] or 0),
            "avg_icp_score": float(agg["avg_score"] or 0.0),
            "total_runs": int(runs_count or 0),
            "industries": industries,
        }

    def export_csv(self, *, min_score: int = 0) -> str:
        """Render stored leads as CSV string."""
        leads = self.list_leads(min_score=min_score)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "domain",
                "company_name",
                "industry",
                "icp_score",
                "mx_valid",
                "mx_provider",
                "emails",
                "tech_stack",
                "booking_tools",
                "hiring_roles",
                "pain_points",
                "outreach_angle",
                "cold_email_subject",
                "cold_email_body",
                "source_mode",
                "url",
            ]
        )
        for lead in leads:
            writer.writerow(
                [
                    lead.domain,
                    lead.company_name,
                    lead.industry,
                    lead.icp_score,
                    lead.mx_valid,
                    lead.mx_provider,
                    "; ".join(e.email for e in lead.emails),
                    "; ".join(lead.tech_stack),
                    "; ".join(lead.booking_tools),
                    "; ".join(lead.hiring_roles),
                    "; ".join(lead.pain_points),
                    lead.outreach_angle,
                    lead.cold_email.subject,
                    lead.cold_email.body,
                    lead.source_mode,
                    lead.url,
                ]
            )
        return buf.getvalue()
