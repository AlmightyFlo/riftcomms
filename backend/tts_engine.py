from __future__ import annotations

import base64
import logging

logger = logging.getLogger(__name__)


class TTSEngine:
    """Synthesizes fast, crisp neural voice callouts using `edge-tts`.

    Streams MP3 bytes in memory (no temp files) and returns base64-encoded audio
    for instant browser Web Audio playback. If offline or unavailable, returns
    None so the companion UI smoothly falls back to browser Web Speech API.
    """

    async def synthesize_b64(
        self,
        text: str,
        voice: str = "en-US-GuyNeural",
        rate: str = "+12%",
    ) -> tuple[str | None, str | None]:
        if not text or text.upper() == "SILENT":
            return None, None

        try:
            import edge_tts

            communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
            chunks: list[bytes] = []
            async for chunk in communicate.stream():
                if chunk.get("type") == "audio":
                    data = chunk.get("data")
                    if data:
                        chunks.append(data)

            if not chunks:
                return None, None

            mp3_bytes = b"".join(chunks)
            return base64.b64encode(mp3_bytes).decode("ascii"), "audio/mpeg"
        except Exception as exc:
            logger.debug("edge-tts synthesis unavailable (%s); UI will use browser speech fallback", exc)
            return None, None
