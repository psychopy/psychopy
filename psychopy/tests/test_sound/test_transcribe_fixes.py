"""Headless regression tests for psychopy.sound.transcribe results and engines."""

import importlib.util
import json
import types
import numpy as np
import pytest

from psychopy.sound import transcribe as transcribe_mod
from psychopy.sound.audioclip import AudioClip
from psychopy.sound.exceptions import RecognizerLanguageNotSupportedError
from psychopy.sound.transcribe import (
    BaseTranscriber,
    GoogleCloudTranscriber,
    NULL_TRANSCRIPTION_RESULT,
    PocketSphinxTranscriber,
    TRANSCR_LANG_DEFAULT,
    TranscriptionResult,
    getActiveTranscriber,
    setupTranscriber,
)


def _make_clip():
    return AudioClip(np.zeros((1600, 1), dtype=np.float32), sampleRateHz=16000)


def test_transcription_result_preserves_flags_and_success():
    ok = TranscriptionResult(
        words=["hello", "world"],
        unknownValue=False,
        requestFailed=False,
        engine="whisper",
        language="en-US",
    )
    assert ok.unknownValue is False
    assert ok.requestFailed is False
    assert ok.success is True
    assert ok.error is False
    assert NULL_TRANSCRIPTION_RESULT.success is True
    assert NULL_TRANSCRIPTION_RESULT.error is False

    unknown = TranscriptionResult(
        words=[],
        unknownValue=True,
        requestFailed=False,
        engine="whisper",
        language="en-US",
    )
    assert unknown.unknownValue is True
    assert unknown.requestFailed is False
    assert unknown.success is False
    assert unknown.error is True

    failed = TranscriptionResult(
        words=[],
        unknownValue=False,
        requestFailed=True,
        engine="whisper",
        language="en-US",
    )
    assert failed.unknownValue is False
    assert failed.requestFailed is True
    assert failed.success is False
    assert failed.error is True


def test_transcription_result_repr_returns_string():
    res = TranscriptionResult(
        words=["hello"],
        unknownValue=False,
        requestFailed=False,
        engine="whisper",
        language="en-US",
    )
    rendered = repr(res)
    assert isinstance(rendered, str)
    assert "TranscriptionResult(" in rendered
    assert "words=['hello']" in rendered
    assert "unknownValue=False" in rendered
    assert "requestFailed=False" in rendered
    assert "engine=whisper" in rendered
    assert "language=en-US" in rendered


def test_transcription_result_response_data_none_dict_and_json_roundtrip():
    res = TranscriptionResult(
        words=["hello"],
        unknownValue=False,
        requestFailed=False,
        engine="whisper",
        language="en-US",
    )
    assert res.response is None
    assert res.responseData is None
    assert res.getSpeechInterval() == (None, None)

    direct = {"segments": {0: {"start": 0.2, "end": 0.9}}}
    res.response = direct
    assert res.responseData is direct
    assert res.getSpeechInterval() == (0.2, 0.9)

    payload = {"text": "hello", "ok": True, "count": 2, "items": ["a", "b"]}
    res.responseData = payload
    assert isinstance(res.response, str)
    assert json.loads(res.response) == payload
    assert res.responseData == payload

    res.responseData = None
    assert res.response is None
    assert res.responseData is None


def test_transcription_result_engine_sphinx_checks_find_spec(monkeypatch):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    with pytest.raises(ModuleNotFoundError):
        TranscriptionResult(
            words=["hi"],
            unknownValue=False,
            requestFailed=False,
            engine="sphinx",
            language="en-us",
        )

    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name: object() if name == "pocketsphinx" else None,
    )
    res = TranscriptionResult(
        words=["hi"],
        unknownValue=False,
        requestFailed=False,
        engine="sphinx",
        language="en-us",
    )
    assert res.engine == "sphinx"


