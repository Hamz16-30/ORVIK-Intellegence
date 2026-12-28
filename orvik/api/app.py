"""FastAPI backend exposing ORVIK Intelligence endpoints and serving the Stitch-faithful UI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from orvik.bench.sort_bench import run_sorting_benchmarks
from orvik.crawler.engine import CrawlConfig
from orvik.services.osm import fetch_osm_businesses
from orvik.services.platform import OrvikPlatform

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def _err(status: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "details": details or {}}},
    )


class CompanyCreate(BaseModel):
    name: str
    website: str = ""
    domain: str = ""
    category: str = ""
    city: str = ""
    country: str = ""
    address: str = ""
    postcode: str = ""
    phone: str = ""
    email: str = ""
    opening_hours: str = ""
    reg_no: str = ""
    brand: str = ""
    lead_stage: str = "New"


class CompanyUpdate(BaseModel):
    name: Optional[str] = None
    website: Optional[str] = None
    domain: Optional[str] = None
    category: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    address: Optional[str] = None
    postcode: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    opening_hours: Optional[str] = None
    reg_no: Optional[str] = None
    brand: Optional[str] = None
    lead_stage: Optional[str] = None


class CrawlRequest(BaseModel):
    seed_url: str
    mode: str = "bfs"
    max_depth: int = Field(default=2, ge=0, le=5)
    max_pages: int = Field(default=20, ge=1, le=500)
    max_domains: int = Field(default=1, ge=1, le=20)
    rate_limit_ms: int = Field(default=200, ge=0, le=5000)
    respect_robots: bool = True


class MergeRequest(BaseModel):
    keeper_id: str
    merged_id: str


class CollectionRequest(BaseModel):
    name: str
    description: str = ""
    company_ids: list[str] = []
    query: dict[str, Any] = {}


class CampaignRequest(BaseModel):
    name: str
    description: str = ""
    target_category: str = ""
    target_country: str = ""
    seed_url: str = ""


class CampaignRunRequest(BaseModel):
    seed_url: str = ""
    mode: str = "bfs"
    max_depth: int = Field(default=1, ge=0, le=5)
    max_pages: int = Field(default=10, ge=1, le=200)


class ScheduleRequest(BaseModel):
    name: str
    seed_url: str
    interval_seconds: int = 3600
    priority: int = 5
    mode: str = "bfs"
    missed_policy: str = "run_once"


class OSMImportRequest(BaseModel):
    south: float
    west: float
    north: float
    east: float
    limit: int = Field(default=150, ge=1, le=1000)


def create_app(db_path: str | Path = "data/orvik.db") -> FastAPI:
    app = FastAPI(title="ORVIK Intelligence", version="1.0.0")
    platform = OrvikPlatform(db_path=db_path)
    platform.start_scheduler_worker(poll_seconds=2.0)
    app.state.platform = platform

    static_dir = WEB_DIR / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/", response_class=HTMLResponse)
    def serve_index() -> HTMLResponse:
        html_path = WEB_DIR / "templates" / "index.html"
        if not html_path.exists():
            return HTMLResponse("<h1>ORVIK Intelligence UI missing.</h1>", status_code=500)
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        stats = platform.dashboard_stats()
        return {"status": "ok", "companies": stats["total_companies"], "crawl_jobs": stats["crawl_jobs"]}

    @app.get("/api/stats")
    def stats() -> dict[str, Any]:
        return platform.dashboard_stats()

    @app.get("/api/companies")
    def list_companies(
        q: str = "",
        country: str = "",
        category: str = "",
        lead_stage: str = "",
        min_quality: Optional[int] = Query(default=None, ge=0, le=100),
        max_quality: Optional[int] = Query(default=None, ge=0, le=100),
        sort_by: str = "quality_score",
        sort_dir: str = "desc",
        algorithm: str = "merge",
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=25, ge=1, le=200),
    ) -> dict[str, Any]:
        return platform.list_companies(
            q=q,
            country=country,
            category=category,
            lead_stage=lead_stage,
            min_quality=min_quality,
            max_quality=max_quality,
            sort_by=sort_by,
            sort_dir=sort_dir,
            algorithm=algorithm,
            page=page,
            page_size=page_size,
        )

    @app.get("/api/companies/{company_id}")
    def get_company(company_id: str) -> Response:
        rec = platform.get_company(company_id)
        if not rec:
            return _err(404, "NOT_FOUND", "Company not found.")
        rel = platform.get_relationship_view(center_id=company_id, max_depth=1, max_nodes=20)
        return JSONResponse({"company": rec, "relationships": rel})

    @app.post("/api/companies")
    def create_company(body: CompanyCreate) -> Response:
        try:
            rec = platform.add_company(body.model_dump())
            return JSONResponse(rec, status_code=201)
        except ValueError as exc:
            return _err(400, "VALIDATION_ERROR", str(exc))

    @app.patch("/api/companies/{company_id}")
    def patch_company(company_id: str, body: CompanyUpdate) -> Response:
        try:
            rec = platform.update_company(company_id, body.model_dump(exclude_none=True))
            return JSONResponse(rec)
        except KeyError:
            return _err(404, "NOT_FOUND", "Company not found.")

    @app.post("/api/import/csv")
    async def import_csv(file: UploadFile = File(...)) -> Response:
        try:
            data = await file.read()
            res = platform.import_csv_bytes(data, source_name=file.filename or "csv_upload")
            return JSONResponse(res)
        except Exception as exc:
            return _err(400, "IMPORT_FAILED", str(exc))

    @app.post("/api/import/osm")
    def import_osm(body: OSMImportRequest) -> Response:
        try:
            records = fetch_osm_businesses(
                bbox=(body.south, body.west, body.north, body.east),
                limit=body.limit,
            )
            platform.repo.upsert_many("companies", records)
            for rec in records:
                platform.query_engine.upsert(rec)
            platform.rebuild_evidence_graph(persist=False)
            platform.record_event("osm_import", f"Imported {len(records)} businesses from OpenStreetMap.")
            return JSONResponse({"imported": len(records), "attribution": "© OpenStreetMap contributors"})
        except Exception as exc:
            return _err(502, "OSM_FETCH_FAILED", str(exc))

    @app.get("/api/autocomplete")
    def autocomplete(q: str = "", limit: int = Query(default=8, ge=1, le=25)) -> dict[str, Any]:
        return {"items": platform.autocomplete(q, limit=limit)}

    @app.get("/api/search")
    def search(
        q: str = "",
        entity: str = "all",
        country: str = "",
        min_quality: Optional[int] = Query(default=None, ge=0, le=100),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=25, ge=1, le=200),
    ) -> dict[str, Any]:
        return platform.global_search(
            q=q,
            entity=entity,
            country=country,
            min_quality=min_quality,
            page=page,
            page_size=page_size,
        )

    @app.get("/api/crawler/jobs")
    def crawler_jobs() -> dict[str, Any]:
        return {"items": platform.list_crawl_jobs()}

    @app.post("/api/crawler/jobs")
    def dispatch_job(body: CrawlRequest) -> Response:
        cfg = CrawlConfig(
            seed_url=body.seed_url,
            mode=body.mode if body.mode in ("bfs", "dfs") else "bfs",
            max_depth=body.max_depth,
            max_pages=body.max_pages,
            max_domains=body.max_domains,
            rate_limit_ms=body.rate_limit_ms,
            respect_robots=body.respect_robots,
            allow_private_ips=False,
        )
        job = platform.dispatch_crawl(cfg)
        return JSONResponse(job, status_code=201)

    @app.get("/api/crawler/jobs/{job_id}")
    def get_job(job_id: str) -> Response:
        job = platform.get_crawl_job(job_id)
        if not job:
            return _err(404, "NOT_FOUND", "Crawl job not found.")
        return JSONResponse(job)

    @app.post("/api/crawler/jobs/{job_id}/{action}")
    def control_job(job_id: str, action: str) -> Response:
        try:
            job = platform.control_crawl(job_id, action)
            return JSONResponse(job)
        except KeyError:
            return _err(404, "NOT_FOUND", "Crawl job not found.")
        except ValueError as exc:
            return _err(400, "INVALID_ACTION", str(exc))

    @app.get("/api/bench/sorting")
    def bench_sorting(
        run: bool = False,
        sizes: str = "200,800,2500",
        distribution: str = "random",
        repeats: int = Query(default=3, ge=1, le=7),
    ) -> dict[str, Any]:
        if run or not platform.bench_cache:
            parsed_sizes = []
            for part in sizes.split(","):
                part = part.strip()
                if part.isdigit():
                    parsed_sizes.append(min(5000, max(10, int(part))))
            if not parsed_sizes:
                parsed_sizes = [200, 800, 2500]
            dists = [distribution] if distribution in ("random", "sorted", "reversed", "repeated") else ["random"]
            platform.bench_cache = run_sorting_benchmarks(sizes=parsed_sizes, distributions=dists, repeats=repeats)
        return {"results": platform.bench_cache}

    @app.get("/api/relationships")
    def relationships(
        center_id: str = "",
        target_id: str = "",
        max_depth: int = Query(default=2, ge=1, le=4),
        max_nodes: int = Query(default=40, ge=5, le=100),
    ) -> dict[str, Any]:
        return platform.get_relationship_view(
            center_id=center_id,
            target_id=target_id,
            max_depth=max_depth,
            max_nodes=max_nodes,
        )

    @app.get("/api/quality/duplicates")
    def duplicates(max_edit_distance: int = Query(default=2, ge=0, le=4)) -> dict[str, Any]:
        return {"groups": platform.find_duplicates(max_edit_distance=max_edit_distance)}

    @app.post("/api/quality/merge")
    def merge(body: MergeRequest) -> Response:
        try:
            return JSONResponse(platform.merge_companies(body.keeper_id, body.merged_id))
        except KeyError:
            return _err(404, "NOT_FOUND", "Company not found.")
        except ValueError as exc:
            return _err(400, "INVALID_MERGE", str(exc))

    @app.get("/api/quality/undos")
    def list_undos() -> dict[str, Any]:
        return {"items": platform.list_merge_undos()}

    @app.post("/api/quality/undo/{undo_id}")
    def undo(undo_id: str) -> Response:
        try:
            return JSONResponse(platform.undo_merge(undo_id))
        except KeyError:
            return _err(404, "NOT_FOUND", "Undo record not found.")

    @app.get("/api/campaigns")
    def list_campaigns() -> dict[str, Any]:
        return {"items": platform.list_campaigns()}

    @app.post("/api/campaigns")
    def create_campaign(body: CampaignRequest) -> Response:
        try:
            return JSONResponse(
                platform.create_campaign(
                    name=body.name,
                    description=body.description,
                    target_category=body.target_category,
                    target_country=body.target_country,
                    seed_url=body.seed_url,
                ),
                status_code=201,
            )
        except ValueError as exc:
            return _err(400, "VALIDATION_ERROR", str(exc))

    @app.post("/api/campaigns/{campaign_id}/run")
    def run_campaign(campaign_id: str, body: CampaignRunRequest) -> Response:
        try:
            return JSONResponse(
                platform.run_campaign(
                    campaign_id=campaign_id,
                    seed_url=body.seed_url,
                    mode=body.mode,
                    max_depth=body.max_depth,
                    max_pages=body.max_pages,
                )
            )
        except KeyError:
            return _err(404, "NOT_FOUND", "Campaign not found.")
        except ValueError as exc:
            return _err(400, "VALIDATION_ERROR", str(exc))

    @app.get("/api/campaigns/{campaign_id}/results")
    def campaign_results(campaign_id: str) -> Response:
        try:
            return JSONResponse(platform.get_campaign_results(campaign_id))
        except KeyError:
            return _err(404, "NOT_FOUND", "Campaign not found.")

    @app.get("/api/leads")
    def leads(stage: str = "", limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
        return {"items": platform.list_leads_ranked(stage=stage, limit=limit)}

    @app.get("/api/collections")
    def list_collections() -> dict[str, Any]:
        return {"items": platform.list_collections()}

    @app.post("/api/collections")
    def create_collection(body: CollectionRequest) -> dict[str, Any]:
        return platform.save_collection(body.name, body.description, body.company_ids, body.query)

    @app.get("/api/scheduler")
    def list_schedules() -> dict[str, Any]:
        return {"items": platform.list_schedules()}

    @app.post("/api/scheduler")
    def create_schedule(body: ScheduleRequest) -> dict[str, Any]:
        return platform.add_schedule(
            name=body.name,
            seed_url=body.seed_url,
            interval_seconds=body.interval_seconds,
            priority=body.priority,
            mode=body.mode,
            missed_policy=body.missed_policy,
        )

    @app.get("/api/timeline")
    def timeline(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
        return {"items": platform.list_timeline(limit=limit)}

    @app.get("/api/analyzer/links")
    def analyzer_links(job_id: str = "") -> dict[str, Any]:
        return platform.analyze_site_links(job_id=job_id)

    @app.get("/api/export")
    def export_data(
        request: Request,
        format: str = "csv",
        q: str = "",
        country: str = "",
        min_quality: Optional[int] = Query(default=None, ge=0, le=100),
    ) -> Response:
        res = platform.list_companies(q=q, country=country, min_quality=min_quality, page=1, page_size=50_000)
        rows = res["items"]
        if format.lower() == "json":
            return Response(
                content=json.dumps(rows, ensure_ascii=False, indent=2),
                media_type="application/json",
                headers={"Content-Disposition": 'attachment; filename="orvik_companies.json"'},
            )
        csv_text = platform.export_companies_csv(rows)
        return PlainTextResponse(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="orvik_companies.csv"'},
        )

    return app


app = create_app()
