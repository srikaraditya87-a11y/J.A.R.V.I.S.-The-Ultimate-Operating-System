from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path

from jarvis_contracts import KernelLayer

LAYER_RANK: dict[KernelLayer, int] = {
    KernelLayer.CONTRACTS: 0,
    KernelLayer.STORAGE_CRYPTO: 1,
    KernelLayer.SECURITY_BUS: 2,
    KernelLayer.ORCHESTRATOR: 3,
    KernelLayer.AGENTS: 4,
    KernelLayer.INTEGRATIONS: 5,
    KernelLayer.INTERFACE: 6,
}

# Maps dotted package prefixes to their architectural layer.
# backend.kernel is treated as a pure Layer 0 supervisor that only imports
# stdlib, framework code, jarvis_contracts, and backend.kernel.*
PACKAGE_TO_LAYER: dict[str, KernelLayer] = {
    "jarvis_contracts": KernelLayer.CONTRACTS,
    "packages.contracts": KernelLayer.CONTRACTS,
    "backend.kernel": KernelLayer.CONTRACTS,
    "backend.storage": KernelLayer.STORAGE_CRYPTO,
    "backend.security": KernelLayer.SECURITY_BUS,
    "backend.bus": KernelLayer.SECURITY_BUS,
    "backend.orchestrator": KernelLayer.ORCHESTRATOR,
    "backend.agents": KernelLayer.AGENTS,
    "backend.commands": KernelLayer.AGENTS,
    "backend.integrations": KernelLayer.INTEGRATIONS,
    "backend.voice": KernelLayer.INTEGRATIONS,
    "backend.vision": KernelLayer.INTEGRATIONS,
    "backend.computer": KernelLayer.INTEGRATIONS,
    "backend.cloud_sandbox": KernelLayer.INTEGRATIONS,
    "backend.interface": KernelLayer.INTERFACE,
}


@dataclass(frozen=True)
class DependencyViolation:
    kind: str  # "upward_import" | "circular_import" | "syntax_error"
    source_module: str
    target_module: str
    source_file: str
    line: int
    detail: str


@dataclass
class ValidationReport:
    scanned_files: int = 0
    scanned_modules: int = 0
    violations: list[DependencyViolation] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return len(self.violations) == 0


