"""Speech-to-text for the youtube (no-captions) and instagram adapters.

Two ways to get words out of audio, the same rules applied to both:

- **A transcription service** (``[speech] service_url``): any server with OpenAI's
  ``POST /v1/audio/transcriptions`` route, such as whisper.cpp's ``whisper-server`` on a GPU.
  A large model there takes a second or two per reel.
- **The local model**: faster-whisper on the CPU, behind the ``[whisper]`` extra. No server,
  no key. It is also the fallback: when the service is down or refuses, the clip is
  transcribed locally and the stage record says so.
"""

from __future__ import annotations

from quarry.errors import QuarryError

_DEFAULT_MODEL = "small"
_RATE = 16_000


class Heard(str):
    """A transcript that remembers how it was made. It is a ``str`` (the text), so callers
    that only want words need not care; the attributes feed the capture's stage record.

    ``speech_seconds`` is how much voice the non-speech filter kept out of ``duration``.
    ``withheld`` is set, and the text is empty, when the recogniser returned words that
    should not be trusted (see ``transcribe``).
    """

    language: str = ""
    language_probability: float = 0.0
    duration: float = 0.0
    speech_seconds: float = 0.0
    model: str = ""
    forced_language: str = ""
    withheld: str = ""
    backend: str = "local"  # "local", or "service" when the transcription service did it
    dropped_segments: int = 0  # segments the service itself marked as probably not speech
    service_error: str = ""  # why the service was not used, when it was configured

    def describe(self) -> str:
        """One line for a stage record."""
        return self._describe() + self._where()

    def _where(self) -> str:
        if self.service_error:
            return (
                f"; the transcription service was not used ({self.service_error}), "
                "so the local model did this"
            )
        if self.backend == "service" and self.dropped_segments:
            return f"; {self.dropped_segments} segments marked as probably not speech left out"
        return ""

    def _describe(self) -> str:
        if self.withheld:
            return self.withheld
        if not self:
            return (
                f"no speech in the {self.duration:.0f} s clip (music or silence)"
                if self.duration
                else "no speech recognised (music or silence)"
            )
        how = (
            f"language forced to {self.forced_language} after a doubtful detection"
            if self.forced_language
            else f"language {self.language} ({self.language_probability:.2f})"
            if self.language
            else ""
        )
        heard = (
            f"{self.speech_seconds:.0f} s of speech in a {self.duration:.0f} s clip; "
            if self.duration
            else ""
        )
        tail = f"; {how}" if how else ""
        on = " on the transcription service" if self.backend == "service" else ""
        return (
            f"{len(self.split())} words; {heard}model {self.model or 'unknown'}{on}{tail}; "
            "machine transcript, names and numbers may be misheard"
        )


def available() -> bool:
    import importlib.util

    return importlib.util.find_spec("faster_whisper") is not None


def usable(speech=None) -> bool:
    """Whether a clip can be transcribed at all: a service is configured, or the local
    model is installed."""
    return bool(getattr(speech, "service_url", "")) or available()


