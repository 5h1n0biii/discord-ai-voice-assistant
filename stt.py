import os
import numpy as np
from faster_whisper import WhisperModel

# discord sends 48khz stereo, whisper wants 16khz mono
DISCORD_SR = 48000
WHISPER_SR = 16000

_model = None


def _get_model():
    global _model
    if _model is None:
        size = os.getenv("WHISPER_MODEL", "base")
        print("[STT] loading whisper '%s'..." % size)
        _model = WhisperModel(size, device="cpu", compute_type="int8") # int8 saves a lot of ram
        print("[STT] ready")
    return _model


def transcribe_audio(pcm):
    if not pcm:
        return ""

    audio = np.frombuffer(pcm, dtype=np.int16)

    if len(audio) % 2 != 0:
        audio = audio[:-1]

    # stereo -> mono
    audio = audio.reshape(-1, 2).mean(axis=1).astype(np.int16)

    # downsample 48k -> 16k, just take every 3rd sample
    audio = audio[::DISCORD_SR // WHISPER_SR]

    audio_f32 = audio.astype(np.float32) / 32768.0 # normalize to [-1, 1]

    try:
        model = _get_model()
        lang = os.getenv("WHISPER_LANGUAGE", "de") or None

        segments, info = model.transcribe(
            audio_f32,
            beam_size=5,
            language=lang,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=500),
        )

        txt = " ".join(seg.text.strip() for seg in segments).strip()

        if txt:
            print("[STT] %s (%.0f%%)" % (info.language, info.language_probability * 100))

        return txt

    except Exception as e:
        print("[STT] failed: %s" % e)
        return ""
