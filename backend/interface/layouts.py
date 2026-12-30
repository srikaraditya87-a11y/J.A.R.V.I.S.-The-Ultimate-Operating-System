from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from jarvis_contracts import (
    DeckLayoutSnapshot,
    VisualEnvironment,
    WorkspaceId,
)

from backend.storage import SettingsRepository

LAYOUT_INDEX_KEY = "deck.layout_index"
ACTIVE_LAYOUT_ID_KEY = "deck.active_layout_id"
ACTIVE_PANELS_KEY = "deck.active_panels"
SNAP_GRID_PX = 8


class PanelGeometry(BaseModel):
    """Snapped 2D spatial placement for one HUD panel on a normalised 1440x900 canvas."""

    model_config = ConfigDict(frozen=True)

    panel_id: str
    label: str
    x: int = Field(..., ge=0, le=1440)
    y: int = Field(..., ge=0, le=900)
    width: int = Field(..., ge=120, le=1440)
    height: int = Field(..., ge=80, le=900)
    visible: bool = True
    pinned: bool = False
    z_index: int = Field(default=20, ge=1, le=50)


class LayoutBundle(BaseModel):
    """Saved DeckLayoutSnapshot paired with snapped panel coordinates & HUD theme metadata."""

    model_config = ConfigDict(frozen=True)

    layout_id: UUID
    name: str
    version: int = Field(default=1, ge=1)
    environment: VisualEnvironment = VisualEnvironment.HOME_ARRIVAL
    active_workspace: WorkspaceId = WorkspaceId.HOME
    active_workspace_slug: str = "command_deck"
    deck_mode: str = "focus_neural"
    centerpiece: str = "neural_network"
    accent_hex: str = "#00D4FF"
    manual_layout_locked: bool = False
    snap_to_grid: bool = True
    reduced_motion: bool = False
    high_contrast: bool = False
    panels: list[PanelGeometry] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def snap_to_grid_px(
    value: int, *, grid_px: int = SNAP_GRID_PX, minimum: int = 0, maximum: int = 1440
) -> int:
    """Rounds pixel value to nearest grid multiple and clamps safely inside bounds."""
    snapped = int(round(value / grid_px) * grid_px) if grid_px > 1 else int(value)
    return max(minimum, min(maximum, snapped))


def default_panel_geometries() -> list[PanelGeometry]:
    """Canonical 8px-aligned default panel placements for the pure-black 1440x900 Command Deck."""
    return [
        PanelGeometry(
            panel_id="workspace_rail",
            label="Workspaces Rail",
            x=16,
            y=80,
            width=240,
            height=600,
            visible=True,
            pinned=True,
            z_index=20,
        ),
        PanelGeometry(
            panel_id="agent_matrix",
            label="Agent Matrix (25)",
            x=1104,
            y=80,
            width=320,
            height=360,
            visible=True,
            pinned=False,
            z_index=20,
        ),
        PanelGeometry(
            panel_id="recent_activity",
            label="Recent Activity",
            x=1104,
            y=456,
            width=320,
            height=224,
            visible=True,
            pinned=False,
            z_index=20,
        ),
        PanelGeometry(
            panel_id="command_dock",
            label="Command Deck Dock",
            x=272,
            y=696,
            width=1152,
            height=160,
            visible=True,
            pinned=False,
            z_index=20,
        ),
        PanelGeometry(
            panel_id="security_airlock",
            label="Security Airlock",
            x=464,
            y=560,
            width=512,
            height=160,
            visible=True,
            pinned=True,
            z_index=30,
        ),
    ]


