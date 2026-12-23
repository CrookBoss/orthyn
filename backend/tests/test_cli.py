"""Unit and end-to-end tests for Orthyn's Typer CLI commands."""

import json
from pathlib import Path

from typer.testing import CliRunner

from app.cli import app
from app.core.models import ArchitectureSnapshot

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_ECOMMERCE_DIR = REPO_ROOT / "benchmarks" / "sample_ecommerce"

runner = CliRunner()
CLI_ENV = {"COLUMNS": "140", "NO_COLOR": "1"}


class TestScanCommand:
    """Tests for the ``orthyn scan`` command."""

    def test_scan_sample_ecommerce_table_exits_1_on_violations(self) -> None:
        result = runner.invoke(app, ["scan", str(SAMPLE_ECOMMERCE_DIR)], env=CLI_ENV)

        assert result.exit_code == 1
        assert "sample-ecommerce" in result.output
        assert "api-no-repositories" in result.output
        assert "frontend-no-models" in result.output
        assert "no-circular-dependencies" in result.output

    def test_scan_sample_ecommerce_json_and_output_file(self, tmp_path: Path) -> None:
        out_file = tmp_path / "exports" / "snapshot.json"
        result = runner.invoke(
            app,
            [
                "scan",
                str(SAMPLE_ECOMMERCE_DIR),
                "--format",
                "json",
                "--output",
                str(out_file),
                "--fail-on",
                "none",
            ],
            env=CLI_ENV,
        )

        assert result.exit_code == 0
        stdout_snapshot = ArchitectureSnapshot.model_validate_json(result.stdout)
        assert stdout_snapshot.project_name == "sample-ecommerce"
        assert stdout_snapshot.summary.violation_count == 3
        assert stdout_snapshot.summary.cycle_count == 1

        assert out_file.is_file()
        file_snapshot = ArchitectureSnapshot.model_validate_json(
            out_file.read_text(encoding="utf-8")
        )
        assert file_snapshot.summary == stdout_snapshot.summary

    def test_scan_fail_on_severity_thresholds(self, tmp_path: Path) -> None:
        (tmp_path / "frontend").mkdir()
        (tmp_path / "models").mkdir()
        (tmp_path / "frontend" / "page.py").write_text("import models.user\n", encoding="utf-8")
        (tmp_path / "models" / "user.py").write_text("USER = 1\n", encoding="utf-8")
        (tmp_path / "architecture.yaml").write_text(
            'version: "1"\n'
            "project: threshold-demo\n"
            "layers:\n"
            "  - name: frontend\n"
            '    paths: ["frontend/**"]\n'
            "  - name: models\n"
            '    paths: ["models/**"]\n'
            "rules:\n"
            "  - id: frontend-no-models\n"
            "    from: frontend\n"
            "    to: models\n"
            "    action: deny\n"
            "    severity: high\n",
            encoding="utf-8",
        )

        # Violation is HIGH: --fail-on critical passes, --fail-on high fails, none passes
        res_critical = runner.invoke(
            app, ["scan", str(tmp_path), "--fail-on", "critical"], env=CLI_ENV
        )
        assert res_critical.exit_code == 0

        res_high = runner.invoke(app, ["scan", str(tmp_path), "--fail-on", "high"], env=CLI_ENV)
        assert res_high.exit_code == 1

        res_none = runner.invoke(app, ["scan", str(tmp_path), "--fail-on", "none"], env=CLI_ENV)
        assert res_none.exit_code == 0

    def test_scan_strict_allow_flag_toggle(self, tmp_path: Path) -> None:
        for folder in ("frontend", "api", "services"):
            (tmp_path / folder).mkdir()
        (tmp_path / "frontend" / "view.py").write_text("import services.orders\n", encoding="utf-8")
        (tmp_path / "api" / "routes.py").write_text("API = 1\n", encoding="utf-8")
        (tmp_path / "services" / "orders.py").write_text("ORDERS = 1\n", encoding="utf-8")
        (tmp_path / "architecture.yaml").write_text(
            'version: "1"\n'
            "project: allowlist-demo\n"
            "layers:\n"
            "  - name: frontend\n"
            '    paths: ["frontend/**"]\n'
            "  - name: api\n"
            '    paths: ["api/**"]\n'
            "  - name: services\n"
            '    paths: ["services/**"]\n'
            "rules:\n"
            "  - id: frontend-only-api\n"
            "    from: frontend\n"
            "    to: api\n"
            "    action: allow\n"
            "    severity: high\n",
            encoding="utf-8",
        )

        strict_res = runner.invoke(app, ["scan", str(tmp_path)], env=CLI_ENV)
        assert strict_res.exit_code == 1
        assert "allowlist:frontend" in strict_res.output

        relaxed_res = runner.invoke(app, ["scan", str(tmp_path), "--no-strict-allow"], env=CLI_ENV)
        assert relaxed_res.exit_code == 0
        assert "No architectural violations detected." in relaxed_res.output

    def test_scan_without_architecture_yaml_succeeds_in_graph_only_mode(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / "a.py").write_text("import b\n", encoding="utf-8")
        (tmp_path / "b.py").write_text("VALUE = 1\n", encoding="utf-8")

        result = runner.invoke(app, ["scan", str(tmp_path)], env=CLI_ENV)
        assert result.exit_code == 0
        assert "skipped rule evaluation" in result.output

    def test_scan_errors_return_exit_code_2(self, tmp_path: Path) -> None:
        missing_dir = tmp_path / "missing"
        res_missing = runner.invoke(app, ["scan", str(missing_dir)], env=CLI_ENV)
        assert res_missing.exit_code == 2

        single_file = tmp_path / "file.py"
        single_file.write_text("X = 1\n", encoding="utf-8")
        res_file = runner.invoke(app, ["scan", str(single_file)], env=CLI_ENV)
        assert res_file.exit_code == 2

        broken_proj = tmp_path / "broken_proj"
        broken_proj.mkdir()
        (broken_proj / "architecture.yaml").write_text("layers: [invalid: yaml", encoding="utf-8")
        res_broken = runner.invoke(app, ["scan", str(broken_proj)], env=CLI_ENV)
        assert res_broken.exit_code == 2


