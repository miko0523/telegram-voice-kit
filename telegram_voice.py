"""Bridge-independent example: text -> TTS -> Ogg/Opus -> Telegram voice."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

import requests


class VoiceError(RuntimeError):
    pass


class DeliveryUnknown(VoiceError):
    """Telegram might have accepted the request; do not resend blindly."""


def env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise VoiceError(f"Missing environment variable: {name}")
    return value


def synthesize(text: str) -> bytes:
    """Example TTS provider; replace this function if you use another one."""
    voice = quote(env("ELEVENLABS_VOICE_ID"), safe="")
    try:
        response = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice}",
            params={"output_format": "mp3_44100_128"},
            json={
                "text": text,
                "model_id": os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2"),
            },
            headers={"xi-api-key": env("ELEVENLABS_API_KEY"), "Accept": "audio/mpeg"},
            timeout=(10, 90), allow_redirects=False,
        )
    except requests.RequestException:
        raise VoiceError("TTS request failed; check provider status before retrying.") from None
    if not response.ok or not response.content:
        raise VoiceError(f"TTS failed or returned empty audio (HTTP {response.status_code}).")
    return response.content


def to_voice_note(audio: bytes) -> bytes:
    if not audio:
        raise VoiceError("Empty source audio.")
    try:
        result = subprocess.run(
            [
                "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-i", "pipe:0", "-vn", "-ac", "1", "-ar", "48000",
                "-af", "adelay=120:all=1,apad=pad_dur=0.15",
                "-c:a", "libopus", "-b:a", "64k", "-vbr", "on",
                "-application", "audio", "-f", "ogg", "pipe:1",
            ],
            input=audio, capture_output=True, timeout=60, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise VoiceError("FFmpeg unavailable or timed out; check its installation.") from None
    if result.returncode or not result.stdout.startswith(b"OggS"):
        raise VoiceError("FFmpeg could not produce an Ogg voice note.")
    return result.stdout


def send_voice(ogg: bytes, chat_id: str, token: str, reply_to: int | None = None) -> int:
    if not ogg.startswith(b"OggS") or b"OpusHead" not in ogg[:256] or len(ogg) > 50_000_000:
        raise VoiceError("Expected nonempty Ogg/Opus audio within the upload limit.")
    data = {"chat_id": chat_id}
    if reply_to is not None:
        data["reply_parameters"] = json.dumps({"message_id": reply_to})
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendVoice",
            data=data,
            files={"voice": ("voice.ogg", ogg, "audio/ogg")},
            timeout=(10, 60), allow_redirects=False,
        )
    except requests.RequestException:
        # Exception strings may contain the bot token embedded in the URL.
        raise DeliveryUnknown("Telegram delivery is unknown; inspect the target chat before retrying.") from None
    try:
        payload = response.json()
    except ValueError:
        raise DeliveryUnknown("Telegram response could not be confirmed.") from None
    if isinstance(payload, dict) and payload.get("ok") is False and response.status_code < 500:
        raise VoiceError(f"Telegram rejected the request (HTTP {response.status_code}).")
    result = payload.get("result") if isinstance(payload, dict) else None
    if (not response.ok or not isinstance(payload, dict) or payload.get("ok") is not True or not isinstance(result, dict)
            or not isinstance(result.get("message_id"), int) or not isinstance(result.get("voice"), dict)):
        raise DeliveryUnknown("A voice-message receipt could not be confirmed.")
    return result["message_id"]


def speak(text: str, chat_id: str, token: str, reply_to: int | None = None) -> int:
    text = text.strip()
    if not text:
        raise VoiceError("No text to speak.")
    return send_voice(to_voice_note(synthesize(text)), chat_id, token, reply_to)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--audio", type=Path, help="Use existing audio; no TTS provider needed")
    source.add_argument("--stdin", action="store_true", help="Read spoken text from stdin")
    parser.add_argument("--reply-to", type=int, help="Optional Telegram message ID in this chat")
    args = parser.parse_args()
    try:
        chat_id, token = env("TELEGRAM_CHAT_ID"), env("TELEGRAM_BOT_TOKEN")
        if args.audio:
            message = send_voice(to_voice_note(args.audio.read_bytes()), chat_id, token, args.reply_to)
        else:
            message = speak(sys.stdin.read(), chat_id, token, args.reply_to)
    except DeliveryUnknown as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (VoiceError, OSError) as exc:
        # OSError may contain local paths: do not publish it in logs.
        print(str(exc) if isinstance(exc, VoiceError) else "Could not read input audio.", file=sys.stderr)
        return 1
    print(f"Telegram voice confirmed: message_id={message}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
