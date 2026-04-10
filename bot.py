import asyncio
import io
import os
import time
import threading
from typing import Optional
from aiohttp import web

# for .env
from dotenv import load_dotenv
load_dotenv()

import discord
from discord.ext import commands
from discord import sinks as discord_sinks
from stt         import transcribe_audio
from tts_service import synthesize
from n8n_client  import send_to_n8n


# initializing
TOKEN = os.getenv("DISCORD_TOKEN")
TARGET_USER_ID = int(os.getenv("DISCORD_USER_ID", "0"))
VOICE_CATEGORY_ID = int(os.getenv("VOICE_CATEGORY_ID", "0"))
SILENCE_TIMEOUT = float(os.getenv("SILENCE_TIMEOUT", "2.0"))
MIN_AUDIO_DURATION = float(os.getenv("MIN_AUDIO_DURATION", "0.5"))
BYTES_PER_SECOND = 48000*2*2

intents = discord.Intents.default()
intents.voice_states = True
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents)

active_vc: Optional[discord.VoiceClient] = None
listen_task = None
processing_lock = asyncio.Lock()



class AudioBuffer:
    # only one thread accesses list for audio frame sending to prevent race conditions
    # because Discord sends frames and bot is runn8ing in main thread
    def __init__(self):
        self._frames: list[bytes] = [] # list of audio frames
        self._last_frame_time: float = 0.0 # time stamp of last frame
        self._lock = threading.Lock() # thread lock

    # rest logic
    def add_frame(self, pcm: bytes) -> None:
        with self._lock:
            if pcm:
                self._frames.append(pcm)
                self._last_frame_time = time.monotonic()

    def dump(self):
        with self._lock:
            if not self._frames:
                return None
            data = b"".join(self._frames)
            self._frames = []
            self._last_frame_time = 0.0
            return data

    @property
    def last_frame_time(self):
        with self._lock:
            return self._last_frame_time

    @property
    def has_audio(self):
        with self._lock:
            return bool(self._frames)

# py-cord audio data receiver
# only user mic is listened to

class AudioListener(discord_sinks.Sink):

    __sink_listeners__: list = []

    def __init__(self, buffer: AudioBuffer):
        super().__init__()
        self._buffer = buffer

    # false: it is PCM
    def is_opus(self):
        return False

    def walk_children(self):
        return iter([])

    # data: VoiceData object with decoded PCM audio
    # user: Discord User owning the audio
    def write(self, data, user) -> None:
        user_id = getattr(user, "id", user)
        if user_id != TARGET_USER_ID:
            return
        pcm = getattr(data, "pcm", None) or bytes(data)
        if pcm:
            self._buffer.add_frame(pcm)

    def cleanup(self):
        pass

# callback func
def on_recording_done(exc):
    if exc:
        print("[Bot] recording stopped with error: %s" % exc)


async def speak(text: str) -> None:
    # used for greeting when entering, answering, callback replies from n8n
    global active_vc
    if active_vc is None or not active_vc.is_connected():
        return

    # thread logic to prevent bot from doing nothing while synthesizing text
    loop = asyncio.get_event_loop()
    audio_bytes = await loop.run_in_executor(None, synthesize, text)

    if not audio_bytes:
        return

    if active_vc is None or not active_vc.is_connected():
        return

    if active_vc.is_playing():
        active_vc.stop()

    # FFmpeg processing
    buf = io.BytesIO(audio_bytes)
    source = discord.FFmpegPCMAudio(buf, pipe=True)
    done = asyncio.Event()

    def after(err):
        if err:
            print("[Play] error: %s" % err)
        loop.call_soon_threadsafe(done.set)

    active_vc.play(source, after=after)
    await done.wait()


# n8n callback server settings
CALLBACK_PORT = int(os.getenv("CALLBACK_PORT", "8765"))
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
LLM_MODEL  = os.getenv("LLM_MODEL", "llama3.1:8b") # can be other model as well -> choose wisely


def summarize(t: str) -> str:
    import requests as _req

    body = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": "Summarize in one short sentence. No markdown, max 20 words."},
            {"role": "user",   "content": t},
        ],
        "stream": False,
    }

    try:
        r = _req.post(OLLAMA_URL + "/api/chat", json=body, timeout=60)
        r.raise_for_status()
        return r.json()["message"]["content"].strip()
    except Exception as err:
        print("[Summarize] failed: %s" % err)
        return t # fallback


async def handle_callback(request: web.Request) -> web.Response:
    # n8n hits this endpoint when done with a workflow
    # async callback to give some workflows (outlook, calendar etc) time
    try:
        data = await request.json()
    except Exception:
        return web.Response(status=400, text="Invalid JSON")

    msg = str(data.get("text", "")).strip()
    if not msg:
        return web.Response(status=400, text="Missing 'text'")

    # log a preview so to see whats coming in
    snippet = msg[:80] + ("..." if len(msg) > 80 else "")
    print('[Callback] got: "%s"' % snippet)

    asyncio.create_task(speak(msg))
    return web.Response(text="ok")


async def start_cb_server():
    # boots up the http server n8n sends callbacks to
    app = web.Application()
    app.router.add_post("/callback", handle_callback)

    runner = web.AppRunner(app)
    await runner.setup()

    # 0.0.0.0 so it works on lan not just localhost
    site = web.TCPSite(runner, "0.0.0.0", CALLBACK_PORT)
    await site.start()
    print("[Callback] up on port %d" % CALLBACK_PORT)


