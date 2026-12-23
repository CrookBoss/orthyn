"""Integration and edge-case tests for Orthyn's unified analysis pipeline."""

from pathlib import Path

import pytest

from app.core.models import EvidenceSource, Severity
from app.rules import ArchitectureConfigError
from app.services import run_architecture_analysis

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_ECOMMERCE_DIR = REPO_ROOT / "benchmarks" / "sample_ecommerce"


class TestSampleEcommerceEndToEnd:
    """End-to-end validation against the controlled sample_ecommerce benchmark."""

    def test_detects_all_three_intentional_violations(self) -> None:
        result = run_architecture_analysis(SAMPLE_ECOMMERCE_DIR)
        snapshot = result.snapshot

        assert snapshot.project_name == "sample-ecommerce"
        assert result.config_path == (SAMPLE_ECOMMERCE_DIR / "architecture.yaml").resolve()
        assert result.files_scanned > 0
        assert result.warnings == []
        assert result.layer_mapping is not None
        assert result.rule_evaluation is not None

        assert snapshot.summary.cycle_count == 1
        assert snapshot.summary.violation_count == 3
        assert result.rule_evaluation.cycles_detected == 1

        # Verify no accidental external:benchmarks leakage
        external_ids = [node.id for node in snapshot.nodes if node.id.startswith("external:")]
        assert "external:benchmarks" not in external_ids

        violations_by_rule = {v.rule_id: v for v in snapshot.violations}
        assert list(violations_by_rule.keys()) == [
            "api-no-repositories",
            "frontend-no-models",
            "no-circular-dependencies",
        ]

        api_violation = violations_by_rule["api-no-repositories"]
        assert api_violation.severity == Severity.CRITICAL
        assert api_violation.source_id == "api.routes"
        assert api_violation.target_id == "repositories.user_repo"

        frontend_violation = violations_by_rule["frontend-no-models"]
        assert frontend_violation.severity == Severity.CRITICAL
        assert frontend_violation.source_id == "frontend.checkout"
        assert frontend_violation.target_id == "models.db_models"

        cycle_violation = violations_by_rule["no-circular-dependencies"]
        assert cycle_violation.severity == Severity.HIGH
        assert {cycle_violation.source_id, cycle_violation.target_id} == {
            "services.order_service",
            "services.payment_service",
        }

        # Every violation must carry verifiable code line evidence and rule evidence
        for violation in snapshot.violations:
            code_ev = [ev for ev in violation.evidences if ev.source_type == EvidenceSource.CODE]
            rule_ev = [ev for ev in violation.evidences if ev.source_type == EvidenceSource.RULE]
            assert len(code_ev) >= 1
            assert all(ev.file_path and ev.line_number for ev in code_ev)
            assert len(rule_ev) == 1


class TestPipelineEdgeCases:
    """Validation of missing configs, overrides, and error handling."""

    def test_runs_cleanly_without_architecture_yaml(self, tmp_path: Path) -> None:
        (tmp_path / "a.py").write_text("import b\n", encoding="utf-8")
        (tmp_path / "b.py").write_text("VALUE = 1\n", encoding="utf-8")

        result = run_architecture_analysis(tmp_path)

        assert result.config is None
        assert result.config_path is None
        assert result.layer_mapping is None
        assert result.rule_evaluation is None
        assert result.files_scanned == 2
        assert result.snapshot.summary.node_count == 2
        assert result.snapshot.summary.edge_count == 1
        assert result.snapshot.summary.violation_count == 0

    def test_project_name_override_and_explicit_config_path(self, tmp_path: Path) -> None:
        project_dir = tmp_path / "app_src"
        project_dir.mkdir()
        (project_dir / "main.py").write_text("X = 1\n", encoding="utf-8")

        custom_cfg = tmp_path / "custom_rules.yaml"
        custom_cfg.write_text(
            'version: "1"\nproject: yaml-name\nlayers:\n  - name: root\n    paths: ["*.py"]\n',
            encoding="utf-8",
        )

        result = run_architecture_analysis(
            project_dir,
            config_path=custom_cfg,
            project_name="override-name",
        )

        assert result.snapshot.project_name == "override-name"
        assert result.config_path == custom_cfg.resolve()
        assert result.layer_mapping is not None
        assert result.layer_mapping.assigned == {"main": "root"}

    def test_invalid_paths_and_broken_config_raise_clear_errors(self, tmp_path: Path) -> None:
        missing_dir = tmp_path / "does_not_exist"
        with pytest.raises(FileNotFoundError):
            run_architecture_analysis(missing_dir)

        regular_file = tmp_path / "single.py"
        regular_file.write_text("X = 1\n", encoding="utf-8")
        with pytest.raises(NotADirectoryError):
            run_architecture_analysis(regular_file)

        project_dir = tmp_path / "proj"
        project_dir.mkdir()
        with pytest.raises(FileNotFoundError):
            run_architecture_analysis(project_dir, config_path=tmp_path / "missing.yaml")

        with pytest.raises(IsADirectoryError):
            run_architecture_analysis(project_dir, config_path=project_dir)

        broken_cfg = project_dir / "architecture.yaml"
        broken_cfg.write_text("layers: [not: valid: yaml", encoding="utf-8")
        with pytest.raises(ArchitectureConfigError):
            run_architecture_analysis(project_dir)
