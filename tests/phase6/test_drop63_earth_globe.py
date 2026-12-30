from __future__ import annotations

from pathlib import Path
import unittest

from backend.kernel import LayerDependencyValidator

REPO_ROOT = Path(__file__).resolve().parents[2]


class TestDrop63HolographicEarthGlobe(unittest.TestCase):
    def test_layer_validator_and_zero_franchise_music_guard(self) -> None:
        report = LayerDependencyValidator(REPO_ROOT).validate()
        self.assertTrue(report.passed, f"Architecture violations: {report.violations}")

        forbidden = (
            "iron man",
            "iron_man",
            "stark",
            "avengers",
            "ultron",
            "arc reactor",
            "repulsor",
            "mark 85",
            "spotify",
        )
        for path in (REPO_ROOT / "frontend").rglob("*"):
            if path.is_file() and path.suffix in {".ts", ".tsx", ".css", ".json"}:
                text = path.read_text(encoding="utf-8").lower()
                for term in forbidden:
                    self.assertNotIn(
                        term,
                        text,
                        f"Forbidden term '{term}' in {path.relative_to(REPO_ROOT)}",
                    )

    def test_six_continent_globe_geometry_and_procedural_city_lights(self) -> None:
        geo_path = REPO_ROOT / "frontend" / "src" / "lib" / "globeGeometry.ts"
        self.assertTrue(geo_path.is_file())
        txt = geo_path.read_text(encoding="utf-8")

        for symbol in (
            "SIX_CONTINENT_HUBS",
            "latLonToVec3",
            "generateProceduralCityLights",
            "generateGreatCircleArc",
            "Hyderabad",
            "London",
            "New York",
            "Sao Paulo",
            "Johannesburg",
            "Tokyo",
            "Sydney",
            "Asia/Kolkata",
        ):
            self.assertIn(symbol, txt, f"Missing globe geometry symbol '{symbol}'")

    def test_earth_globe_shaders_and_canvas_rig(self) -> None:
        fe_comp = REPO_ROOT / "frontend" / "src" / "components"
        shaders_path = fe_comp / "EarthGlobeShaders.ts"
        canvas_path = fe_comp / "EarthGlobeCanvas.tsx"
        self.assertTrue(shaders_path.is_file())
        self.assertTrue(canvas_path.is_file())

        shader_txt = shaders_path.read_text(encoding="utf-8")
        for sym in (
            "GLOBE_SURFACE_VERTEX_SHADER",
            "GLOBE_SURFACE_FRAGMENT_SHADER",
            "CITY_LIGHTS_VERTEX_SHADER",
            "CITY_LIGHTS_FRAGMENT_SHADER",
            "fresnel",
            "uLockdown",
        ):
            self.assertIn(sym, shader_txt)

        canvas_txt = canvas_path.read_text(encoding="utf-8")
        for sym in (
            "EarthGlobeCanvas",
            "generateProceduralCityLights",
            "generateGreatCircleArc",
            "torusGeometry",
            "reducedMotion",
            "#000000",
        ):
            self.assertIn(sym, canvas_txt)

    def test_orbital_telemetry_cards_and_centerpiece_switcher_wiring(self) -> None:
        fe_comp = REPO_ROOT / "frontend" / "src" / "components"
        cards_path = fe_comp / "OrbitalTelemetryCards.tsx"
        chrome_path = fe_comp / "CommandDeckChrome.tsx"
        self.assertTrue(cards_path.is_file())
        self.assertTrue(chrome_path.is_file())

        cards_txt = cards_path.read_text(encoding="utf-8")
        for sym in (
            "OrbitalTelemetryCards",
            "MiniSparkline",
            "weather_hyderabad",
            "markets_universal",
            "System Load",
            "Local Network",
            "UNAVAILABLE",
        ):
            self.assertIn(sym, cards_txt)

        chrome_txt = chrome_path.read_text(encoding="utf-8")
        for sym in (
            "EarthGlobeCanvas",
            "OrbitalTelemetryCards",
            "switchCenterpiece",
            "set_centerpiece",
            "loadHistory",
        ):
            self.assertIn(sym, chrome_txt)


if __name__ == "__main__":
    unittest.main()