class LayerDependencyValidator:
    """Validates strict downward 7-layer imports and zero circular import cycles."""

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root.resolve()

    @staticmethod
    def resolve_layer(module_name: str) -> KernelLayer | None:
        parts = module_name.split(".")
        for length in range(len(parts), 0, -1):
            prefix = ".".join(parts[:length])
            if prefix in PACKAGE_TO_LAYER:
                return PACKAGE_TO_LAYER[prefix]
        return None

    def _path_to_module(self, file_path: Path) -> tuple[str | None, bool]:
        rel = file_path.resolve().relative_to(self.repo_root)
        parts = list(rel.parts)

        # Support packages/contracts/jarvis_contracts/... directly as jarvis_contracts.*
        if len(parts) >= 3 and parts[0] == "packages" and parts[1] == "contracts" and parts[2] == "jarvis_contracts":
            parts = parts[2:]
        elif parts[0] != "backend":
            return None, False

        is_pkg = parts[-1] == "__init__.py"
        if is_pkg:
            mod_parts = parts[:-1]
        else:
            mod_parts = [*parts[:-1], Path(parts[-1]).stem]

        if not mod_parts:
            return None, False
        return ".".join(mod_parts), is_pkg

    @staticmethod
    def _resolve_relative(module_name: str, is_pkg: bool, level: int, target: str | None) -> str | None:
        pkg_parts = module_name.split(".") if is_pkg else module_name.split(".")[:-1]
        drop = level - 1
        if drop > len(pkg_parts):
            return None
        base = pkg_parts[: len(pkg_parts) - drop] if drop > 0 else list(pkg_parts)
        if target:
            base.extend(target.split("."))
        return ".".join(base) if base else None

    def _extract_imports(
        self, file_path: Path, module_name: str, is_pkg: bool
    ) -> tuple[list[tuple[str, int]], DependencyViolation | None]:
        try:
            tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
        except SyntaxError as exc:
            return [], DependencyViolation(
                kind="syntax_error",
                source_module=module_name,
                target_module="",
                source_file=str(file_path.relative_to(self.repo_root)),
                line=exc.lineno or 0,
                detail=f"Syntax error while parsing: {exc.msg}",
            )

        imports: list[tuple[str, int]] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append((alias.name, node.lineno))
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    if node.module:
                        resolved = self._resolve_relative(module_name, is_pkg, node.level, node.module)
                        if resolved:
                            imports.append((resolved, node.lineno))
                    else:
                        for alias in node.names:
                            if alias.name == "*":
                                continue
                            resolved = self._resolve_relative(
                                module_name, is_pkg, node.level, alias.name
                            )
                            if resolved:
                                imports.append((resolved, node.lineno))
                elif node.module:
                    imports.append((node.module, node.lineno))
        return imports, None

    def validate(self, scan_roots: list[Path] | None = None) -> ValidationReport:
        report = ValidationReport()
        roots = scan_roots or [
            self.repo_root / "packages" / "contracts" / "jarvis_contracts",
            self.repo_root / "backend",
        ]

        graph: dict[str, list[tuple[str, str, int]]] = {}
        known_modules: set[str] = set()

        py_files: list[Path] = []
        for root in roots:
            if root.exists():
                py_files.extend(sorted(root.rglob("*.py")))

        file_map: dict[str, tuple[Path, bool]] = {}
        for py_file in py_files:
            if "__pycache__" in py_file.parts:
                continue
            mod_name, is_pkg = self._path_to_module(py_file)
            if mod_name is None:
                continue
            file_map[mod_name] = (py_file, is_pkg)
            known_modules.add(mod_name)

        report.scanned_files = len(file_map)
        report.scanned_modules = len(known_modules)

        for mod_name, (py_file, is_pkg) in sorted(file_map.items()):
            src_layer = self.resolve_layer(mod_name)
            rel_file = str(py_file.relative_to(self.repo_root))
            imports, syntax_violation = self._extract_imports(py_file, mod_name, is_pkg)
            if syntax_violation is not None:
                report.violations.append(syntax_violation)
                continue

            edges: list[tuple[str, str, int]] = []
            for target_mod, lineno in imports:
                dst_layer = self.resolve_layer(target_mod)
                if src_layer is not None and dst_layer is not None:
                    if LAYER_RANK[dst_layer] > LAYER_RANK[src_layer]:
                        report.violations.append(
                            DependencyViolation(
                                kind="upward_import",
                                source_module=mod_name,
                                target_module=target_mod,
                                source_file=rel_file,
                                line=lineno,
                                detail=(
                                    f"Layer violation: '{src_layer.value}' (rank {LAYER_RANK[src_layer]}) "
                                    f"cannot import '{dst_layer.value}' (rank {LAYER_RANK[dst_layer]})."
                                ),
                            )
                        )

                # Track internal graph edges for circular import detection
                matched_target = self._match_known_module(target_mod, known_modules)
                if matched_target is not None and matched_target != mod_name:
                    edges.append((matched_target, rel_file, lineno))

            graph[mod_name] = edges

        self._detect_cycles(graph, report)
        return report

    @staticmethod
    def _match_known_module(target_mod: str, known_modules: set[str]) -> str | None:
        if target_mod in known_modules:
            return target_mod
        parts = target_mod.split(".")
        for length in range(len(parts) - 1, 0, -1):
            candidate = ".".join(parts[:length])
            if candidate in known_modules:
                return candidate
        return None

    @staticmethod
    def _detect_cycles(
        graph: dict[str, list[tuple[str, str, int]]], report: ValidationReport
    ) -> None:
        # 0 = unvisited, 1 = visiting, 2 = visited
        colour: dict[str, int] = {node: 0 for node in graph}
        reported_cycles: set[tuple[str, ...]] = set()
        stack: list[str] = []

        def dfs(node: str) -> None:
            colour[node] = 1
            stack.append(node)
            for nxt, rel_file, lineno in graph.get(node, []):
                state = colour.get(nxt, 0)
                if state == 1:
                    idx = stack.index(nxt)
                    cycle = (*stack[idx:], nxt)
                    canonical = tuple(sorted(set(cycle)))
                    if canonical not in reported_cycles:
                        reported_cycles.add(canonical)
                        report.violations.append(
                            DependencyViolation(
                                kind="circular_import",
                                source_module=node,
                                target_module=nxt,
                                source_file=rel_file,
                                line=lineno,
                                detail=f"Circular import cycle detected: {' -> '.join(cycle)}",
                            )
                        )
                elif state == 0:
                    dfs(nxt)
            stack.pop()
            colour[node] = 2

        for node in sorted(graph):
            if colour[node] == 0:
                dfs(node)
