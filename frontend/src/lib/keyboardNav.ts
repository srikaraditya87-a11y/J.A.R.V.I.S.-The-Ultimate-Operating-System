"use client";

import { useEffect } from "react";

export interface KeyboardNavHandlers {
  onF9Silence: () => void;
  onFocusCommandBar: () => void;
  onToggleDeckMode: () => void;
  onToggleCenterpiece: () => void;
  onToggleLayoutDrawer: () => void;
  onToggleHighContrast: () => void;
  onEscapeClose: () => void;
}

export const KEYBOARD_SHORTCUT_LEGEND: ReadonlyArray<{ keys: string; action: string }> = [
  { keys: "F9", action: "Instant speech silence (preserves background tasks)" },
  { keys: "/", action: "Focus Command Deck input bar" },
  { keys: "Alt + Tab", action: "Switch Neural Focus <-> Full Command Deck" },
  { keys: "Alt + G", action: "Switch Neural Core <-> 3D Earth Globe" },
  { keys: "Alt + L", action: "Open / close Persistent Layout Manager" },
  { keys: "Alt + Shift + C", action: "Toggle High Contrast accessibility mode" },
  { keys: "Esc", action: "Return to unobstructed 3D stage / close drawers" },
];

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName.toLowerCase();
  return tag === "input" || tag === "textarea" || tag === "select" || target.isContentEditable;
}

export function useDeckKeyboardNav(handlers: KeyboardNavHandlers): void {
  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      // F9 always wins globally even inside text inputs
      if (ev.key === "F9") {
        ev.preventDefault();
        handlers.onF9Silence();
        return;
      }

      if (ev.key === "Escape") {
        handlers.onEscapeClose();
        return;
      }

      if (ev.altKey && ev.key === "Tab") {
        ev.preventDefault();
        handlers.onToggleDeckMode();
        return;
      }

      if (ev.altKey && !ev.shiftKey && ev.key.toLowerCase() === "g") {
        ev.preventDefault();
        handlers.onToggleCenterpiece();
        return;
      }

      if (ev.altKey && !ev.shiftKey && ev.key.toLowerCase() === "l") {
        ev.preventDefault();
        handlers.onToggleLayoutDrawer();
        return;
      }

      if (ev.altKey && ev.shiftKey && ev.key.toLowerCase() === "c") {
        ev.preventDefault();
        handlers.onToggleHighContrast();
        return;
      }

      if (ev.key === "/" && !ev.ctrlKey && !ev.metaKey && !ev.altKey && !isEditableElement(ev.target)) {
        ev.preventDefault();
        handlers.onFocusCommandBar();
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handlers]);
}