def test_pocketsphinx_transcribe_validates_language_against_get_all_models(monkeypatch):
    class _FakeUnknownValueError(Exception):
        pass

    class _FakeRequestError(Exception):
        pass

    class _FakeAudioData:
        def __init__(self, frame_data, sample_rate, sample_width):
            self.frame_data = frame_data
            self.sample_rate = sample_rate
            self.sample_width = sample_width

    fake_sr = types.SimpleNamespace(
        AudioData=_FakeAudioData,
        UnknownValueError=_FakeUnknownValueError,
        RequestError=_FakeRequestError,
    )
    fake_ps = types.SimpleNamespace(get_model_path=lambda: "/fake/models")

    seen_calls = []

    class _FakeRecognizer:
        def recognize_sphinx(self, audio_data, **kwargs):
            seen_calls.append(kwargs)
            return "hello world"

    pt = object.__new__(PocketSphinxTranscriber)
    pt._recognizer = _FakeRecognizer()
    monkeypatch.setattr(pt, "_importBackends", lambda: (fake_sr, fake_ps), raising=False)
    monkeypatch.setattr(pt, "getAllModels", lambda: ["en-US", "fr-FR"])
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name: object() if name == "pocketsphinx" else None,
    )

    clip = _make_clip()
    result = pt.transcribe(clip, modelConfig={"language": "en-US"})
    assert result.words == ["hello", "world"]
    assert result.success is True
    assert result.engine == "sphinx"
    assert result.language == "en-us"
    assert seen_calls[-1]["language"] == "en-us"

    with pytest.raises(RecognizerLanguageNotSupportedError):
        pt.transcribe(clip, modelConfig={"language": "de-DE"})


def test_google_cloud_transcribe_defaults_model_config_and_language(monkeypatch):
    recorded_configs = []

    class _FakeRecognitionConfig:
        class AudioEncoding:
            LINEAR16 = 1

        def __init__(self, **kwargs):
            self.kwargs = kwargs
            recorded_configs.append(kwargs)

    class _FakeRecognitionAudio:
        def __init__(self, content):
            self.content = content

    class _FakeSpeechContext:
        def __init__(self, phrases):
            self.phrases = phrases

    fake_speech = types.SimpleNamespace(
        RecognitionConfig=_FakeRecognitionConfig,
        RecognitionAudio=_FakeRecognitionAudio,
        SpeechContext=_FakeSpeechContext,
    )

    class _FakeClient:
        def recognize(self, config, audio):
            alt = types.SimpleNamespace(transcript="hello world")
            item = types.SimpleNamespace(alternatives=[alt])
            return types.SimpleNamespace(results=[item])

    gt = object.__new__(GoogleCloudTranscriber)
    gt._googleCloudClient = _FakeClient()
    monkeypatch.setattr(gt, "_importSpeechModule", lambda: fake_speech, raising=False)

    clip = _make_clip()
    res_none = gt.transcribe(clip, modelConfig=None)
    assert res_none.words == ["hello world"]
    assert res_none.success is True
    assert res_none.language == TRANSCR_LANG_DEFAULT
    assert recorded_configs[-1]["language_code"] == TRANSCR_LANG_DEFAULT
    assert recorded_configs[-1]["model"] == "command_and_search"

    res_partial = gt.transcribe(clip, modelConfig={"model": "video"})
    assert res_partial.language == TRANSCR_LANG_DEFAULT
    assert recorded_configs[-1]["language_code"] == TRANSCR_LANG_DEFAULT
    assert recorded_configs[-1]["model"] == "video"


def test_setup_transcriber_dotted_path_and_invalid_engine_errors(monkeypatch):
    monkeypatch.setattr(transcribe_mod, "_activeTranscriber", None)

    setupTranscriber("psychopy.sound.transcribe.BaseTranscriber")
    assert isinstance(getActiveTranscriber(), BaseTranscriber)

    setupTranscriber("psychopy.sound.transcribe:BaseTranscriber")
    assert isinstance(getActiveTranscriber(), BaseTranscriber)

    for bad_engine in (
        "no_dot_engine",
        "nonexistent_module_xyz.FakeTranscriber",
        "psychopy.sound.transcribe.MissingTranscriber",
    ):
        with pytest.raises(KeyError):
            setupTranscriber(bad_engine)