def _samples(audio_path: str):  # pragma: no cover - ffmpeg/numpy
    """The audio as 16 kHz mono float32 samples, decoded by ffmpeg when it is installed.

    faster-whisper decodes through PyAV by default, and that pairing broke once (PyAV 19
    removed an argument faster-whisper passes), silently, for weeks. ffmpeg is already
    required for frames, and handing the model samples takes PyAV out of the path. Returns
    the path unchanged when ffmpeg is missing, so the old route still works.
    """
    import shutil
    import subprocess

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return audio_path
    import numpy as np

    done = subprocess.run(
        [ffmpeg, "-v", "error", "-nostdin", "-i", audio_path, "-vn", "-ac", "1",
         "-ar", str(_RATE), "-f", "s16le", "-"],
        capture_output=True,
    )  # fmt: skip
    if done.returncode != 0:
        detail = done.stderr.decode("utf-8", "replace").strip()[-200:]
        raise QuarryError(f"ffmpeg could not decode the audio: {detail}")
    return np.frombuffer(done.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def _recognise(audio, speech, language):  # pragma: no cover - model
    from faster_whisper import WhisperModel

    wm = WhisperModel(speech.model, device="cpu", compute_type="int8")
    segments, info = wm.transcribe(audio, vad_filter=speech.vad_filter, language=language)
    return " ".join(seg.text.strip() for seg in segments).strip(), info


class _Info:
    """What a recognition pass reports besides the words (the shape faster-whisper uses)."""

    def __init__(self, **kw):
        self.language = ""
        self.language_probability = 0.0
        self.duration = 0.0
        self.duration_after_vad = 0.0
        self.dropped = 0
        self.__dict__.update(kw)


def _upload(audio_path: str) -> tuple[bytes, str]:  # pragma: no cover - ffmpeg
    """The bytes to send and a file name for them: 16 kHz mono FLAC when ffmpeg is installed
    (a reel's video track is most of its size and the server only wants the sound),
    otherwise the file as it is."""
    import os
    import shutil
    import subprocess

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        done = subprocess.run(
            [ffmpeg, "-v", "error", "-nostdin", "-i", audio_path, "-vn", "-ac", "1",
             "-ar", str(_RATE), "-f", "flac", "-"],
            capture_output=True,
        )  # fmt: skip
        if done.returncode == 0 and done.stdout:
            return done.stdout, "audio.flac"
        detail = done.stderr.decode("utf-8", "replace").strip()[-200:]
        raise QuarryError(f"ffmpeg could not decode the audio: {detail}")
    with open(audio_path, "rb") as f:
        return f.read(), os.path.basename(audio_path)


def _post(url: str, fields: dict[str, str], payload: bytes, name: str, timeout: float) -> dict:
    """POST a multipart form with one file and return the JSON reply."""
    import json
    import urllib.request
    import uuid

    boundary = uuid.uuid4().hex
    body = b""
    for k, v in fields.items():
        body += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
        ).encode()
    body += (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode()
    body += payload + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(  # noqa: S310 - the URL comes from the user's own config
        url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8", "replace"))


def _endpoint(service_url: str) -> str:
    base = service_url.rstrip("/")
    return base if base.endswith("/audio/transcriptions") else f"{base}/v1/audio/transcriptions"


def _remote(payload: tuple[bytes, str], speech, language):
    """One recognition pass on the service. Returns ``(text, info)`` like ``_recognise``.

    Three things measured on whisper.cpp's server and faster-whisper servers shape this:

    - A server's own non-speech filter is not a guarantee. One returned invented words over
      a music-only clip, with ``no_speech_prob`` 0.87 on the segment. Segments above
      ``max_no_speech_prob`` are dropped here whatever the server's filter did.
    - With no speech found, the language fields repeat the previous request's. They are
      ignored unless segments came back.
    - Servers name the filter differently (``vad`` on whisper.cpp, ``vad_filter`` on
      faster-whisper servers), so both are sent.
    """
    data, name = payload
    on = "true" if speech.vad_filter else "false"
    fields = {"response_format": "verbose_json", "vad": on, "vad_filter": on}
    if language:
        fields["language"] = language
    reply = _post(_endpoint(speech.service_url), fields, data, name, speech.service_timeout)
    if not isinstance(reply, dict) or "error" in reply:
        raise QuarryError(f"the service answered with an error: {str(reply)[:160]}")
    segments = reply.get("segments")
    if segments is None:  # a plain {"text": ...} reply: nothing to filter on
        segments = [{"text": reply.get("text", ""), "start": 0.0, "end": 0.0}]
    kept = [
        s
        for s in segments
        if str(s.get("text", "")).strip()
        and float(s.get("no_speech_prob", 0.0) or 0.0) <= speech.max_no_speech_prob
    ]
    text = " ".join(str(s["text"]).strip() for s in kept).strip()
    duration = float(reply.get("duration", 0.0) or 0.0)
    voiced = sum(max(float(s.get("end", 0)) - float(s.get("start", 0)), 0.0) for s in kept)
    info = _Info(
        duration=duration,
        # no server reports how much the filter kept; the segments' own length stands in
        duration_after_vad=min(voiced, duration) if duration else voiced,
        dropped=sum(1 for s in segments if str(s.get("text", "")).strip()) - len(kept),
    )
    if kept:
        probs = reply.get("language_probabilities")
        if isinstance(probs, dict) and probs:  # whisper.cpp: {"en": 0.99}, the code we want
            code = max(probs, key=lambda k: probs[k])
            info.language, info.language_probability = code, float(probs[code])
        else:
            info.language = str(reply.get("language", "") or "")
            info.language_probability = float(
                reply.get("detected_language_probability", 0.0)
                or reply.get("language_probability", 0.0)
                or (1.0 if language else 0.0)  # not reported: do not call it doubtful
            )
        if language:
            info.language = language
    return text, info


def service_check(speech, timeout: float = 5.0) -> str | None:
    """Why the configured service cannot be reached right now, or ``None``."""
    import urllib.request

    base = speech.service_url.rstrip("/")
    for cut in ("/v1/audio/transcriptions", "/audio/transcriptions", "/v1"):
        if base.endswith(cut):
            base = base[: -len(cut)]
            break
    try:
        with urllib.request.urlopen(f"{base}/health", timeout=timeout) as resp:  # noqa: S310
            return None if resp.status == 200 else f"HTTP {resp.status} from {base}/health"
    except Exception as e:  # noqa: BLE001 - report whatever broke
        return f"{base}/health: {type(e).__name__}: {' '.join(str(e).split())[:120]}"


def transcribe(audio_path: str, speech=None, model: str | None = None) -> Heard:
    """Transcribe an audio or video file. Raises if no service is configured and the
    [whisper] extra is absent.

    ``speech`` is the ``[speech]`` config. Three things learned from transcribing 180 reels
    are built in:

    - **The non-speech filter is on.** Without it the model writes words over music.
    - **Too little voice is not a transcript.** Music-only clips still came back as "you"
      or "Thanks for watching!" from under a second of detected voice. Under
      ``min_speech_seconds`` the words are withheld and the reason recorded.
    - **A doubtful language is retried.** Two English reels were detected as Italian at
      about 0.5 and transcribed as nonsense. Below ``min_language_probability`` the clip is
      transcribed again in ``fallback_language``, if one is set.
    """
    from quarry.config import SpeechConfig

    speech = speech or SpeechConfig()
    if model:
        speech = SpeechConfig(**{**speech.__dict__, "model": model})
    local = available()
    if not speech.service_url and not local:
        raise QuarryError(
            "audio transcription needs the [whisper] extra (pip install 'quarry-kb[whisper]') "
            "or a transcription service ([speech] service_url)"
        )
    backend, service_error = "local", ""
    text, info = "", None
    if speech.service_url:
        try:
            payload = _upload(audio_path)
            text, info = _remote(payload, speech, None)
            backend = "service"
        except Exception as e:  # noqa: BLE001 - any failure of the service means fall back
            service_error = f"{type(e).__name__}: {' '.join(str(e).split())[:120]}"
            if not local:
                raise QuarryError(
                    f"the transcription service failed ({service_error}) and the local "
                    "model is not installed (pip install 'quarry-kb[whisper]')"
                ) from e
    if backend == "service":

        def again(language):
            return _remote(payload, speech, language)
    else:
        audio = _samples(audio_path)

        def again(language):
            return _recognise(audio, speech, language)

        text, info = again(None)
    forced = ""
    prob = float(getattr(info, "language_probability", 0.0) or 0.0)
    lang = getattr(info, "language", "") or ""
    fallback = speech.fallback_language
    if text and fallback and lang != fallback and prob < speech.min_language_probability:
        text, info = again(fallback)
        forced = fallback
    duration = float(getattr(info, "duration", 0.0) or 0.0)
    speech_s = float(getattr(info, "duration_after_vad", duration) or 0.0)
    withheld = ""
    if text and speech.vad_filter and speech_s < speech.min_speech_seconds:
        withheld = (
            f"{speech_s:.1f} s of voice in the {duration:.0f} s clip, too little to trust "
            "over music; nothing transcribed"
        )
        text = ""
    out = Heard(text)
    out.language = forced or lang
    out.language_probability = prob
    out.duration = duration
    out.speech_seconds = speech_s
    served = speech.service_model or "service default"
    out.model = served if backend == "service" else speech.model
    out.backend = backend
    out.dropped_segments = int(getattr(info, "dropped", 0) or 0)
    out.service_error = service_error
    out.forced_language = forced
    out.withheld = withheld
    return out


def decode_check() -> str | None:
    """Why audio decoding would fail right now, or ``None`` if it works.

    Decodes a fraction of a second of generated silence through the same path a real
    transcription takes, without loading a speech model. It exists because this step
    broke silently once: faster-whisper passed PyAV an argument that PyAV 19 had
    removed, every transcription raised, and the adapters (which treat audio as
    best-effort) wrote captures with no transcript for weeks.
    """
    if not available():
        return "the [whisper] extra is not installed"
    import shutil

    if shutil.which("ffmpeg"):
        return None  # audio is decoded by ffmpeg and handed over as samples; PyAV is not used
    import os
    import tempfile
    import wave

    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"\x00\x00" * 3200)
        from faster_whisper.audio import decode_audio

        decode_audio(path, sampling_rate=16000)
    except Exception as e:  # noqa: BLE001 - report whatever broke
        return f"{type(e).__name__}: {e}"
    finally:
        os.unlink(path)
    return None
