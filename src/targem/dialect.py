"""Egyptian Arabic vs MSA / other-dialect detector.

A character n-gram language model per class, following the approach in
Tarek Amr, "A New Method for URL-Based Web Page Classification Using N-Gram
Language Models" (MSc dissertation, University of East Anglia, 2013):
https://tarekamr.com/static/pdf/URL_Classification_MSc_Dissertation_CCBYSA.pdf

Each class gets its own model of P(char | previous n-1 chars) with additive
(Laplace) smoothing. A text is assigned to the class whose model gives it the
highest likelihood. The most frequent short n-grams carry the variety signal
(Egyptian "اللي", "مش", "بـ", "عشان" vs MSA "الذي", "ليس", "لكي"), so no
feature engineering is needed.

Classes: ``egyptian`` and ``other`` (MSA or any non-Egyptian dialect).
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import math
import json
import re
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

EGYPTIAN = "egyptian"
OTHER = "other"
LABELS = (EGYPTIAN, OTHER)

DEFAULT_ORDER = 4
DEFAULT_GAMMA = 0.1
CACHE_DIR = Path.home() / ".cache" / "targem" / "dialect"
MODEL_FILE = "dialect.json.gz"
MODEL_FORMAT = 1
REPO_ROOT = Path(__file__).parent.parent.parent
# Pre-trained model shipped with the repo, so nobody has to train before using it.
BUNDLED_MODEL = REPO_ROOT / "models" / MODEL_FILE
# Your own labelled examples (columns: text,label with label egyptian or other).
EXTRA_EXAMPLES = REPO_ROOT / "corpus" / "Targem.dialect.csv"

HF = "https://huggingface.co/datasets"

# Openly licensed sources. Downloaded at train time, never committed to the repo.
SOURCES = {
    "elhaj": {
        "name": "drelhaj/Arabic-Dialects",
        "license": "CC BY 4.0",
        "citation": "El-Haj, Rayson & Aboelezz (2018), Arabic Dialect Identification in the "
        "Context of Bivalency and Code-Switching, LREC 2018",
        "files": {
            "train": f"{HF}/drelhaj/Arabic-Dialects/resolve/main/arabic_dialects_train.csv",
            "dev": f"{HF}/drelhaj/Arabic-Dialects/resolve/main/arabic_dialects_dev.csv",
            "test": f"{HF}/drelhaj/Arabic-Dialects/resolve/main/arabic_dialects_test.csv",
        },
    },
    "miscovery": {
        "name": "miscovery/General_Facts_in_English_Arabic_Egyptian_Arabic",
        "license": "MIT",
        "citation": "Miscovery, World Facts in English, Arabic & Egyptian Arabic v1.0",
        "files": {
            "all": f"{HF}/miscovery/General_Facts_in_English_Arabic_Egyptian_Arabic/resolve/main/train.csv",
        },
    },
    "amany99": {
        "name": "amany99/arabic-dialect-to-msa",
        "license": "Apache 2.0",
        "citation": "amany99, arabic-dialect-to-msa",
        "files": {
            "all": f"{HF}/amany99/arabic-dialect-to-msa/resolve/main/dataset.csv",
        },
    },
}

_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭ]")
_TATWEEL = "ـ"
_NON_ARABIC = re.compile(r"[^ء-ي٠-٩\s]")
_REPEATS = re.compile(r"(.)\1{2,}")
_SPACES = re.compile(r"\s+")
_ALEF = re.compile(r"[إأآٱ]")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!؟?\n،؛])\s+")


def normalize(text: str) -> str:
    """Keep Arabic letters only, unify alef forms, drop diacritics and stretched letters."""
    text = re.sub(r"https?://\S+|@\w+", " ", text)
    text = _DIACRITICS.sub("", text).replace(_TATWEEL, "")
    text = _ALEF.sub("ا", text)
    text = _NON_ARABIC.sub(" ", text)
    text = _REPEATS.sub(r"\1\1", text)
    return _SPACES.sub(" ", text).strip()


@dataclass
class CharNgramLM:
    """Character n-gram language model with Laplace smoothing."""

    order: int = DEFAULT_ORDER
    gamma: float = DEFAULT_GAMMA
    ngrams: Counter = field(default_factory=Counter)
    contexts: Counter = field(default_factory=Counter)
    vocab: set = field(default_factory=set)

    def _padded(self, text: str) -> str:
        return " " * (self.order - 1) + text + " "

    def fit(self, texts) -> "CharNgramLM":
        n = self.order
        for text in texts:
            text = self._padded(text)
            self.vocab.update(text)
            for i in range(len(text) - n + 1):
                gram = text[i : i + n]
                self.ngrams[gram] += 1
                self.contexts[gram[:-1]] += 1
        return self

    def log_likelihood(self, text: str, vocab_size: int | None = None) -> tuple[float, int]:
        """Return (total log probability, number of predicted characters)."""
        n = self.order
        v = vocab_size or len(self.vocab) or 1
        text = self._padded(text)
        total = 0.0
        count = 0
        g = self.gamma
        ngrams, contexts = self.ngrams, self.contexts
        for i in range(len(text) - n + 1):
            gram = text[i : i + n]
            total += math.log((ngrams.get(gram, 0) + g) / (contexts.get(gram[:-1], 0) + g * v))
            count += 1
        return total, count


@dataclass
class Detection:
    label: str
    margin: float  # nats per character, positive means more Egyptian
    egyptian_probability: float
    scores: dict

    def as_dict(self) -> dict:
        return {
            "label": self.label,
            "egyptian_probability": round(self.egyptian_probability, 4),
            "margin_nats_per_char": round(self.margin, 4),
            "scores": {k: round(v, 4) for k, v in self.scores.items()},
        }


class DialectDetector:
    """Two-class detector: Egyptian vs everything else (MSA or another dialect)."""

    def __init__(self, order: int = DEFAULT_ORDER, gamma: float = DEFAULT_GAMMA):
        self.order = order
        self.gamma = gamma
        self.models = {label: CharNgramLM(order=order, gamma=gamma) for label in LABELS}
        self.vocab_size = 1

    def fit(self, texts, labels) -> "DialectDetector":
        by_label = {label: [] for label in LABELS}
        for text, label in zip(texts, labels):
            if label not in by_label:
                raise ValueError(f"unknown label {label!r}; expected one of {LABELS}")
            clean = normalize(text)
            if clean:
                by_label[label].append(clean)
        for label, items in by_label.items():
            if not items:
                raise ValueError(f"no training text for label {label!r}")
            self.models[label].fit(items)
        self.vocab_size = len(set().union(*(m.vocab for m in self.models.values())))
        return self

    def detect(self, text: str) -> Detection:
        clean = normalize(text)
        if not clean:
            return Detection(label=OTHER, margin=0.0, egyptian_probability=0.0, scores={})
        scores = {}
        chars = 1
        for label, model in self.models.items():
            total, chars = model.log_likelihood(clean, self.vocab_size)
            scores[label] = total / chars
        margin = scores[EGYPTIAN] - scores[OTHER]
        # Per-character margin squashed to 0..1; 0.5 is the decision boundary.
        probability = 1.0 / (1.0 + math.exp(-max(min(margin * 10.0, 50.0), -50.0)))
        label = EGYPTIAN if margin > 0 else OTHER
        return Detection(label=label, margin=margin, egyptian_probability=probability, scores=scores)

    def detect_sentences(self, text: str) -> list[tuple[str, Detection]]:
        parts = [p.strip() for p in _SENTENCE_SPLIT.split(text) if normalize(p)]
        return [(p, self.detect(p)) for p in parts]

    def predict(self, texts) -> list[str]:
        return [self.detect(t).label for t in texts]

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "format": MODEL_FORMAT,
            "order": self.order,
            "gamma": self.gamma,
            "vocab_size": self.vocab_size,
            "models": {
                label: {"ngrams": dict(m.ngrams), "contexts": dict(m.contexts)}
                for label, m in self.models.items()
            },
        }
        # Plain JSON, sorted, so the file is safe to load and stable to commit.
        with gzip.GzipFile(path, "wb", mtime=0) as f:
            f.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))

    @classmethod
    def load(cls, path: Path) -> "DialectDetector":
        with gzip.open(path, "rb") as f:
            payload = json.loads(f.read().decode("utf-8"))
        if payload.get("format") != MODEL_FORMAT:
            raise ValueError("dialect model format changed; run `targem dialect train` again")
        det = cls(order=payload["order"], gamma=payload["gamma"])
        det.vocab_size = payload["vocab_size"]
        for label, data in payload["models"].items():
            det.models[label].ngrams = Counter(data["ngrams"])
            det.models[label].contexts = Counter(data["contexts"])
        return det


# ── Data ────────────────────────────────────────────────────────────────────


@dataclass
class Example:
    text: str
    label: str
    source: str
    split: str  # train or test


def _is_test(key: str, test_share: float = 0.2) -> bool:
    digest = hashlib.sha1(key.encode("utf-8")).digest()
    return digest[0] / 256.0 < test_share


def fetch_sources(cache_dir: Path = CACHE_DIR, force: bool = False, log=print) -> Path:
    """Download the source CSV files into the local cache."""
    raw = cache_dir / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    for key, source in SOURCES.items():
        for part, url in source["files"].items():
            target = raw / f"{key}-{part}.csv"
            if target.exists() and not force:
                log(f"cached  {source['name']} ({part})")
                continue
            log(f"fetch   {source['name']} ({part}) [{source['license']}]")
            with urllib.request.urlopen(url, timeout=120) as response:
                target.write_bytes(response.read())
    return raw


def _read_csv(path: Path):
    text = path.read_text(encoding="utf-8-sig")
    return csv.DictReader(io.StringIO(text))


def load_examples(cache_dir: Path = CACHE_DIR) -> list[Example]:
    """Turn the downloaded sources into labelled train/test examples."""
    raw = cache_dir / "raw"
    examples: list[Example] = []

    # El-Haj et al.: EGY vs GLF / LAV / NOR / MSA, with its own splits (dev folded into train).
    for part in ("train", "dev", "test"):
        path = raw / f"elhaj-{part}.csv"
        for row in _read_csv(path):
            text = (row.get("sentence") or "").strip()
            dialect = (row.get("dialect") or "").strip().upper()
            if not text or not dialect:
                continue
            label = EGYPTIAN if dialect == "EGY" else OTHER
            examples.append(Example(text, label, "elhaj", "test" if part == "test" else "train"))

    # Miscovery: the same facts in MSA (ar) and Egyptian (ar_eg). Split by sub-category,
    # so test topics are unseen in training and both versions of a fact stay together.
    for row in _read_csv(raw / "miscovery-all.csv"):
        language = (row.get("language") or "").strip()
        if language not in ("ar", "ar_eg"):
            continue
        label = EGYPTIAN if language == "ar_eg" else OTHER
        split = "test" if _is_test(f"misc|{row.get('category')}|{row.get('sub_category')}") else "train"
        for field_name in ("question", "answer"):
            text = (row.get(field_name) or "").strip()
            if text:
                examples.append(Example(text, label, "miscovery", split))

    # amany99: short Egyptian sentences paired with MSA rewrites.
    for i, row in enumerate(_read_csv(raw / "amany99-all.csv")):
        split = "test" if _is_test(f"amany|{i}") else "train"
        for column, label in (("dialect", EGYPTIAN), ("msa", OTHER)):
            text = (row.get(column) or "").strip()
            if text:
                examples.append(Example(text, label, "amany99", split))

    return examples


def load_extra_examples(paths) -> list[Example]:
    """Read your own labelled examples from CSV files with columns text,label."""
    examples = []
    for path in paths:
        path = Path(path)
        if not path.exists():
            continue
        for row in _read_csv(path):
            text = (row.get("text") or "").strip()
            label = (row.get("label") or "").strip().lower()
            if not text:
                continue
            if label not in LABELS:
                raise ValueError(f"{path}: label {label!r} must be one of {LABELS}")
            examples.append(Example(text, label, "extra", "train"))
    return examples


def train_from_cache(
    cache_dir: Path = CACHE_DIR,
    order: int = DEFAULT_ORDER,
    gamma: float = DEFAULT_GAMMA,
    extra=(EXTRA_EXAMPLES,),
    out: Path | None = None,
    log=print,
) -> DialectDetector:
    """Train on the downloaded sources plus your extra examples, then save the model.

    By default the model goes to the user cache, which then takes priority over the
    bundled model. Pass ``out=BUNDLED_MODEL`` to update the model shipped in the repo.
    """
    examples = [e for e in load_examples(cache_dir) if e.split == "train"]
    added = load_extra_examples(extra)
    examples += added
    log(f"train   {len(examples)} examples ({len(added)} extra), order={order}, gamma={gamma}")
    detector = DialectDetector(order=order, gamma=gamma).fit(
        [e.text for e in examples], [e.label for e in examples]
    )
    target = out or cache_dir / MODEL_FILE
    detector.save(target)
    _LOADED.clear()
    log(f"saved   {target}")
    return detector


_LOADED: dict[Path, DialectDetector] = {}


def model_path(cache_dir: Path = CACHE_DIR) -> Path:
    """Your retrained model if you made one, otherwise the model bundled with the repo."""
    user_model = cache_dir / MODEL_FILE
    return user_model if user_model.exists() else BUNDLED_MODEL


def get_detector(cache_dir: Path = CACHE_DIR, log=print) -> DialectDetector:
    """Load the detector (no training needed: the repo ships a pre-trained model)."""
    path = model_path(cache_dir)
    if path in _LOADED:
        return _LOADED[path]
    if not path.exists():
        raise FileNotFoundError(
            f"No dialect model at {path}. Run `targem dialect train` to build one."
        )
    detector = DialectDetector.load(path)
    _LOADED[path] = detector
    return detector


def detect_variety(text: str, cache_dir: Path = CACHE_DIR) -> dict:
    """Library entry point: is this Egyptian Arabic, or MSA / another dialect?"""
    return get_detector(cache_dir).detect(text).as_dict()


# ── Evaluation ──────────────────────────────────────────────────────────────


def confusion(gold: list[str], pred: list[str]) -> dict:
    table = {g: {p: 0 for p in LABELS} for g in LABELS}
    for g, p in zip(gold, pred):
        table[g][p] += 1
    return table


def metrics(gold: list[str], pred: list[str]) -> dict:
    total = len(gold) or 1
    accuracy = sum(g == p for g, p in zip(gold, pred)) / total
    tp = sum(g == p == EGYPTIAN for g, p in zip(gold, pred))
    fp = sum(g != EGYPTIAN and p == EGYPTIAN for g, p in zip(gold, pred))
    fn = sum(g == EGYPTIAN and p != EGYPTIAN for g, p in zip(gold, pred))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"n": len(gold), "accuracy": accuracy, "egyptian_precision": precision, "egyptian_recall": recall, "egyptian_f1": f1}