class TestImpactCommand:
    """Tests for the ``orthyn impact`` command."""

    def test_impact_sample_ecommerce_table_output(self) -> None:
        result = runner.invoke(
            app,
            ["impact", str(SAMPLE_ECOMMERCE_DIR), "models.db_models"],
            env=CLI_ENV,
        )

        assert result.exit_code == 0
        assert "models.db_models" in result.output
        for module in (
            "api.routes",
            "frontend.checkout",
            "repositories.user_repo",
            "services.order_service",
            "services.payment_service",
        ):
            assert module in result.output

    def test_impact_sample_ecommerce_json_output(self) -> None:
        result = runner.invoke(
            app,
            [
                "impact",
                str(SAMPLE_ECOMMERCE_DIR),
                "models.db_models",
                "--format",
                "json",
            ],
            env=CLI_ENV,
        )

        assert result.exit_code == 0
        payload = json.loads(result.stdout)
        assert payload["project_name"] == "sample-ecommerce"
        assert payload["node_id"] == "models.db_models"
        assert payload["layer"] == "models"
        assert payload["direct_dependencies"] == []
        assert payload["impact_count"] == 5
        assert payload["impacted_nodes"] == [
            "api.routes",
            "frontend.checkout",
            "repositories.user_repo",
            "services.order_service",
            "services.payment_service",
        ]

    def test_impact_unknown_node_and_missing_project_exit_code_2(self, tmp_path: Path) -> None:
        res_unknown = runner.invoke(
            app,
            ["impact", str(SAMPLE_ECOMMERCE_DIR), "nonexistent.module"],
            env=CLI_ENV,
        )
        assert res_unknown.exit_code == 2

        res_missing = runner.invoke(
            app,
            ["impact", str(tmp_path / "missing"), "models.db_models"],
            env=CLI_ENV,
        )
        assert res_missing.exit_code == 2
