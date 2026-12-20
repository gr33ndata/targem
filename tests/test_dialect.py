import gzip
import json

from click.testing import CliRunner

from targem import dialect
from targem.cli import cli
from targem.dialect import EGYPTIAN, OTHER, DialectDetector, normalize

EGY = [
    "انا مش فاهم الموضوع ده خالص",
    "هو بيقول كده عشان عايز يروح البيت",
    "الحاجة اللي اشتريتها امبارح كانت حلوة قوي",
    "احنا لسه مستنيين الرد بتاعهم",
]
MSA = [
    "إنني لا أفهم هذا الموضوع على الإطلاق",
    "يقول ذلك لأنه يريد الذهاب إلى المنزل",
    "الشيء الذي اشتريته بالأمس كان جميلا جدا",
    "ما زلنا ننتظر ردهم حتى الآن",
]


def small_detector():
    return DialectDetector(order=3, gamma=0.1).fit(EGY + MSA, [EGYPTIAN] * len(EGY) + [OTHER] * len(MSA))


def test_normalize_strips_diacritics_latin_and_stretching():
    assert normalize("جداااااا") == "جداا"
    assert normalize("مُحَمَّد hello 123") == "محمد"
    assert normalize("أحمد إبراهيم") == "احمد ابراهيم"


def test_detector_separates_egyptian_from_msa():
    det = small_detector()
    assert det.detect("مش عارف هو بيعمل ايه").label == EGYPTIAN
    assert det.detect("لا أعرف ماذا يفعل الآن").label == OTHER


def test_empty_or_non_arabic_text_is_not_egyptian():
    det = small_detector()
    result = det.detect("hello world 123")
    assert result.label == OTHER
    assert result.egyptian_probability == 0.0


def test_detect_sentences_scores_each_sentence():
    det = small_detector()
    parts = det.detect_sentences("انا مش فاهم ده خالص. لا أعرف ماذا يفعل الآن.")
    assert [r.label for _, r in parts] == [EGYPTIAN, OTHER]


def test_save_and_load_round_trip_is_plain_json(tmp_path):
    det = small_detector()
    path = tmp_path / "m.json.gz"
    det.save(path)
    payload = json.loads(gzip.open(path).read().decode("utf-8"))
    assert payload["order"] == 3
    loaded = DialectDetector.load(path)
    text = "هو بيقول كده عشان"
    assert loaded.detect(text).as_dict() == det.detect(text).as_dict()


def test_bundled_model_ships_with_repo_and_recognises_clear_cases():
    assert dialect.BUNDLED_MODEL.exists()
    det = DialectDetector.load(dialect.BUNDLED_MODEL)
    assert det.detect("المحل الهولندي اللي بيبيع كل حاجة وبيحسسك إنك في بيتك").label == EGYPTIAN
    assert det.detect("المتجر الهولندي الذي يبيع كل شيء ويمنحك بطريقة ما شعور المنزل").label == OTHER


def test_extra_examples_require_valid_labels(tmp_path):
    good = tmp_path / "good.csv"
    good.write_text("text,label\nانا عايز اروح,egyptian\nأريد الذهاب,other\n", encoding="utf-8")
    assert [e.label for e in dialect.load_extra_examples([good])] == [EGYPTIAN, OTHER]
    bad = tmp_path / "bad.csv"
    bad.write_text("text,label\nانا عايز اروح,levantine\n", encoding="utf-8")
    try:
        dialect.load_extra_examples([bad])
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def test_detect_cli_json_and_min_prob(monkeypatch, tmp_path):
    monkeypatch.setattr(dialect, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(dialect, "_LOADED", {})
    monkeypatch.setattr(dialect, "model_path", lambda cache_dir=None: dialect.BUNDLED_MODEL)
    runner = CliRunner()
    result = runner.invoke(cli, ["detect", "--json", "انا مش فاهم الموضوع ده خالص"])
    assert result.exit_code == 0
    assert json.loads(result.output)["label"] == EGYPTIAN
    result = runner.invoke(cli, ["detect", "--min-prob", "0.5", "إنني لا أفهم هذا الموضوع على الإطلاق"])
    assert result.exit_code == 1


def test_bare_text_still_routes_to_translate(monkeypatch):
    calls = {}

    def fake_translate(source, **kwargs):
        calls["source"] = source
        return "ترجمة", []

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr("targem.cli.translate", fake_translate)
    result = CliRunner().invoke(cli, ["Hello there"])
    assert result.exit_code == 0
    assert calls["source"] == "Hello there"
