from __future__ import annotations

import ast
import re
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

_SECRET_ASSIGN_RE = re.compile(
    r"""(api_key|secret|password|token)\s*=\s*['"][A-Za-z0-9_\-\.]{12,}['"]""",
    re.IGNORECASE,
)


class CodeGeneratorSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="code_generator",
            name="Code Generator",
            parent_domain=AgentDomain.CODING,
            role="Prepares typed module scaffolds and tracks code generation specs.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        module_name = str(payload.get("module_name", "module"))
        language = str(payload.get("language", "python"))
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Prepared {language} scaffold specification for '{module_name}'.",
            data={"module_name": module_name, "language": language, "typed_contract_required": True},
        )


class CodeReviewerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="code_reviewer",
            name="Code Reviewer (AST Blind-Spot Auditor)",
            parent_domain=AgentDomain.CODING,
            role="Performs static Python AST auditing for syntax errors, unsafe eval/exec, bare excepts, and hardcoded secrets.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        source = str(payload.get("source_code", ""))
        findings: list[dict[str, Any]] = []

        if _SECRET_ASSIGN_RE.search(source):
            findings.append(
                {
                    "severity": "critical",
                    "rule": "hardcoded_secret",
                    "message": "Potential hardcoded secret/API key detected; move to .env or CredentialVault.",
                }
            )

        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            findings.append(
                {
                    "severity": "critical",
                    "rule": "syntax_error",
                    "line": exc.lineno,
                    "message": f"SyntaxError: {exc.msg}",
                }
            )
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Review flagged {len(findings)} issue(s) including a syntax error.",
                data={"findings": findings, "count": len(findings)},
            )

        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                findings.append(
                    {
                        "severity": "medium",
                        "rule": "bare_except",
                        "line": node.lineno,
                        "message": "Bare 'except:' catches SystemExit/KeyboardInterrupt; catch a specific exception.",
                    }
                )
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in {"eval", "exec"}:
                    findings.append(
                        {
                            "severity": "high",
                            "rule": "unsafe_dynamic_exec",
                            "line": node.lineno,
                            "message": f"Unsafe call to '{node.func.id}()' detected.",
                        }
                    )

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"AST review complete: {len(findings)} issue(s) flagged.",
            data={"findings": findings, "count": len(findings)},
        )


class TestEngineerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="code_test_engineer",
            name="Test Engineer",
            parent_domain=AgentDomain.CODING,
            role="Extracts public functions/classes from AST to draft unit-test checklists.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        source = str(payload.get("source_code", ""))
        targets: list[str] = []
        try:
            tree = ast.parse(source)
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if not node.name.startswith("_"):
                        targets.append(node.name)
        except SyntaxError:
            pass
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Identified {len(targets)} public symbol(s) needing unit test coverage.",
            data={"test_targets": targets},
        )


class DebuggingSpecialistSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="code_debugger",
            name="Debugging Specialist",
            parent_domain=AgentDomain.CODING,
            role="Parses Python tracebacks to isolate root exception type and failing frame.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        tb = str(payload.get("traceback", "")).strip()
        lines = [ln.strip() for ln in tb.splitlines() if ln.strip()]
        error_line = lines[-1] if lines else "No traceback supplied."
        frames = [ln for ln in lines if ln.startswith("File ")]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Isolated failure: {error_line[:80]}",
            data={"root_error": error_line, "last_frame": frames[-1] if frames else None, "frame_count": len(frames)},
        )


class RepositoryManagerSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="code_repo_manager",
            name="Repository Manager",
            parent_domain=AgentDomain.CODING,
            role="Prepares commit checklists and enforces zero-secret git hygiene.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        files = list(payload.get("staged_files", []))
        blocked = [f for f in files if f.endswith((".env", ".key", ".pem", "vault.db"))]
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=len(blocked) == 0,
            summary="Staged files pass secret-hygiene check." if not blocked else f"Blocked sensitive files: {blocked}",
            data={"staged_count": len(files), "blocked_files": blocked},
            error="sensitive_file_staged" if blocked else None,
        )


class CodingDevelopmentAgent(BaseAgent):
    """AGENT 16 — Coding and Development (5 subagents)."""

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            CodeGeneratorSubagent(),
            CodeReviewerSubagent(),
            TestEngineerSubagent(),
            DebuggingSpecialistSubagent(),
            RepositoryManagerSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.CODING,
            display_name="Coding and Development Agent",
            role="Performs AST code reviews, test targeting, traceback debugging, and repository hygiene checks.",
            default_routing=ModelRoutingProfile.ADVANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "project", "execution"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        action = str(ctx.task.payload.get("action", "review"))
        if action == "generate":
            res = await self.run_subagent(ctx, "code_generator", ctx.task.payload)
        elif action == "test_plan":
            res = await self.run_subagent(ctx, "code_test_engineer", ctx.task.payload)
        elif action == "debug":
            res = await self.run_subagent(ctx, "code_debugger", ctx.task.payload)
        elif action == "repo_check":
            res = await self.run_subagent(ctx, "code_repo_manager", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "code_reviewer", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
