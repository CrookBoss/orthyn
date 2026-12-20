"""Unit tests for Orthyn's cross-platform path-to-layer mapper."""

from pathlib import Path, PureWindowsPath

import pytest

from app.core.graph import UnifiedGraph
from app.core.models import Node, NodeType
from app.rules import (
    ArchitectureConfig,
    LayerRule,
    assign_layers_to_graph,
    load_architecture_config_from_str,
    matches_glob_pattern,
    normalize_posix_path,
    resolve_layer_for_path,
)


class TestNormalizePosixPath:
    """Tests for Windows and POSIX path canonicalization."""

    def test_converts_windows_backslashes(self) -> None:
        raw = r"frontend\pages\checkout.py"
        assert normalize_posix_path(raw) == "frontend/pages/checkout.py"

    def test_strips_leading_dot_slashes_and_root_slashes(self) -> None:
        assert normalize_posix_path("././api/routes.py") == "api/routes.py"
        assert normalize_posix_path("/services//order.py") == "services/order.py"
        assert normalize_posix_path("  .\\models\\user.py  ") == "models/user.py"

    def test_accepts_pathlib_objects(self) -> None:
        win_path = PureWindowsPath(r"repositories\user_repo.py")
        assert normalize_posix_path(win_path) == "repositories/user_repo.py"
        assert normalize_posix_path(Path("api/routes.py")) == "api/routes.py"

    def test_empty_or_slash_only_returns_empty_string(self) -> None:
        assert normalize_posix_path("") == ""
        assert normalize_posix_path("///") == ""
        assert normalize_posix_path("./") == ""


class TestMatchesGlobPattern:
    """Tests for recursive and single-segment glob matching."""

    @pytest.mark.parametrize(
        ("file_path", "pattern", "expected"),
        [
            ("frontend/checkout.py", "frontend/**", True),
            ("frontend/components/cart/item.py", "frontend/**", True),
            ("backend/frontend/checkout.py", "frontend/**", False),
            ("models/user.py", "**/models/*.py", True),
            ("backend/models/user.py", "**/models/*.py", True),
            ("a/b/models/user.py", "**/models/*.py", True),
            ("backend/models/sub/user.py", "**/models/*.py", False),
            ("api/routes.py", "api/*.py", True),
            ("api/v1/routes.py", "api/*.py", False),
            ("api/v1/routes.py", "api/v?/routes.py", True),
            ("api/v10/routes.py", "api/v?/routes.py", False),
            (r"frontend\views\home.py", "frontend/**", True),
            ("frontend/views/home.py", r"frontend\**", True),
            ("app_py", "*.py", False),
            ("pkg+1/file(a).py", "pkg+1/file(a).py", True),
            ("", "frontend/**", False),
            ("frontend/app.py", "", False),
        ],
    )
    def test_glob_matching_cases(
        self,
        file_path: str,
        pattern: str,
        expected: bool,
    ) -> None:
        assert matches_glob_pattern(file_path, pattern) is expected


class TestResolveLayerForPath:
    """Tests for ordered layer resolution."""

    def test_matches_first_layer_deterministically_on_overlap(self) -> None:
        layers = [
            LayerRule(name="admin_api", paths=["api/admin/**"]),
            LayerRule(name="api", paths=["api/**"]),
        ]
        assert resolve_layer_for_path("api/admin/users.py", layers) == "admin_api"
        assert resolve_layer_for_path("api/public/health.py", layers) == "api"

    def test_returns_none_for_unmatched_or_empty_path(self) -> None:
        layers = [LayerRule(name="services", paths=["services/**"])]
        assert resolve_layer_for_path("utils/helpers.py", layers) is None
        assert resolve_layer_for_path("", layers) is None


