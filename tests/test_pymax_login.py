import unittest

from pymax.types.domain import InlineKeyboardAttachment, StickerAttachment
from pymax.types.domain.attachments.keyboards.inline import CallbackButton
from pymax.types.domain.login import LoginResponse
from pymax.types.domain.message import Message


class LoginResponseTests(unittest.TestCase):
    def test_attachment_metadata_can_be_missing(self):
        attachments = [
            {
                "_type": "STICKER",
                "url": "https://example.test/sticker",
                "stickerId": 10,
                "width": 64,
                "height": 64,
                "stickerType": "IMAGE",
                "audio": False,
            },
            {
                "_type": "INLINE_KEYBOARD",
                "callbackId": "example",
                "keyboard": {
                    "buttons": [
                        [{"type": "CALLBACK", "text": "Next", "payload": "next"}],
                        [
                            {
                                "type": "CALLBACK",
                                "text": "Open",
                                "payload": "open",
                                "intent": "default",
                            },
                        ],
                    ],
                },
            },
        ]
        message = {"id": 100, "type": "USER", "time": 1000, "attaches": attachments}
        response = LoginResponse.model_validate(
            {
                "chats": [
                    {
                        "id": 1,
                        "type": "DIALOG",
                        "status": "ACTIVE",
                        "owner": 42,
                        "lastMessage": message,
                    },
                ],
            },
        )

        last_message = response.chats[0].last_message
        self.assertIsInstance(last_message, Message)
        sticker, keyboard = last_message.attaches
        self.assertIsInstance(sticker, StickerAttachment)
        self.assertEqual(sticker.sticker_id, 10)
        self.assertIsNone(sticker.time)
        self.assertIsInstance(keyboard, InlineKeyboardAttachment)
        (first,), (second,) = keyboard.keyboard.buttons
        self.assertIsInstance(first, CallbackButton)
        self.assertEqual(first.payload, "next")
        self.assertIsNone(first.intent)
        self.assertEqual(second.intent, "default")
