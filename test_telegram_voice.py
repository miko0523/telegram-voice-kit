import io
import shutil
import struct
import unittest
import wave
from unittest.mock import Mock, patch

import requests

import telegram_voice as voice


def sample_wav():
    data = io.BytesIO()
    with wave.open(data, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(struct.pack("<h", 1000) * 4000)
    return data.getvalue()


class VoiceTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg"), "requires ffmpeg")
    def test_real_ogg_conversion(self):
        result = voice.to_voice_note(sample_wav())
        self.assertTrue(result.startswith(b"OggS"))
        self.assertIn(b"OpusHead", result[:256])

    @patch("telegram_voice.requests.post")
    def test_multipart_voice_receipt(self, post):
        post.return_value = Mock(ok=True, status_code=200)
        post.return_value.json.return_value = {
            "ok": True, "result": {"message_id": 7, "voice": {"file_id": "synthetic"}}
        }
        audio = b"OggS" + b"OpusHead"
        self.assertEqual(7, voice.send_voice(audio, "123", "synthetic-token", 4))
        self.assertEqual(post.call_args.kwargs["files"]["voice"], ("voice.ogg", audio, "audio/ogg"))
        self.assertIn('"message_id": 4', post.call_args.kwargs["data"]["reply_parameters"])

    @patch("telegram_voice.requests.post", side_effect=requests.Timeout("secret-in-url"))
    def test_timeout_unknown_not_retried(self, post):
        with self.assertRaises(voice.DeliveryUnknown) as err:
            voice.send_voice(b"OggSOpusHead", "123", "synthetic-token")
        self.assertNotIn("secret-in-url", str(err.exception))
        self.assertEqual(1, post.call_count)

    @patch("telegram_voice.requests.post")
    def test_empty_never_uploaded(self, post):
        with self.assertRaises(voice.VoiceError):
            voice.send_voice(b"", "123", "synthetic-token")
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
