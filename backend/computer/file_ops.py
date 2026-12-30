from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from enum import StrEnum
import hashlib
from pathlib import Path
import shutil
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import (
    AgentDomain,
    ApprovalCategory,
    AuditEvent,
)

from backend.bus import BusEvent, EventBus, StreamChannel
from backend.security import SecurityRuntime
from backend.storage import StorageContainer


class FileOpKind(StrEnum):
    SEARCH = "search"
    LIST = "list"
    MOVE = "move"
    COPY = "copy"
    RENAME = "rename"
    WRITE = "write"
    DELETE = "delete"


class FileSandboxError(PermissionError):
    """Raised when a file operation targets an unapproved root, system dir, or secret file."""


class FileOperationRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    operation: FileOpKind
    source_path: str | None = None
    destination_path: str | None = None
    search_pattern: str | None = None
    content_text: str | None = None
    requesting_agent: AgentDomain = AgentDomain.SYSTEM_CONTROL
    idempotency_key: str | None = None
    approval_id: UUID | None = None
    approval_token: str | None = None


class FileOpStepRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    step_number: int = Field(..., ge=1, le=9)
    step_name: str
    status: str  # "completed" | "paused_for_approval" | "failed" | "skipped"
    detail: str


class FileOperationResult(BaseModel):
    operation_id: UUID = Field(default_factory=uuid4)
    operation: FileOpKind
    succeeded: bool
    requires_approval: bool = False
    approval_id: UUID | None = None
    approval_category: ApprovalCategory | None = None
    idempotency_key: str | None = None
    source_resolved: str | None = None
    destination_resolved: str | None = None
    verified_on_disk: bool = False
    checksum_sha256: str | None = None
    candidates: list[str] = Field(default_factory=list)
    steps: list[FileOpStepRecord] = Field(default_factory=list)
    error: str | None = None
    completed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


_PROTECTED_DIR_NAMES = frozenset({".git", "windows", "system32", "program files", "program files (x86)"})
_PROTECTED_FILE_NAMES = frozenset({"vault.db", "jarvis_core.db", "streams.db", "vectors.db", ".env"})
_PROTECTED_SUFFIXES = frozenset({".key", ".pem", ".pfx", ".p12"})
_BLOCKED_POSIX_PREFIXES = ("/etc", "/usr", "/bin", "/sbin", "/boot", "/dev", "/proc", "/sys", "/system")


def default_safe_allowed_roots() -> list[Path]:
    """Default safe user workspaces (Documents, Desktop, Downloads, Projects)."""
    home = Path.home()
    return [
        (home / "Documents").resolve(),
        (home / "Desktop").resolve(),
        (home / "Downloads").resolve(),
        (home / "Projects").resolve(),
    ]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65_536), b""):
            h.update(chunk)
    return h.hexdigest()


