"""Speech provider and benchmark tests.

The benchmark file holds SIMULATED transcripts, not recorded speech. These tests check the
structure of the benchmark and the provider rules. They do not assert a speech accuracy figure.
"""

import json
from pathlib import Path

import pytest

from app.speech import SpeechError, Transcript, available_providers, get_provider
from app.speech.benchmark import main, normalise, run_benchmark, score_case, word_error_rate

ROOT = Path(__file__).resolve().parent.parent
CASES_FILE = ROOT / "benchmarks" / "speech_cases.json"
KNOWN = ["milk", "bread", "cool drink", "eggs", "sugar", "rice", "oil", "biscuits", "curd"]


# --- providers -------------------------------------------------------------

def test_browser_provider_returns_cleaned_text():
    provider = get_provider("browser")
    result = provider.transcribe(text="  milk   1 litre  add ", language="en")
    assert isinstance(result, Transcript)
    assert result.text == "milk 1 litre add"
    assert result.provider == "browser"
    assert result.confidence is None  # browser gives no confidence; none is invented


def test_browser_provider_rejects_empty_text():
    with pytest.raises(SpeechError):
        get_provider("browser").transcribe(text="   ")


def test_browser_provider_rejects_audio_bytes():
    with pytest.raises(SpeechError):
        get_provider("browser").transcribe(audio=b"RIFF....")


def test_browser_provider_rejects_long_text():
    with pytest.raises(SpeechError):
        get_provider("browser").transcribe(text="milk " * 200)


def test_browser_provider_rejects_unsupported_language():
    with pytest.raises(SpeechError):
        get_provider("browser").transcribe(text="milk", language="fr")


def test_server_provider_is_unavailable_and_says_why():
    provider = get_provider("server")
    with pytest.raises(SpeechError, match="not installed"):
        provider.transcribe(text="milk")


def test_unknown_provider_is_refused():
    with pytest.raises(SpeechError):
        get_provider("cloud-magic")


def test_default_provider_comes_from_environment(monkeypatch):
    monkeypatch.setenv("SPEECH_PROVIDER", "server")
    with pytest.raises(SpeechError):
        get_provider().transcribe(text="milk")
    monkeypatch.delenv("SPEECH_PROVIDER")
    assert get_provider().name == "browser"


def test_available_providers_never_claims_offline_speech_is_ready():
    listing = {p["name"]: p for p in available_providers()}
    assert listing["browser"]["available"] is True
    assert listing["server"]["available"] is False


# --- text normalising and error rates -------------------------------------

def test_normalise_strips_punctuation_and_case():
    assert normalise("Milk, 1 LITRE!") == "milk 1 litre"


def test_normalise_keeps_indic_script():
    assert normalise("दूध, 4 पैकेट!") == "दूध 4 पैकेट"


def test_word_error_rate_zero_for_identical():
    assert word_error_rate("milk 1 litre add", "milk 1 litre add") == 0.0


def test_word_error_rate_counts_substitution():
    assert word_error_rate("milk 1 litre", "melk 1 litre") == pytest.approx(1 / 3)


def test_word_error_rate_counts_insertion_and_deletion():
    assert word_error_rate("milk 1 litre", "milk litre") == pytest.approx(1 / 3)
    assert word_error_rate("milk", "milk 1 litre") == pytest.approx(2.0)


def test_word_error_rate_empty_reference():
    assert word_error_rate("", "") == 0.0
    assert word_error_rate("", "milk") == 1.0


# --- benchmark ------------------------------------------------------------

def test_score_case_checks_only_listed_fields():
    case = {"id": "t", "heard": "1 l milk add", "expected": {"intent": "add", "product": "milk"}}
    result = score_case(case, KNOWN)
    assert set(result.checked) == {"intent", "product"}
    assert result.ok


def test_score_case_reports_wrong_quantity_as_failure():
    case = {"id": "t", "heard": "1 l milk add", "expected": {"qty": 99.0}}
    result = score_case(case, KNOWN)
    assert not result.ok
    assert result.got["qty"] == 1.0


def test_run_benchmark_summary_shape_on_inline_cases():
    cases = [
        {"id": "a", "heard": "1 l milk add", "expected": {"intent": "add", "product": "milk"}},
        {"id": "b", "heard": "milk 12 sale", "expected": {"intent": "check"}},
    ]
    summary = run_benchmark(cases, KNOWN)
    assert summary["cases"] == 2
    assert summary["cases_passed"] + len(summary["failures"]) == 2
    assert summary["per_field"]["intent"]["checked"] == 2
    assert summary["per_field"]["qty"]["checked"] == 0
    assert summary["per_field"]["qty"]["accuracy"] is None


def test_run_benchmark_empty_cases():
    summary = run_benchmark([], KNOWN)
    assert summary["cases"] == 0
    assert summary["case_accuracy"] is None


def test_speech_cases_file_is_labelled_as_simulated():
    data = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    assert "NOT recorded speech" in data["note"]


def test_speech_cases_file_is_well_formed():
    data = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    ids = [case["id"] for case in data["cases"]]
    assert len(ids) == len(set(ids)), "case ids must be unique"
    for case in data["cases"]:
        assert case["heard"].strip(), case["id"]
        assert case["expected"], case["id"]
        assert set(case["expected"]) <= {"intent", "product", "qty", "unit"}, case["id"]


def test_benchmark_cli_runs_and_prints_json(capsys):
    assert main(["prog", str(CASES_FILE)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["cases"] == len(json.loads(CASES_FILE.read_text(encoding="utf-8"))["cases"])
    assert "failures" in out


def test_benchmark_cli_usage_error(capsys):
    assert main(["prog"]) == 2