class TestAssignLayersToGraph:
    """Tests for enriching UnifiedGraph nodes with declared layers."""

    def test_assigns_matched_and_reports_unassigned_and_skipped(self) -> None:
        graph = UnifiedGraph("sample-ecommerce")
        graph.add_node(
            Node(
                id="frontend.checkout",
                name="checkout",
                node_type=NodeType.MODULE,
                file_path=r"frontend\checkout.py",
            )
        )
        graph.add_node(
            Node(
                id="api.routes",
                name="routes",
                node_type=NodeType.MODULE,
                file_path="api/routes.py",
            )
        )
        graph.add_node(
            Node(
                id="utils.helper",
                name="helper",
                node_type=NodeType.MODULE,
                file_path="utils/helper.py",
            )
        )
        graph.add_node(
            Node(
                id="external:pydantic",
                name="pydantic",
                node_type=NodeType.EXTERNAL,
                file_path="frontend/should_be_ignored.py",
            )
        )
        graph.add_node(
            Node(
                id="layer:frontend",
                name="frontend",
                node_type=NodeType.LAYER,
            )
        )
        graph.add_node(
            Node(
                id="service:payments",
                name="payments",
                node_type=NodeType.SERVICE,
                file_path=None,
            )
        )

        config = ArchitectureConfig(
            project="sample-ecommerce",
            layers=[
                LayerRule(name="frontend", paths=["frontend/**"]),
                LayerRule(name="api", paths=["api/**"]),
            ],
        )

        result = assign_layers_to_graph(graph, config)

        assert result.assigned == {
            "api.routes": "api",
            "frontend.checkout": "frontend",
        }
        assert result.unassigned == ["utils.helper"]
        assert result.skipped == [
            "external:pydantic",
            "layer:frontend",
            "service:payments",
        ]

        assert graph.get_node("frontend.checkout").layer == "frontend"  # type: ignore[union-attr]
        assert graph.get_node("api.routes").layer == "api"  # type: ignore[union-attr]
        assert graph.get_node("utils.helper").layer is None  # type: ignore[union-attr]
        assert graph.get_node("external:pydantic").layer is None  # type: ignore[union-attr]

    def test_preserves_existing_layer_unless_overwrite_is_true(self) -> None:
        graph = UnifiedGraph("demo")
        graph.add_node(
            Node(
                id="api.routes",
                name="routes",
                node_type=NodeType.MODULE,
                file_path="api/routes.py",
                layer="legacy_api",
            )
        )
        config = ArchitectureConfig(
            project="demo",
            layers=[LayerRule(name="api", paths=["api/**"])],
        )

        first_pass = assign_layers_to_graph(graph, config, overwrite=False)
        assert first_pass.assigned == {}
        assert first_pass.skipped == ["api.routes"]
        assert graph.get_node("api.routes").layer == "legacy_api"  # type: ignore[union-attr]

        second_pass = assign_layers_to_graph(graph, config, overwrite=True)
        assert second_pass.assigned == {"api.routes": "api"}
        assert second_pass.skipped == []
        assert graph.get_node("api.routes").layer == "api"  # type: ignore[union-attr]

    def test_integration_with_yaml_loader(self) -> None:
        yaml_text = """
version: "1"
project: sample-ecommerce
layers:
  - name: frontend
    paths:
      - "frontend/**"
  - name: models
    paths:
      - "**/models/*.py"
"""
        config = load_architecture_config_from_str(yaml_text)
        assert config.project is not None
        graph = UnifiedGraph(config.project)
        graph.add_node(
            Node(
                id="frontend.checkout",
                name="checkout",
                node_type=NodeType.MODULE,
                file_path="frontend/checkout.py",
            )
        )
        graph.add_node(
            Node(
                id="db.models.user",
                name="user",
                node_type=NodeType.MODULE,
                file_path="backend/models/user.py",
            )
        )

        result = assign_layers_to_graph(graph, config)

        assert result.assigned == {
            "db.models.user": "models",
            "frontend.checkout": "frontend",
        }
        assert result.unassigned == []
        assert result.skipped == []
