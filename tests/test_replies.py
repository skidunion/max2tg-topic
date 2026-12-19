import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
from pymax import Message

from bridge import Bridge, Config, Media, Rendered, Telegram


def max_message(message_id, text, *, reply_to=None, reply_chat=7):
    payload = {"id": message_id, "chatId": 7, "type": "USER", "time": 0, "text": text}
    if reply_to is not None:
        payload["link"] = {
            "type": "REPLY",
            "chatId": reply_chat,
            "message": {"id": reply_to, "type": "USER", "time": 0, "text": "исходный <текст>"},
        }
    return Message.model_validate(payload)


class ReplyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.data_dir = Path(self.enterContext(TemporaryDirectory()))
        self.requests = []
        self.deleted = set()
        app = web.Application()
        app.router.add_post("/{method}", self.telegram_request)
        server = await self.enterAsyncContext(TestServer(app))
        self.url = str(server.make_url("/"))
        self.session = await self.enterAsyncContext(ClientSession())

    def bridge(self, topic=5):
        telegram = Telegram(self.session, "test", "-10010", topic, min_interval=0)
        telegram.base = self.url
        bridge = Bridge(Config("", self.data_dir, max_chat_id=7), None, telegram, self.session)
        bridge.sender_header = AsyncMock(return_value="<b>MAX</b>")
        bridge.user_name = AsyncMock(return_value="Участник")
        return bridge

    async def telegram_request(self, request):
        method = request.match_info["method"]
        if request.content_type == "application/json":
            params = await request.json()
        else:
            form = await request.post()
            params = {
                key: json.loads(form[key]) if key in {"media", "reply_parameters"} else form[key]
                for key in ("media", "reply_parameters", "caption")
                if key in form
            }
        self.requests.append((method, params))
        if params.get("reply_parameters", {}).get("message_id") in self.deleted:
            return web.json_response(
                {
                    "ok": False,
                    "error_code": 400,
                    "description": "Bad Request: message to be replied not found",
                },
                status=400,
            )
        message_id = 100 + 10 * len(self.requests)
        if method == "sendMediaGroup":
            result = [
                {"message_id": message_id + i, "caption": item.get("caption")}
                for i, item in enumerate(params["media"])
            ]
        else:
            result = {
                "message_id": message_id,
                "text": params.get("text"),
                "caption": params.get("caption"),
            }
        return web.json_response({"ok": True, "result": result})

    async def test_reply_after_restart_only_links_first_chunk(self):
        await self.bridge().process(max_message(1, "оригинал"))
        bridge = self.bridge()
        await bridge.process(max_message(2, "длинный ответ " * 400, reply_to=1))
        _, first, second = [params for _, params in self.requests]
        self.assertEqual(first["reply_parameters"], {"message_id": 110})
        self.assertEqual(first["message_thread_id"], 5)
        self.assertNotIn("<blockquote>", first["text"])
        self.assertNotIn("reply_parameters", second)
        self.assertEqual(bridge.state.telegram_id(2), 120)

    async def test_zero_reply_chat_uses_saved_route(self):
        bridge = self.bridge()
        await bridge.process(max_message(1, "оригинал"))
        await bridge.process(max_message(2, ".", reply_to=1, reply_chat=0))

        _, params = self.requests[-1]
        self.assertEqual(params["reply_parameters"], {"message_id": 110})
        self.assertNotIn("<blockquote>", params["text"])

    async def test_unknown_legacy_and_other_chat_targets_keep_the_quote(self):
        (self.data_dir / "state.json").write_text('{"forwarded": [1], "last_time": 1000}')
        bridge = self.bridge()
        await bridge.process(max_message(2, "новое"))
        await bridge.process(max_message(3, "ответ", reply_to=1, reply_chat=0))
        await bridge.process(max_message(4, "ответ", reply_to=2, reply_chat=8))
        await self.bridge(topic=6).process(max_message(5, "ответ", reply_to=2))
        for _, params in self.requests[1:]:
            self.assertNotIn("reply_parameters", params)
            self.assertIn("исходный &lt;текст&gt;</blockquote>", params["text"])

    async def test_deleted_target_retries_with_quote_in_album_caption(self):
        bridge = self.bridge()
        await bridge.process(max_message(1, "оригинал"))
        self.deleted.add(110)
        media = [Media("photo", f"{i}.jpg", b"test") for i in range(2)]
        rendered = await bridge.render(max_message(2, "ответ", reply_to=1))
        rendered.media = media
        bridge.render = AsyncMock(return_value=rendered)
        await bridge.process(max_message(2, "ответ", reply_to=1))

        self.assertEqual([method for method, _ in self.requests][1:], ["sendMediaGroup"] * 2)
        first, retry = [params for _, params in self.requests][1:]
        self.assertEqual(first["reply_parameters"], {"message_id": 110})
        self.assertNotIn("<blockquote>", first["media"][0]["caption"])
        self.assertNotIn("reply_parameters", retry)
        self.assertIn("<blockquote>", retry["media"][0]["caption"])
        self.assertEqual(bridge.state.telegram_id(2), 130)

    async def test_sticker_uses_separate_caption_as_reply_target(self):
        bridge = self.bridge()
        bridge.render = AsyncMock(
            return_value=Rendered(["автор"], [Media("sticker", "sticker.webp", b"test")])
        )
        await bridge.process(max_message(1, ""))
        await self.bridge().process(max_message(2, "ответ", reply_to=1))
        self.assertEqual(
            [method for method, _ in self.requests], ["sendSticker", "sendMessage", "sendMessage"]
        )
        self.assertEqual(self.requests[-1][1]["reply_parameters"], {"message_id": 120})