async def process_audio(raw: bytes):
    global active_vc

    # lock so we dont overlap responses if user talks again quickly
    async with processing_lock:
        if active_vc is None or not active_vc.is_connected():
            return

        d = len(raw) / BYTES_PER_SECOND # calc duration
        print("\n[Pipeline] got %.1fs of audio" % d)

        if active_vc.is_playing(): # cut off anything playing
            active_vc.stop()

        loop = asyncio.get_event_loop()

        # 1. transcribe
        print("[STT] transcribing...")
        try:
            transcribed = await loop.run_in_executor(None, transcribe_audio, raw)
        except RuntimeError as e:
            print("[STT] whisper crashed: %s" % e)
            return
        transcribed = transcribed.strip()

        if not transcribed:
            print("[STT] empty, skipping")
            return
        print('[STT] heard: "%s"' % transcribed)

        # 2. llm via n8n
        print("[n8n] sending....")
        try:
            response = await loop.run_in_executor(None, send_to_n8n, transcribed)
        except Exception as e:
            print("[n8n] request failed: %s" % e)
            return

        if not response:
            print("[n8n] got nothing back")
            return

        snippet = response[:120] + ("..." if len(response) > 120 else "")
        print('[n8n] → "%s"' % snippet)

        # 3. speak
        print("[TTS] speaking...")
        await speak(response)
        print("[Play] done")


async def silence_checker(buffer: AudioBuffer):
    # discord has no "user stopped talking" event
    # so implemented silence timeout > 250ms
    print("[Bot] listening (silence: %ss  min: %ss)" % (SILENCE_TIMEOUT, MIN_AUDIO_DURATION))

    while True:
        await asyncio.sleep(0.25) # 250ms seems the best compromise for me

        if not buffer.has_audio:
            continue

        elapsed = time.monotonic() - buffer.last_frame_time

        if elapsed < SILENCE_TIMEOUT:
            continue

        if processing_lock.locked():
            buffer.dump()
            print("[Bot] busy, dropped audio")
            continue

        a = buffer.dump() # grab everything
        if not a:
            continue

        clip_len = len(a) / BYTES_PER_SECOND
        if clip_len < MIN_AUDIO_DURATION:
            print("[Bot] too short (%.2fs)" % clip_len)
            continue

        asyncio.create_task(process_audio(a))


@bot.event
async def on_ready():
    print("\n[Bot] online as %s (%s)" % (bot.user, bot.user.id))
    print("[Bot] waiting for user %d in category %d\n" % (TARGET_USER_ID, VOICE_CATEGORY_ID))
    asyncio.create_task(start_cb_server()) # start http server alongside bot


@bot.event
async def on_voice_state_update(member, before, after):
    global active_vc, listen_task

    if member.id != TARGET_USER_ID:
        return # if another user except you then ignore (but I recommend using a private server for this)

    guild = member.guild

    # check if a channel belongs to target category
    in_cat = lambda ch: ch is not None and ch.category_id == VOICE_CATEGORY_ID

    joined = in_cat(after.channel)
    left   = in_cat(before.channel) and not in_cat(after.channel)

    if joined:
        if listen_task and not listen_task.done():
            listen_task.cancel()
            try:
                await listen_task
            except asyncio.CancelledError:
                pass
            listen_task = None

        # disconnect from old vc if there is one
        if guild.voice_client:
            try:
                guild.voice_client.stop_recording()
            except Exception:
                pass
            await guild.voice_client.disconnect(force=True)
            await asyncio.sleep(0.3) # let discord catch up

        channel = after.channel
        print("\n[Bot] joining '%s'..." % channel.name)
        active_vc = await channel.connect()

        # sometimes is_connected() is still false right after connect, wait a bit
        for _ in range(100): # 10s max
            if active_vc.is_connected():
                break
            await asyncio.sleep(0.1)
        else:
            print("[Bot] connection timed out")
            await active_vc.disconnect(force=True)
            active_vc = None
            return

        # await asyncio.sleep(0.5) 
        # tiny pause before greeting sounds more natural 
        # but because generating takes so long (at least for me) it's not needed
        await speak("hey") # Change as you wish, I like a simple Hey

        buf = AudioBuffer()
        sink = AudioListener(buf)
        sink.vc = active_vc # needed because of py-cord 2.8 bug

        try:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                active_vc.start_recording(sink, on_recording_done)
        except Exception as e:
            print("[Bot] couldnt start recording: %s" % e)
            await active_vc.disconnect(force=True)
            active_vc = None
            return

        listen_task = asyncio.create_task(silence_checker(buf))

    elif left:
        print("\n[Bot] user left, cleaning up")

        if listen_task and not listen_task.done():
            listen_task.cancel()
            try:
                await listen_task
            except asyncio.CancelledError:
                pass
            listen_task = None

        if guild.voice_client:
            try:
                guild.voice_client.stop_recording()
            except Exception:
                pass
            await guild.voice_client.disconnect(force=True)

        active_vc = None
        print("[Bot] disconnected\n")


if __name__ == "__main__":
    # sanity check
    missing = []
    if not TOKEN:               missing.append("DISCORD_TOKEN")
    if TARGET_USER_ID == 0:     missing.append("DISCORD_USER_ID")
    if VOICE_CATEGORY_ID == 0:  missing.append("VOICE_CATEGORY_ID")
    if not os.getenv("N8N_WEBHOOK_URL", "").startswith("http"):
        missing.append("N8N_WEBHOOK_URL")

    if missing:
        print("missing in .env:\n  " + "\n  ".join(missing))
        exit(1)

    print("=" * 55)
    print("  Discord Voice Assistant Bot")
    print("  STT: faster-whisper (local)")
    print("  LLM: Ollama via n8n (localhost:11434)")
    print("  TTS: edge-tts (Microsoft Neural)")
    print("=" * 55)

    bot.run(TOKEN)
