from __future__ import annotations

import unittest

from backend.orchestrator import OllamaProvider, ProviderLocality, RouterConfig


class TestOllamaCloudAuth(unittest.IsolatedAsyncioTestCase):
    async def test_ollama_cloud_provider_sets_bearer_header_and_cloud_locality(self) -> None:
        provider = OllamaProvider(
            base_url="https://ollama.com",
            api_key="test_ollama_key_placeholder",
            provider_name="ollama_cloud",
            locality=ProviderLocality.CLOUD,
        )
        self.assertEqual(provider.locality, ProviderLocality.CLOUD)
        self.assertEqual(
            provider._auth_headers(),
            {"Authorization": "Bearer test_ollama_key_placeholder"},
        )
        self.assertTrue(await provider.is_available())

        cfg = RouterConfig(ollama_api_key="test_ollama_key_placeholder")
        spec_ids = {s.spec_id for s in cfg.build_default_catalog()}
        self.assertIn("ollama_cloud_fast", spec_ids)
        self.assertIn("ollama_cloud_advanced", spec_ids)


if __name__ == "__main__":
    unittest.main()
