from __future__ import annotations

from pathlib import Path
import unittest

from backend.kernel import LayerDependencyValidator

REPO_ROOT = Path(__file__).resolve().parents[2]


class TestDrop62LivingNeuralNetwork(unittest.TestCase):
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

    def test_neural_stimulus_physics_and_circumstance_profiles_exist(self) -> None:
        stim_path = REPO_ROOT / "frontend" / "src" / "lib" / "neuralStimulus.ts"
        self.assertTrue(stim_path.is_file())
        content = stim_path.read_text(encoding="utf-8")

        for symbol in (
            "NeuralStimulusEngine",
            "generateNeuralTopology",
            "resolveResonanceProfile",
            "injectImpulse",
            "setPointer",
            "shockwaveRadius",
            "reducedMotion",
            "urgent_crisis",
            "meeting_imminent",
            "in_meeting",
            "deep_work",
            "collaborating_in_room",
            "#FF3B5C",
        ):
            self.assertIn(symbol, content, f"Missing stimulus symbol '{symbol}'")

    def test_custom_glsl_vibration_and_shockwave_shaders_exist(self) -> None:
        shader_path = REPO_ROOT / "frontend" / "src" / "components" / "NeuralNetworkShaders.ts"
        self.assertTrue(shader_path.is_file())
        glsl = shader_path.read_text(encoding="utf-8")

        for uniform in (
            "NODE_VERTEX_SHADER",
            "NODE_FRAGMENT_SHADER",
            "FILAMENT_VERTEX_SHADER",
            "FILAMENT_FRAGMENT_SHADER",
            "PACKET_VERTEX_SHADER",
            "PACKET_FRAGMENT_SHADER",
            "uVibrationAmp",
            "uVibrationFreq",
            "uShockwaveRadius",
            "uShockwaveIntensity",
            "uPointer3D",
            "uPointerStrength",
            "uBass",
        ):
            self.assertIn(uniform, glsl, f"Missing GLSL shader uniform/symbol '{uniform}'")

    def test_neural_canvas_audio_hook_and_chrome_wiring(self) -> None:
        fe_src = REPO_ROOT / "frontend" / "src"
        canvas_path = fe_src / "components" / "NeuralNetworkCanvas.tsx"
        audio_path = fe_src / "lib" / "useAudioReactivity.ts"
        chrome_path = fe_src / "components" / "CommandDeckChrome.tsx"

        for p in (canvas_path, audio_path, chrome_path):
            self.assertTrue(p.is_file(), f"Missing Drop 6.2 file: {p}")

        canvas_txt = canvas_path.read_text(encoding="utf-8")
        self.assertIn("AdditiveBlending", canvas_txt)
        self.assertIn("#000000", canvas_txt)
        self.assertIn("useAudioReactivity", canvas_txt)
        self.assertIn("pointermove", canvas_txt)
        self.assertIn("reducedMotion", canvas_txt)

        audio_txt = audio_path.read_text(encoding="utf-8")
        self.assertIn("createAnalyser", audio_txt)
        self.assertIn("getByteFrequencyData", audio_txt)

        chrome_txt = chrome_path.read_text(encoding="utf-8")
        self.assertIn("NeuralNetworkCanvas", chrome_txt)
        self.assertIn("fireStimulus", chrome_txt)
        self.assertIn("pulseSignal", chrome_txt)


if __name__ == "__main__":
    unittest.main()
