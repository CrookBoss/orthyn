"""End-to-end API tests for Orthyn's /api/v1 scan and impact endpoints.

Uses ``fastapi.testclient.TestClient`` against the FastAPI application
defined in :mod:`app.api.main`.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_ECOMMERCE_DIR = REPO_ROOT / "benchmarks" / "sample_ecommerce"

client = TestClient(app)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

def test_health_endpoint() -> None:
    """GET /api/v1/health returns status ok and version 0.1.0."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data == {"status": "ok", "version": "0.1.0"}


# ---------------------------------------------------------------------------
# Scan creation
# ---------------------------------------------------------------------------

def test_create_scan_sample_ecommerce() -> None:
    """POST /api/v1/scans on sample_ecommerce returns 201 with a snapshot."""
    response = client.post(
        "/api/v1/scans",
        json={"project_path": str(SAMPLE_ECOMMERCE_DIR)},
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert "scan_id" in data
    assert "snapshot" in data
    assert data["snapshot"]["project_name"] == "sample-ecommerce"
    assert data["snapshot"]["summary"]["violation_count"] == 3
    assert data["snapshot"]["summary"]["cycle_count"] == 1


def test_create_scan_invalid_project_path() -> None:
    """POST /api/v1/scans with a non-existent path returns 400."""
    response = client.post(
        "/api/v1/scans",
        json={"project_path": "/does/not/exist"},
    )
    assert response.status_code == 400, response.text
    assert "detail" in response.json()


def test_create_scan_path_is_not_directory(tmp_path: Path) -> None:
    """POST /api/v1/scans with a file path (not a directory) returns 400."""
    regular_file = tmp_path / "single.py"
    regular_file.write_text("X = 1\n", encoding="utf-8")
    response = client.post(
        "/api/v1/scans",
        json={"project_path": str(regular_file)},
    )
    assert response.status_code == 400, response.text


def test_create_scan_broken_architecture_yaml(tmp_path: Path) -> None:
    """POST /api/v1/scans with an invalid architecture.yaml returns 422."""
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    broken_cfg = project_dir / "architecture.yaml"
    broken_cfg.write_text("layers: [not: valid: yaml", encoding="utf-8")
    response = client.post(
        "/api/v1/scans",
        json={"project_path": str(project_dir)},
    )
    assert response.status_code == 422, response.text
    assert "detail" in response.json()


# ---------------------------------------------------------------------------
# Scan listing
# ---------------------------------------------------------------------------

def test_list_scans() -> None:
    """GET /api/v1/scans returns a list of scan summaries."""
    client.post(
        "/api/v1/scans",
        json={"project_path": str(SAMPLE_ECOMMERCE_DIR)},
    )
    response = client.get("/api/v1/scans")
    assert response.status_code == 200, response.text
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    item = data[0]
    assert "scan_id" in item
    assert "project_name" in item
    assert "created_at" in item
    assert "summary" in item


# ---------------------------------------------------------------------------
# Scan detail
# ---------------------------------------------------------------------------

def test_get_scan_detail() -> None:
    """GET /api/v1/scans/{scan_id} returns the full ArchitectureSnapshot."""
    create_resp = client.post(
        "/api/v1/scans",
        json={"project_path": str(SAMPLE_ECOMMERCE_DIR)},
    )
    scan_id = create_resp.json()["scan_id"]

    response = client.get(f"/api/v1/scans/{scan_id}")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["project_name"] == "sample-ecommerce"
    assert "nodes" in data
    assert "edges" in data
    assert "violations" in data
    assert "summary" in data


def test_get_scan_not_found() -> None:
    """GET /api/v1/scans/{scan_id} with an unknown id returns 404."""
    response = client.get("/api/v1/scans/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404, response.text

# ---------------------------------------------------------------------------
# Violations
# ---------------------------------------------------------------------------

def test_get_violations_all() -> None:
    """GET /api/v1/scans/{scan_id}/violations returns all violations."""
    create_resp = client.post(
        "/api/v1/scans",
        json={"project_path": str(SAMPLE_ECOMMERCE_DIR)},
    )
    scan_id = create_resp.json()["scan_id"]

    response = client.get(f"/api/v1/scans/{scan_id}/violations")
    assert response.status_code == 200, response.text
    data = response.json()
    assert isinstance(data, list)
    assert len(data) == 3

    rule_ids = {v["rule_id"] for v in data}
    assert rule_ids == {"api-no-repositories", "frontend-no-models", "no-circular-dependencies"}


def test_get_violations_filter_critical() -> None:
    """GET /api/v1/scans/{scan_id}/violations?severity=critical returns only critical."""
    create_resp = client.post(
        "/api/v1/scans",
        json={"project_path": str(SAMPLE_ECOMMERCE_DIR)},
    )
    scan_id = create_resp.json()["scan_id"]

    response = client.get(f"/api/v1/scans/{scan_id}/violations?severity=critical")
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data) == 2
    assert all(v["severity"] == "critical" for v in data)


def test_get_violations_filter_critical_case_insensitive() -> None:
    """GET /api/v1/scans/{scan_id}/violations?severity=CRITICAL works the same."""
    create_resp = client.post(
        "/api/v1/scans",
        json={"project_path": str(SAMPLE_ECOMMERCE_DIR)},
    )
    scan_id = create_resp.json()["scan_id"]

    lower_resp = client.get(f"/api/v1/scans/{scan_id}/violations?severity=critical")
    upper_resp = client.get(f"/api/v1/scans/{scan_id}/violations?severity=CRITICAL")
    assert lower_resp.status_code == 200
    assert upper_resp.status_code == 200
    assert lower_resp.json() == upper_resp.json()


def test_get_violations_scan_not_found() -> None:
    """GET /api/v1/scans/{scan_id}/violations with unknown id returns 404."""
    response = client.get(
        "/api/v1/scans/00000000-0000-0000-0000-000000000000/violations"
    )
    assert response.status_code == 404, response.text

# ---------------------------------------------------------------------------
# Impact
# ---------------------------------------------------------------------------

def test_impact_models_db_models() -> None:
    """GET /api/v1/scans/{scan_id}/impact?node_id=models.db_models.

    models.db_models has no direct dependencies (leaf layer) but is impacted by
    the full upstream blast radius: repositories.user_repo, services.order_service,
    services.payment_service, api.routes, and frontend.checkout.
    """
    create_resp = client.post(
        "/api/v1/scans",
        json={"project_path": str(SAMPLE_ECOMMERCE_DIR)},
    )
    scan_id = create_resp.json()["scan_id"]

    response = client.get(f"/api/v1/scans/{scan_id}/impact?node_id=models.db_models")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["node_id"] == "models.db_models"
    assert data["direct_dependencies"] == []  # db_models imports nothing internal
    assert "repositories.user_repo" in data["impacted_nodes"]
    assert "services.order_service" in data["impacted_nodes"]
    assert "services.payment_service" in data["impacted_nodes"]
    assert "api.routes" in data["impacted_nodes"]
    assert "frontend.checkout" in data["impacted_nodes"]
    assert data["impact_count"] == 5


def test_impact_node_not_found() -> None:
    """GET /api/v1/scans/{scan_id}/impact with unknown node_id returns 404."""
    create_resp = client.post(
        "/api/v1/scans",
        json={"project_path": str(SAMPLE_ECOMMERCE_DIR)},
    )
    scan_id = create_resp.json()["scan_id"]

    response = client.get(f"/api/v1/scans/{scan_id}/impact?node_id=nonexistent.module")
    assert response.status_code == 404, response.text