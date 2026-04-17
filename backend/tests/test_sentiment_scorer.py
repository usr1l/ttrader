"""Scorer tests — HuggingFace `transformers.pipeline` is monkeypatched so
no model downloads happen in CI. We validate:

1. Source-kind routing selects the right model id.
2. Label space normalization handles LABEL_0/1/2 and literal strings.
3. Polarity is P(pos) - P(neg).
4. Confidence is the argmax probability.
5. Empty text returns a neutral score without calling the pipeline.
6. Factory returns a singleton.
"""
from __future__ import annotations

from typing import Any

import pytest

from app.models.schemas import SentimentScore
from app import config as cfg
from app.sentiment import factory
from app.sentiment.scorer import LocalSentimentScorer


class _FakePipeline:
    """Mimic transformers sentiment-analysis pipeline with top_k=None output shape.

    top_k=None returns list-of-lists: `[ [ {label,score}, ... ] ]` per input.
    """

    def __init__(self, output: list[dict[str, Any]]):
        self._output = output
        self.calls: list[str] = []

    def __call__(self, text: str, **kwargs) -> list[list[dict[str, Any]]]:
        self.calls.append(text)
        return [list(self._output)]


@pytest.fixture
def _social_pipe():
    return _FakePipeline(
        [
            {"label": "LABEL_0", "score": 0.05},  # negative
            {"label": "LABEL_1", "score": 0.15},  # neutral
            {"label": "LABEL_2", "score": 0.80},  # positive
        ]
    )


@pytest.fixture
def _news_pipe_negative():
    return _FakePipeline(
        [
            {"label": "positive", "score": 0.10},
            {"label": "neutral", "score": 0.15},
            {"label": "negative", "score": 0.75},
        ]
    )


def _install(monkeypatch, social: _FakePipeline, news: _FakePipeline):
    """Pre-populate the scorer's pipeline cache so no HF loading happens."""
    s = LocalSentimentScorer()
    s._pipelines = {"social": social, "news": news}  # type: ignore[assignment]
    return s


def test_social_positive_labels_normalize(monkeypatch, _social_pipe, _news_pipe_negative) -> None:
    s = _install(monkeypatch, _social_pipe, _news_pipe_negative)
    out = s.score("$TSLA to the moon!", "social")
    assert isinstance(out, SentimentScore)
    assert out.label == "positive"
    assert pytest.approx(out.confidence, rel=1e-5) == 0.80
    assert pytest.approx(out.polarity, rel=1e-5) == 0.80 - 0.05
    assert out.source_kind == "social"
    assert out.model.endswith("roberta-base-sentiment-latest")
    assert set(out.probabilities) == {"positive", "neutral", "negative"}
    assert pytest.approx(sum(out.probabilities.values()), abs=1e-6) == 1.0


def test_news_negative_labels_native(monkeypatch, _social_pipe, _news_pipe_negative) -> None:
    s = _install(monkeypatch, _social_pipe, _news_pipe_negative)
    out = s.score("Fed hikes rates by 75 bps, markets tumble", "news")
    assert out.label == "negative"
    assert pytest.approx(out.confidence, rel=1e-5) == 0.75
    assert pytest.approx(out.polarity, rel=1e-5) == 0.10 - 0.75
    assert out.source_kind == "news"
    assert out.model.endswith("finbert")


def test_empty_text_is_neutral_no_pipeline_call(monkeypatch, _social_pipe, _news_pipe_negative) -> None:
    s = _install(monkeypatch, _social_pipe, _news_pipe_negative)
    out = s.score("   ", "social")
    assert out.label == "neutral"
    assert out.polarity == 0.0
    assert out.confidence == 0.0
    # Pipeline must NOT have been called
    assert _social_pipe.calls == []


def test_source_kind_selects_right_pipeline(monkeypatch, _social_pipe, _news_pipe_negative) -> None:
    s = _install(monkeypatch, _social_pipe, _news_pipe_negative)
    s.score("anything", "social")
    s.score("anything", "news")
    assert _social_pipe.calls == ["anything"]
    assert _news_pipe_negative.calls == ["anything"]


def test_unknown_source_kind_raises(monkeypatch, _social_pipe, _news_pipe_negative) -> None:
    s = _install(monkeypatch, _social_pipe, _news_pipe_negative)
    with pytest.raises(ValueError):
        s.score("hi", "twitter")  # type: ignore[arg-type]


def test_factory_singleton() -> None:
    factory.reset_sentiment_scorer()
    a = factory.get_sentiment_scorer()
    b = factory.get_sentiment_scorer()
    assert a is b


def test_pipeline_loader_passes_huggingface_token(monkeypatch) -> None:
    captured: dict[str, Any] = {}

    def _fake_pipeline(*args, **kwargs):
        captured["kwargs"] = kwargs
        return _FakePipeline(
            [
                {"label": "LABEL_0", "score": 0.1},
                {"label": "LABEL_1", "score": 0.2},
                {"label": "LABEL_2", "score": 0.7},
            ]
        )

    monkeypatch.setenv("HUGGINGFACE_API_TOKEN", "hf-test-token")
    cfg.get_settings.cache_clear()
    import transformers
    import transformers.pipelines

    monkeypatch.setattr(transformers, "pipeline", _fake_pipeline)
    monkeypatch.setattr(transformers.pipelines, "pipeline", _fake_pipeline)

    try:
        s = LocalSentimentScorer()
        s._get_pipeline("social")

        assert captured["kwargs"]["token"] == "hf-test-token"
    finally:
        cfg.get_settings.cache_clear()


def test_pipeline_output_can_be_tiebroken_positive_over_negative() -> None:
    # positive == negative — tiebreak must be deterministic (positive first)
    s = LocalSentimentScorer()
    s._pipelines = {  # type: ignore[assignment]
        "social": _FakePipeline(
            [
                {"label": "LABEL_0", "score": 0.4},
                {"label": "LABEL_1", "score": 0.2},
                {"label": "LABEL_2", "score": 0.4},
            ]
        ),
        "news": _FakePipeline([]),
    }
    out = s.score("ambiguous", "social")
    assert out.label == "positive"