class FileOperationsEngine:
    """Section 9.4 9-Step Approval-Gated File Operations Engine with strict root sandboxing."""

    def __init__(
        self,
        storage: StorageContainer,
        bus: EventBus,
        security: SecurityRuntime,
        *,
        allowed_roots: list[Path | str] | None = None,
    ) -> None:
        self._storage = storage
        self._bus = bus
        self._security = security
        roots = allowed_roots if allowed_roots is not None else default_safe_allowed_roots()
        self._allowed_roots: list[Path] = [Path(r).expanduser().resolve() for r in roots]
        self._started = False

    @property
    def allowed_roots(self) -> list[Path]:
        return list(self._allowed_roots)

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        self._started = False

    async def health_check(self) -> tuple[bool, str]:
        if not self._started:
            return False, "FileOperationsEngine is stopped."
        return True, f"FileOperationsEngine active ({len(self._allowed_roots)} allowed root(s))."

    def validate_sandbox_path(self, raw_path: str | Path) -> Path:
        """Resolves path and enforces allowed-root containment + system/secret file bans."""
        text = str(raw_path).strip()
        if not text:
            raise FileSandboxError("Empty file path is not permitted.")

        lowered_norm = text.replace("\\", "/").lower()
        if lowered_norm.startswith(("c:/windows", "c:/program files", "c:/programdata")):
            raise FileSandboxError(f"System directory '{text}' is permanently blocked.")
        if any(
            lowered_norm == prefix or lowered_norm.startswith(prefix + "/")
            for prefix in _BLOCKED_POSIX_PREFIXES
        ):
            raise FileSandboxError(f"System directory '{text}' is permanently blocked.")

        candidate = Path(text).expanduser().resolve()

        lower_parts = [p.lower() for p in candidate.parts]
        for part in lower_parts:
            if part in _PROTECTED_DIR_NAMES:
                raise FileSandboxError(f"Protected directory component '{part}' is blocked.")
        fname = candidate.name.lower()
        if (
            fname in _PROTECTED_FILE_NAMES
            or fname.startswith(".env.")
            or candidate.suffix.lower() in _PROTECTED_SUFFIXES
        ):
            raise FileSandboxError(f"Protected secret/database file '{candidate.name}' is blocked.")

        if not any(candidate == root or root in candidate.parents for root in self._allowed_roots):
            raise FileSandboxError(
                f"Path '{candidate}' is outside configured safe allowed roots."
            )
        return candidate

    async def execute(self, request: FileOperationRequest) -> FileOperationResult:
        """Executes the strict 9-step file operation workflow (Section 9.4)."""
        steps: list[FileOpStepRecord] = []
        op = request.operation
        idem = request.idempotency_key or f"file:{op.value}:{uuid4().hex}"

        def _add_step(num: int, name: str, status: str, detail: str) -> None:
            steps.append(FileOpStepRecord(step_number=num, step_name=name, status=status, detail=detail))

        # --- STEP 1: Interpret the request ---
        _add_step(1, "interpret_request", "completed", f"Parsed operation '{op.value}' for {request.requesting_agent.value}.")

        # --- STEP 2: Identify candidate documents ---
        candidates: list[str] = []
        if op == FileOpKind.SEARCH:
            pattern = (request.search_pattern or "*").strip()
            search_root = (
                self.validate_sandbox_path(request.source_path)
                if request.source_path
                else self._allowed_roots[0]
            )
            found = await asyncio.to_thread(self._safe_search, search_root, pattern)
            candidates = [str(p) for p in found]
            _add_step(2, "identify_candidates", "completed", f"Located {len(candidates)} candidate(s) for '{pattern}'.")
            return await self._finish_readonly(request, op, steps, candidates, source_resolved=str(search_root))

        if op == FileOpKind.LIST:
            target_dir = self.validate_sandbox_path(request.source_path or self._allowed_roots[0])
            if not target_dir.is_dir():
                _add_step(2, "identify_candidates", "failed", f"Directory not found: {target_dir}")
                return await self._finish_failure(request, op, steps, f"Directory not found: {target_dir}")
            listed = sorted(str(p) for p in target_dir.iterdir() if self._is_safe_quiet(p))
            _add_step(2, "identify_candidates", "completed", f"Listed {len(listed)} safe item(s).")
            return await self._finish_readonly(request, op, steps, listed, source_resolved=str(target_dir))

        if request.source_path:
            candidates = [request.source_path]
        _add_step(2, "identify_candidates", "completed", f"Candidate count={len(candidates)}.")

        # --- STEP 3: Verify selected source document ---
        source_path: Path | None = None
        source_sha256: str | None = None
        source_size: int = 0
        if op in {FileOpKind.MOVE, FileOpKind.COPY, FileOpKind.RENAME, FileOpKind.DELETE}:
            if not request.source_path:
                _add_step(3, "verify_source", "failed", "source_path is required.")
                return await self._finish_failure(request, op, steps, "source_path is required.")
            try:
                source_path = self.validate_sandbox_path(request.source_path)
            except FileSandboxError as exc:
                _add_step(3, "verify_source", "failed", str(exc))
                return await self._finish_failure(request, op, steps, str(exc), outcome="denied")

            if not source_path.exists():
                _add_step(3, "verify_source", "failed", f"Source does not exist: {source_path}")
                return await self._finish_failure(request, op, steps, f"Source does not exist: {source_path}")
            if source_path.is_file():
                source_size = source_path.stat().st_size
                source_sha256 = await asyncio.to_thread(_sha256_file, source_path)
            _add_step(
                3,
                "verify_source",
                "completed",
                f"Verified source '{source_path.name}' ({source_size} bytes).",
            )
        else:
            _add_step(3, "verify_source", "skipped", "No pre-existing source file required for write.")

        # --- STEP 4: Resolve destination ---
        dest_path: Path | None = None
        dest_exists = False
        if op in {FileOpKind.MOVE, FileOpKind.COPY, FileOpKind.RENAME, FileOpKind.WRITE}:
            if not request.destination_path:
                _add_step(4, "resolve_destination", "failed", "destination_path is required.")
                return await self._finish_failure(request, op, steps, "destination_path is required.")
            try:
                dest_path = self.validate_sandbox_path(request.destination_path)
            except FileSandboxError as exc:
                _add_step(4, "resolve_destination", "failed", str(exc))
                return await self._finish_failure(request, op, steps, str(exc), outcome="denied")

            if dest_path.is_dir() and source_path is not None:
                dest_path = self.validate_sandbox_path(dest_path / source_path.name)
            dest_exists = dest_path.exists()
            _add_step(
                4,
                "resolve_destination",
                "completed",
                f"Resolved destination '{dest_path}' (exists={dest_exists}).",
            )
        else:
            _add_step(4, "resolve_destination", "skipped", "Delete has no destination path.")

        # --- STEP 5: Check Layer 2 RBAC permissions ---
        resource_str = str(dest_path or source_path)
        decision = await self._security.policy.evaluate(
            principal=request.requesting_agent,
            capability=f"file.{op.value}",
            resource=resource_str,
        )
        if not decision.allowed:
            _add_step(5, "check_permissions", "failed", decision.reason)
            return await self._finish_failure(
                request,
                op,
                steps,
                decision.reason,
                source_resolved=str(source_path) if source_path else None,
                destination_resolved=str(dest_path) if dest_path else None,
                outcome="denied",
            )
        _add_step(5, "check_permissions", "completed", decision.reason)

        # --- STEP 6: Obtain explicit owner approval if destructive or overwriting ---
        approval_cat: ApprovalCategory | None = None
        if op == FileOpKind.DELETE:
            approval_cat = ApprovalCategory.DELETE_FILE
        elif dest_exists and op in {FileOpKind.MOVE, FileOpKind.COPY, FileOpKind.RENAME, FileOpKind.WRITE}:
            approval_cat = ApprovalCategory.OVERWRITE_FILE

        if approval_cat is not None:
            token_ok = False
            if request.approval_id is not None and request.approval_token is not None:
                token_ok = await self._security.approvals.verify_and_consume_token(
                    approval_id=request.approval_id,
                    token=request.approval_token,
                    command_id=f"file.{op.value}",
                    idempotency_key=idem,
                )

            if not token_ok:
                preview = {
                    "operation": op.value,
                    "source": str(source_path) if source_path else None,
                    "destination": str(dest_path) if dest_path else None,
                    "destination_exists": dest_exists,
                    "source_size_bytes": source_size,
                    "source_sha256": source_sha256,
                }
                apv = await self._security.approvals.request_approval(
                    category=approval_cat,
                    requesting_agent=request.requesting_agent,
                    command_id=f"file.{op.value}",
                    summary=f"Confirm '{op.value}' on '{resource_str}' ({approval_cat.value}).",
                    exact_action_preview=preview,
                    idempotency_key=idem,
                    lockdown_blocks_elevated=self._security.lockdown.state.elevated_approvals_blocked,
                )
                _add_step(
                    6,
                    "obtain_approval",
                    "paused_for_approval",
                    f"Paused waiting for owner approval ({apv.approval_id}).",
                )
                return FileOperationResult(
                    operation=op,
                    succeeded=False,
                    requires_approval=True,
                    approval_id=apv.approval_id,
                    approval_category=approval_cat,
                    idempotency_key=idem,
                    source_resolved=str(source_path) if source_path else None,
                    destination_resolved=str(dest_path) if dest_path else None,
                    steps=steps,
                    error="waiting_for_approval",
                )
            _add_step(6, "obtain_approval", "completed", f"Verified single-use approval token ({request.approval_id}).")
        else:
            _add_step(6, "obtain_approval", "skipped", "Non-destructive operation inside allowed root.")

        # --- STEP 7: Execute the filesystem operation ---
        try:
            await asyncio.to_thread(
                self._perform_disk_op,
                op,
                source_path,
                dest_path,
                request.content_text,
            )
        except Exception as exc:
            _add_step(7, "execute_operation", "failed", str(exc))
            return await self._finish_failure(
                request,
                op,
                steps,
                f"Filesystem execution failed: {exc}",
                source_resolved=str(source_path) if source_path else None,
                destination_resolved=str(dest_path) if dest_path else None,
            )
        _add_step(7, "execute_operation", "completed", f"Executed '{op.value}' on disk.")

        # --- STEP 8: Verify the result on disk ---
        verified = False
        final_sha: str | None = None
        if op == FileOpKind.DELETE:
            assert source_path is not None
            verified = not source_path.exists()
        elif op in {FileOpKind.MOVE, FileOpKind.RENAME}:
            assert source_path is not None and dest_path is not None
            verified = dest_path.exists() and not source_path.exists()
            if verified and dest_path.is_file():
                final_sha = await asyncio.to_thread(_sha256_file, dest_path)
                if source_sha256 is not None:
                    verified = final_sha == source_sha256
        elif op == FileOpKind.COPY:
            assert dest_path is not None
            verified = dest_path.exists()
            if verified and dest_path.is_file():
                final_sha = await asyncio.to_thread(_sha256_file, dest_path)
                if source_sha256 is not None:
                    verified = final_sha == source_sha256
        elif op == FileOpKind.WRITE:
            assert dest_path is not None
            verified = dest_path.is_file()
            if verified:
                final_sha = await asyncio.to_thread(_sha256_file, dest_path)

        _add_step(
            8,
            "verify_result",
            "completed" if verified else "failed",
            f"On-disk verification={'passed' if verified else 'failed'}.",
        )

        # --- STEP 9: Record immutable audit event ---
        await self._storage.audit.append(
            AuditEvent(
                actor=request.requesting_agent.value,
                agent_id=request.requesting_agent,
                action=f"file.{op.value}",
                resource=resource_str,
                outcome="executed" if verified else "failed",
                approval_id=request.approval_id,
                details={
                    "source": str(source_path) if source_path else None,
                    "destination": str(dest_path) if dest_path else None,
                    "verified_on_disk": verified,
                    "checksum_sha256": final_sha,
                },
            )
        )
        if self._bus.is_running:
            await self._bus.publish(
                BusEvent(
                    stream=StreamChannel.TASK_LIFECYCLE,
                    event_type="computer.file_op_completed",
                    producer="computer.file_ops",
                    payload={
                        "operation": op.value,
                        "resource": resource_str,
                        "verified_on_disk": verified,
                    },
                )
            )
        _add_step(9, "record_audit", "completed", "Immutable audit event persisted.")

        return FileOperationResult(
            operation=op,
            succeeded=verified,
            idempotency_key=idem,
            source_resolved=str(source_path) if source_path else None,
            destination_resolved=str(dest_path) if dest_path else None,
            verified_on_disk=verified,
            checksum_sha256=final_sha,
            candidates=candidates,
            steps=steps,
            error=None if verified else "On-disk verification failed.",
        )

    @staticmethod
    def _perform_disk_op(
        op: FileOpKind,
        source_path: Path | None,
        dest_path: Path | None,
        content_text: str | None,
    ) -> None:
        if op == FileOpKind.DELETE:
            assert source_path is not None
            if source_path.is_dir():
                shutil.rmtree(source_path)
            else:
                source_path.unlink()
        elif op in {FileOpKind.MOVE, FileOpKind.RENAME}:
            assert source_path is not None and dest_path is not None
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source_path), str(dest_path))
        elif op == FileOpKind.COPY:
            assert source_path is not None and dest_path is not None
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            if source_path.is_dir():
                shutil.copytree(source_path, dest_path, dirs_exist_ok=True)
            else:
                shutil.copy2(source_path, dest_path)
        elif op == FileOpKind.WRITE:
            assert dest_path is not None
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_text(content_text or "", encoding="utf-8")

    def _is_safe_quiet(self, path: Path) -> bool:
        try:
            self.validate_sandbox_path(path)
            return True
        except FileSandboxError:
            return False

    def _safe_search(self, root: Path, pattern: str) -> list[Path]:
        if not root.exists():
            return []
        matches: list[Path] = []
        for hit in sorted(root.rglob(pattern)):
            if self._is_safe_quiet(hit):
                matches.append(hit)
            if len(matches) >= 200:
                break
        return matches

    async def _finish_readonly(
        self,
        request: FileOperationRequest,
        op: FileOpKind,
        steps: list[FileOpStepRecord],
        candidates: list[str],
        *,
        source_resolved: str,
    ) -> FileOperationResult:
        decision = await self._security.policy.evaluate(
            principal=request.requesting_agent,
            capability=f"file.{op.value}",
            resource=source_resolved,
        )
        if not decision.allowed:
            steps.append(FileOpStepRecord(step_number=5, step_name="check_permissions", status="failed", detail=decision.reason))
            return await self._finish_failure(
                request, op, steps, decision.reason, source_resolved=source_resolved, outcome="denied"
            )
        steps.append(FileOpStepRecord(step_number=5, step_name="check_permissions", status="completed", detail=decision.reason))
        await self._storage.audit.append(
            AuditEvent(
                actor=request.requesting_agent.value,
                agent_id=request.requesting_agent,
                action=f"file.{op.value}",
                resource=source_resolved,
                outcome="executed",
                details={"match_count": len(candidates)},
            )
        )
        steps.append(FileOpStepRecord(step_number=9, step_name="record_audit", status="completed", detail="Read-only operation audited."))
        return FileOperationResult(
            operation=op,
            succeeded=True,
            source_resolved=source_resolved,
            verified_on_disk=True,
            candidates=candidates,
            steps=steps,
        )

    async def _finish_failure(
        self,
        request: FileOperationRequest,
        op: FileOpKind,
        steps: list[FileOpStepRecord],
        error: str,
        *,
        source_resolved: str | None = None,
        destination_resolved: str | None = None,
        outcome: str = "failed",
    ) -> FileOperationResult:
        await self._storage.audit.append(
            AuditEvent(
                actor=request.requesting_agent.value,
                agent_id=request.requesting_agent,
                action=f"file.{op.value}",
                resource=destination_resolved or source_resolved or "invalid_path",
                outcome=outcome,
                details={"error": error},
            )
        )
        return FileOperationResult(
            operation=op,
            succeeded=False,
            source_resolved=source_resolved,
            destination_resolved=destination_resolved,
            steps=steps,
            error=error,
        )
