import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app import services


class GeminiEmbeddingTests(unittest.IsolatedAsyncioTestCase):
    async def test_embed_texts_uses_query_and_document_task_types(self):
        model_api = SimpleNamespace(
            embed_content=AsyncMock(side_effect=[
                SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1, 0.2])]),
                SimpleNamespace(embeddings=[SimpleNamespace(values=[0.3, 0.4])]),
            ]),
        )
        async_client = MagicMock()
        async_client.models = model_api
        async_client.__aenter__ = AsyncMock(return_value=async_client)
        async_client.__aexit__ = AsyncMock(return_value=None)

        with (
            patch.object(services.genai, "Client", return_value=SimpleNamespace(aio=async_client)) as create_client,
            patch.object(services, "GEMINI_API_KEY", "test-key"),
        ):
            embeddings = await services.embed_texts(["query", "document"], query_count=1)

        self.assertEqual(embeddings, [[0.1, 0.2], [0.3, 0.4]])
        create_client.assert_called_once_with(api_key="test-key")
        calls = model_api.embed_content.await_args_list
        self.assertEqual(calls[0].kwargs["contents"], ["query"])
        self.assertEqual(calls[0].kwargs["config"].task_type, "RETRIEVAL_QUERY")
        self.assertEqual(calls[1].kwargs["contents"], ["document"])
        self.assertEqual(calls[1].kwargs["config"].task_type, "RETRIEVAL_DOCUMENT")

    async def test_embed_texts_rejects_incomplete_gemini_response(self):
        model_api = SimpleNamespace(
            embed_content=AsyncMock(return_value=SimpleNamespace(embeddings=[])),
        )
        async_client = MagicMock()
        async_client.models = model_api
        async_client.__aenter__ = AsyncMock(return_value=async_client)
        async_client.__aexit__ = AsyncMock(return_value=None)

        with (
            patch.object(services.genai, "Client", return_value=SimpleNamespace(aio=async_client)),
            patch.object(services, "GEMINI_API_KEY", "test-key"),
        ):
            with self.assertRaisesRegex(ValueError, "Gemini returned an unexpected embedding response"):
                await services.embed_texts(["query"], query_count=1)


if __name__ == "__main__":
    unittest.main()