class DeckLayoutManager:
    """Manages versioned DeckLayoutSnapshot CRUD and 8px snap-to-grid HUD panel layouts."""

    def __init__(self, settings: SettingsRepository) -> None:
        self._settings = settings

    @staticmethod
    def _panels_key(layout_id: UUID) -> str:
        return f"deck.layout_meta.{layout_id}"

    async def load_active_panels(self) -> list[PanelGeometry]:
        raw = await self._settings.get_setting(ACTIVE_PANELS_KEY)
        if isinstance(raw, list) and raw:
            return [PanelGeometry.model_validate(item) for item in raw]
        return default_panel_geometries()

    async def save_active_panels(self, panels: list[PanelGeometry]) -> list[PanelGeometry]:
        await self._settings.set_setting(
            ACTIVE_PANELS_KEY, [p.model_dump(mode="json") for p in panels]
        )
        return panels

    async def reset_active_panels(self) -> list[PanelGeometry]:
        defaults = default_panel_geometries()
        await self.save_active_panels(defaults)
        return defaults

    async def update_panel(
        self,
        *,
        panel_id: str,
        x: int | None = None,
        y: int | None = None,
        width: int | None = None,
        height: int | None = None,
        visible: bool | None = None,
        pinned: bool | None = None,
        snap_to_grid: bool = True,
    ) -> list[PanelGeometry]:
        panels = await self.load_active_panels()
        grid = SNAP_GRID_PX if snap_to_grid else 1
        updated: list[PanelGeometry] = []
        found = False

        for panel in panels:
            if panel.panel_id != panel_id:
                updated.append(panel)
                continue
            found = True
            new_w = snap_to_grid_px(
                width if width is not None else panel.width,
                grid_px=grid,
                minimum=120,
                maximum=1440,
            )
            new_h = snap_to_grid_px(
                height if height is not None else panel.height,
                grid_px=grid,
                minimum=80,
                maximum=900,
            )
            new_x = snap_to_grid_px(
                x if x is not None else panel.x,
                grid_px=grid,
                minimum=0,
                maximum=max(0, 1440 - new_w),
            )
            new_y = snap_to_grid_px(
                y if y is not None else panel.y,
                grid_px=grid,
                minimum=0,
                maximum=max(0, 900 - new_h),
            )
            updated.append(
                PanelGeometry(
                    panel_id=panel.panel_id,
                    label=panel.label,
                    x=new_x,
                    y=new_y,
                    width=new_w,
                    height=new_h,
                    visible=panel.visible if visible is None else visible,
                    pinned=panel.pinned if pinned is None else pinned,
                    z_index=panel.z_index,
                )
            )

        if not found:
            raise ValueError(f"Unknown HUD panel_id '{panel_id}'.")

        await self.save_active_panels(updated)
        return updated

    async def save_layout(
        self,
        *,
        name: str,
        environment: VisualEnvironment,
        active_workspace: WorkspaceId,
        active_workspace_slug: str,
        deck_mode: str,
        centerpiece: str,
        accent_hex: str,
        manual_layout_locked: bool,
        snap_to_grid: bool,
        reduced_motion: bool,
        high_contrast: bool,
        panels: list[PanelGeometry] | None = None,
        version: int | None = None,
    ) -> LayoutBundle:
        cleaned_name = name.strip() or "Command Deck Layout"
        existing = await self.list_layouts()
        same_name_versions = [b.version for b in existing if b.name.lower() == cleaned_name.lower()]
        eff_version = version if version is not None else (max(same_name_versions, default=0) + 1)

        raw_panels = panels if panels is not None else await self.load_active_panels()
        grid = SNAP_GRID_PX if snap_to_grid else 1
        snapped_panels = [
            PanelGeometry(
                panel_id=p.panel_id,
                label=p.label,
                x=snap_to_grid_px(p.x, grid_px=grid, minimum=0, maximum=max(0, 1440 - p.width)),
                y=snap_to_grid_px(p.y, grid_px=grid, minimum=0, maximum=max(0, 900 - p.height)),
                width=snap_to_grid_px(p.width, grid_px=grid, minimum=120, maximum=1440),
                height=snap_to_grid_px(p.height, grid_px=grid, minimum=80, maximum=900),
                visible=p.visible,
                pinned=p.pinned,
                z_index=p.z_index,
            )
            for p in raw_panels
        ]

        snap = DeckLayoutSnapshot(
            name=cleaned_name,
            version=eff_version,
            environment=environment,
            active_workspace=active_workspace,
            manual_layout_locked=manual_layout_locked,
            snap_to_grid=snap_to_grid,
            reduced_motion=reduced_motion,
            high_contrast=high_contrast,
        )
        await self._settings.save_layout(snap)

        bundle = LayoutBundle(
            layout_id=snap.layout_id,
            name=snap.name,
            version=snap.version,
            environment=snap.environment,
            active_workspace=snap.active_workspace,
            active_workspace_slug=active_workspace_slug,
            deck_mode=deck_mode,
            centerpiece=centerpiece,
            accent_hex=accent_hex,
            manual_layout_locked=snap.manual_layout_locked,
            snap_to_grid=snap.snap_to_grid,
            reduced_motion=snap.reduced_motion,
            high_contrast=snap.high_contrast,
            panels=snapped_panels,
        )
        await self._settings.set_setting(
            self._panels_key(snap.layout_id),
            {
                "active_workspace_slug": bundle.active_workspace_slug,
                "deck_mode": bundle.deck_mode,
                "centerpiece": bundle.centerpiece,
                "accent_hex": bundle.accent_hex,
                "panels": [p.model_dump(mode="json") for p in bundle.panels],
                "updated_at": bundle.updated_at.isoformat(),
            },
        )
        await self.save_active_panels(snapped_panels)

        index: list[str] = list(await self._settings.get_setting(LAYOUT_INDEX_KEY, default=[]))
        lid_str = str(snap.layout_id)
        if lid_str not in index:
            index.append(lid_str)
            await self._settings.set_setting(LAYOUT_INDEX_KEY, index)

        await self._settings.set_setting(ACTIVE_LAYOUT_ID_KEY, lid_str)
        return bundle

    async def get_layout(self, layout_id: UUID) -> LayoutBundle | None:
        snap = await self._settings.get_layout(layout_id)
        if snap is None:
            return None
        meta = await self._settings.get_setting(self._panels_key(layout_id), default={})
        raw_panels = meta.get("panels") if isinstance(meta, dict) else None
        panels = (
            [PanelGeometry.model_validate(p) for p in raw_panels]
            if isinstance(raw_panels, list) and raw_panels
            else default_panel_geometries()
        )
        return LayoutBundle(
            layout_id=snap.layout_id,
            name=snap.name,
            version=snap.version,
            environment=snap.environment,
            active_workspace=snap.active_workspace,
            active_workspace_slug=(
                str(meta.get("active_workspace_slug", "command_deck"))
                if isinstance(meta, dict)
                else "command_deck"
            ),
            deck_mode=(
                str(meta.get("deck_mode", "focus_neural"))
                if isinstance(meta, dict)
                else "focus_neural"
            ),
            centerpiece=(
                str(meta.get("centerpiece", "neural_network"))
                if isinstance(meta, dict)
                else "neural_network"
            ),
            accent_hex=(
                str(meta.get("accent_hex", "#00D4FF")) if isinstance(meta, dict) else "#00D4FF"
            ),
            manual_layout_locked=snap.manual_layout_locked,
            snap_to_grid=snap.snap_to_grid,
            reduced_motion=snap.reduced_motion,
            high_contrast=snap.high_contrast,
            panels=panels,
        )

    async def list_layouts(self) -> list[LayoutBundle]:
        index: list[str] = list(await self._settings.get_setting(LAYOUT_INDEX_KEY, default=[]))
        # Also include active_layout_id if saved directly by legacy callers
        active_id = await self._settings.get_setting(ACTIVE_LAYOUT_ID_KEY)
        if active_id and str(active_id) not in index:
            index.append(str(active_id))

        bundles: list[LayoutBundle] = []
        for raw_id in index:
            try:
                bundle = await self.get_layout(UUID(str(raw_id)))
                if bundle is not None:
                    bundles.append(bundle)
            except Exception:
                continue
        return bundles

    async def activate_layout(self, layout_id: UUID) -> LayoutBundle:
        bundle = await self.get_layout(layout_id)
        if bundle is None:
            raise ValueError(f"Saved layout '{layout_id}' not found.")
        await self._settings.set_setting(ACTIVE_LAYOUT_ID_KEY, str(layout_id))
        await self.save_active_panels(bundle.panels)
        return bundle

    async def delete_layout(self, layout_id: UUID) -> bool:
        lid_str = str(layout_id)
        index: list[str] = list(await self._settings.get_setting(LAYOUT_INDEX_KEY, default=[]))
        if lid_str not in index:
            active_id = await self._settings.get_setting(ACTIVE_LAYOUT_ID_KEY)
            if str(active_id or "") != lid_str:
                return False

        new_index = [x for x in index if x != lid_str]
        await self._settings.set_setting(LAYOUT_INDEX_KEY, new_index)

        active_id = await self._settings.get_setting(ACTIVE_LAYOUT_ID_KEY)
        if str(active_id or "") == lid_str:
            next_active = new_index[-1] if new_index else None
            await self._settings.set_setting(ACTIVE_LAYOUT_ID_KEY, next_active)

        delete_fn = getattr(self._settings, "delete_layout", None)
        if callable(delete_fn):
            await delete_fn(layout_id)
        return True
