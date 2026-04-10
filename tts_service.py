import asyncio, io, os
import edge_tts

VOICE = os.getenv("TTS_VOICE", "de-DE-KillianNeural")
RATE  = os.getenv("TTS_RATE", "+0%")


def synthesize(txt):
    if not txt or not txt.strip():
        return b""
    try:
        return asyncio.run(_synth(txt.strip()))
    except Exception as e:
        print("[TTS] failed: %s" % e)
        return b""


async def _synth(txt):
    communicate = edge_tts.Communicate(txt, VOICE, rate=RATE)
    buf = io.BytesIO()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            buf.write(chunk["data"])
    data = buf.getvalue()
    print("[TTS] got %d bytes" % len(data))
    return data
