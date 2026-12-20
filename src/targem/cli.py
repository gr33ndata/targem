"""CLI entry point for Targem."""

import importlib.util
import os
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path

import json

import click

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

from targem.model import CLAUDE_DEFAULT, OPENAI_DEFAULT
from targem.translate import translate

DEFAULT_CORPUS = Path(__file__).parent.parent.parent / "corpus" / "Targem.corpus.yaml"
DEFAULT_GLOSSARY = Path(__file__).parent.parent.parent / "corpus" / "Targem.glossary.yaml"
USER_ENV_FILE = Path.home() / ".targem"
PROVIDER_PACKAGE = {"claude": "anthropic", "openai": "openai"}
PROVIDER_KEY = {"claude": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
PROVIDER_HOST = {"claude": "api.anthropic.com", "openai": "api.openai.com"}
PROVIDER_URL = {"claude": "https://api.anthropic.com/", "openai": "https://api.openai.com/"}
PROVIDER_DEFAULT_MODEL = {"claude": CLAUDE_DEFAULT, "openai": OPENAI_DEFAULT}


class DefaultCommandGroup(click.Group):
    """Click group that routes bare invocations to a default subcommand."""

    def __init__(self, *args, default_cmd_name: str, **kwargs):
        self.default_cmd_name = default_cmd_name
        super().__init__(*args, **kwargs)

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        if not args or (args[0] not in self.commands and args[0] not in ("--help", "-h")):
            args.insert(0, self.default_cmd_name)
        return super().parse_args(ctx, args)


def load_runtime_env() -> None:
    """Load user-level env file without overriding existing env vars."""
    if not load_dotenv:
        return

    user_env_path = Path.home() / ".targem"
    if user_env_path.is_file():
        load_dotenv(user_env_path, override=False)


def resolve_provider(provider: str) -> str:
    """Pick a provider explicitly or infer it from available environment keys."""
    load_runtime_env()

    if provider != "auto":
        return provider

    has_anthropic = bool(os.environ.get("ANTHROPIC_API_KEY"))
    has_openai = bool(os.environ.get("OPENAI_API_KEY"))

    if has_anthropic:
        return "claude"
    if has_openai:
        return "openai"

    raise click.UsageError(
        "No provider configured. Set ANTHROPIC_API_KEY for Claude or "
        "OPENAI_API_KEY for OpenAI, or pass --provider explicitly."
    )


def is_key_present(provider: str) -> bool:
    return bool(os.environ.get(PROVIDER_KEY[provider]))


def is_package_installed(provider: str) -> bool:
    return importlib.util.find_spec(PROVIDER_PACKAGE[provider]) is not None


def check_dns(host: str) -> tuple[bool, str]:
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        addresses = []
        for info in infos:
            address = info[4][0]
            if address not in addresses:
                addresses.append(address)
        if not addresses:
            return False, "no addresses returned"
        return True, ", ".join(addresses[:2])
    except OSError as e:
        return False, str(e)


def check_https(url: str, timeout: float = 5.0) -> tuple[bool, str]:
    request = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return True, f"HTTP {response.status}"
    except urllib.error.HTTPError as e:
        return True, f"HTTP {e.code}"
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", e)
        return False, str(reason)


def emit_check(label: str, ok: bool, detail: str) -> None:
    status = "ok" if ok else "fail"
    suffix = f" ({detail})" if detail else ""
    click.echo(f"{label}: {status}{suffix}", err=True)


def run_preflight_checks(provider: str, model: str | None = None) -> None:
    selected_model = model or PROVIDER_DEFAULT_MODEL[provider]
    click.echo("── Targem diagnostics ──", err=True)
    emit_check("provider selected", True, f"{provider} / {selected_model}")

    emit_check("key present", is_key_present(provider), "")

    package_name = PROVIDER_PACKAGE[provider]
    emit_check("package installed", is_package_installed(provider), package_name)

    host = PROVIDER_HOST[provider]
    dns_ok, dns_detail = check_dns(host)
    emit_check("DNS works", dns_ok, f"{host} -> {dns_detail}")

    url = PROVIDER_URL[provider]
    https_ok, https_detail = check_https(url)
    emit_check("HTTPS connection works", https_ok, f"{url} -> {https_detail}")


def emit_model_call_result(provider: str, model: str | None, ok: bool, detail: str) -> None:
    selected_model = model or PROVIDER_DEFAULT_MODEL[provider]
    emit_check("model call works", ok, f"{selected_model} / {detail}")


@click.group(cls=DefaultCommandGroup, default_cmd_name="translate")
def cli() -> None:
    """Targem command line interface."""


@cli.command(name="translate")
@click.argument("text", required=False)
@click.option("--in", "--file", "-f", "input_file", type=click.Path(exists=True, path_type=Path), help="Read input text from a file.")
@click.option("--corpus", type=click.Path(exists=True, path_type=Path), default=None, help="Path to corpus YAML. Defaults to bundled corpus.")
@click.option("--glossary", type=click.Path(exists=True, path_type=Path), default=None, help="Path to glossary YAML. Defaults to bundled glossary.")
@click.option("--k", default=5, show_default=True, help="Number of exemplars to retrieve.")
@click.option(
    "--provider",
    default="auto",
    show_default=True,
    type=click.Choice(["auto", "claude", "openai"]),
    help="Model provider. 'auto' prefers Claude if both keys exist, otherwise uses whichever provider is configured.",
)
@click.option("--model", default=None, help="Model name override (e.g. gpt-4o, claude-opus-4-7).")
@click.option("--show-examples", is_flag=True, help="Print retrieved exemplars after translation.")
@click.option("--debug-prompt", is_flag=True, help="Print retrieved exemplars and full prompt before translating.")
@click.option("--doctor", is_flag=True, help="Run provider, package, network, and model-call diagnostics.")
@click.option(
    "--out",
    "--output",
    "-o",
    "output",
    type=click.Path(path_type=Path),
    default=None,
    help="Write the translation to a file instead of stdout.",
)
def translate_cmd(
    text: str | None,
    input_file: Path | None,
    corpus: Path | None,
    glossary: Path | None,
    k: int,
    provider: str,
    model: str | None,
    show_examples: bool,
    debug_prompt: bool,
    doctor: bool,
    output: Path | None,
) -> None:
    """Targem — translate English to educated spoken Egyptian Arabic."""
    load_runtime_env()
    resolved_provider = resolve_provider(provider)

    if doctor:
        run_preflight_checks(resolved_provider, model=model)
        try:
            translate(
                "hello",
                corpus_path=corpus or DEFAULT_CORPUS,
                glossary_path=glossary or DEFAULT_GLOSSARY,
                k=1,
                provider=resolved_provider,
                model=model,
            )
        except SystemExit as e:
            emit_model_call_result(resolved_provider, model, False, str(e).splitlines()[0])
            raise

        emit_model_call_result(resolved_provider, model, True, "request succeeded")
        return

    if input_file:
        source = input_file.read_text(encoding="utf-8").strip()
    elif text:
        source = text
    elif not sys.stdin.isatty():
        source = sys.stdin.read().strip()
    else:
        raise click.UsageError("Provide TEXT, --file, or pipe input via stdin.")

    corpus_path = corpus or DEFAULT_CORPUS
    glossary_path = glossary or DEFAULT_GLOSSARY

    if debug_prompt:
        from targem.corpus import load_corpus
        from targem.glossary import load_glossary, match_glossary
        from targem.prompt import build_messages
        from targem.retrieval import TFIDFRetriever
        pairs = load_corpus(corpus_path)
        retriever = TFIDFRetriever(pairs)
        exemplars = retriever.retrieve(source, k=k)
        glossary_entries = load_glossary(glossary_path) if glossary_path.exists() else []
        matched_glossary = match_glossary(source, glossary_entries)
        messages = build_messages(source, exemplars, glossary_entries=matched_glossary)
        click.echo("── Retrieved exemplars ──", err=True)
        for ex in exemplars:
            click.echo(f"  EN: {ex.english[:80]}", err=True)
            click.echo(f"  AR: {ex.egyptian_arabic[:80]}", err=True)
        if matched_glossary:
            click.echo("── Matched glossary ──", err=True)
            for entry in matched_glossary:
                click.echo(f"  {entry.source} -> {entry.target}", err=True)
        click.echo("── Prompt ──", err=True)
        click.echo(messages[0]["content"], err=True)
        click.echo("── Translation ──", err=True)

    translation, exemplars = translate(
        source,
        corpus_path=corpus_path,
        glossary_path=glossary_path,
        k=k,
        provider=resolved_provider,
        model=model,
    )

    if output:
        output.write_text(translation + "\n", encoding="utf-8")
    else:
        click.echo(translation)

    if show_examples and not debug_prompt:
        click.echo("\n── Retrieved exemplars ──", err=True)
        for ex in exemplars:
            click.echo(f"  EN: {ex.english[:80]}", err=True)
            click.echo(f"  AR: {ex.egyptian_arabic[:80]}", err=True)


def read_source(text: str | None, input_file: Path | None) -> str:
    if input_file:
        return input_file.read_text(encoding="utf-8").strip()
    if text and text != "-":
        return text
    if not sys.stdin.isatty():
        return sys.stdin.read().strip()
    raise click.UsageError("Provide TEXT, --file, or pipe input via stdin.")


@cli.command(name="detect")
@click.argument("text", required=False)
@click.option("--in", "--file", "-f", "input_file", type=click.Path(exists=True, path_type=Path), help="Read text from a file.")
@click.option("--sentences", is_flag=True, help="Also score each sentence, to see which ones drift away from Egyptian.")
@click.option("--json", "as_json", is_flag=True, help="Print machine-readable JSON (for scripts, evals and LLM tools).")
@click.option("--min-prob", type=float, default=None, help="Exit with status 1 if the Egyptian probability is below this value.")
def detect_cmd(text: str | None, input_file: Path | None, sentences: bool, as_json: bool, min_prob: float | None) -> None:
    """Check whether Arabic text is Egyptian, or MSA / another dialect."""
    from targem.dialect import get_detector

    source = read_source(text, input_file)
    detector = get_detector(log=lambda m: click.echo(m, err=True))
    result = detector.detect(source).as_dict()
    if sentences:
        result["sentences"] = [
            {"text": part, **det.as_dict()} for part, det in detector.detect_sentences(source)
        ]

    if as_json:
        click.echo(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        click.echo(f"{result['label']}  (egyptian probability {result['egyptian_probability']:.2f})")
        for item in result.get("sentences", []):
            click.echo(f"  {item['label']:<9} {item['egyptian_probability']:.2f}  {item['text'][:80]}")

    if min_prob is not None and result["egyptian_probability"] < min_prob:
        sys.exit(1)


@cli.group(name="dialect")
def dialect_group() -> None:
    """Build and evaluate the Egyptian-vs-MSA dialect detector."""


@dialect_group.command(name="fetch")
@click.option("--force", is_flag=True, help="Download again even if cached.")
def dialect_fetch(force: bool) -> None:
    """Download the openly licensed training data into ~/.cache/targem/dialect (only needed to retrain or evaluate)."""
    from targem.dialect import fetch_sources

    fetch_sources(force=force, log=lambda m: click.echo(m, err=True))


@dialect_group.command(name="train")
@click.option("--order", default=4, show_default=True, help="Character n-gram order.")
@click.option("--gamma", default=0.1, show_default=True, help="Laplace smoothing value.")
@click.option(
    "--extra",
    multiple=True,
    type=click.Path(exists=True, path_type=Path),
    help="Extra CSV of your own examples (columns text,label). corpus/Targem.dialect.csv is always included.",
)
@click.option("--bundled", is_flag=True, help="Overwrite the model shipped in the repo (models/) instead of your local cache.")
def dialect_train(order: int, gamma: float, extra: tuple[Path, ...], bundled: bool) -> None:
    """Retrain the detector, e.g. after adding examples to corpus/Targem.dialect.csv."""
    from targem.dialect import BUNDLED_MODEL, EXTRA_EXAMPLES, fetch_sources, train_from_cache

    log = lambda m: click.echo(m, err=True)
    fetch_sources(log=log)
    train_from_cache(
        order=order,
        gamma=gamma,
        extra=(EXTRA_EXAMPLES, *extra),
        out=BUNDLED_MODEL if bundled else None,
        log=log,
    )


@dialect_group.command(name="reset")
def dialect_reset() -> None:
    """Delete your locally retrained model and go back to the bundled one."""
    from targem.dialect import CACHE_DIR, MODEL_FILE

    path = CACHE_DIR / MODEL_FILE
    if path.exists():
        path.unlink()
        click.echo(f"removed {path}; using the bundled model again", err=True)
    else:
        click.echo("no local model; already using the bundled model", err=True)


@dialect_group.command(name="eval")
@click.option("--corpus", type=click.Path(exists=True, path_type=Path), default=None, help="Targem corpus whose Egyptian side should read as Egyptian.")
@click.option("--baseline", is_flag=True, help="Also score a scikit-learn character n-gram Naive Bayes baseline.")
@click.option("--json", "as_json", is_flag=True, help="Print results as JSON.")
def dialect_eval(corpus: Path | None, baseline: bool, as_json: bool) -> None:
    """Score the detector on held-out data from each source, and on Targem's own corpus."""
    from targem.corpus import load_corpus
    from targem.dialect import EGYPTIAN, get_detector, load_examples, metrics

    log = lambda m: click.echo(m, err=True)
    from targem.dialect import fetch_sources, model_path

    fetch_sources(log=log)
    detector = get_detector(log=log)
    log(f"model   {model_path()}")
    test = [e for e in load_examples() if e.split == "test"]
    sets = {src: [e for e in test if e.source == src] for src in sorted({e.source for e in test})}
    pairs = load_corpus(corpus or DEFAULT_CORPUS)

    def score(predict) -> dict:
        out = {}
        for src, items in sets.items():
            out[src] = metrics([e.label for e in items], predict([e.text for e in items]))
        corpus_pred = predict([p.egyptian_arabic for p in pairs])
        out["targem_corpus"] = metrics([EGYPTIAN] * len(pairs), corpus_pred)
        return out

    results = {"char_ngram_lm": score(detector.predict)}
    if baseline:
        from sklearn.feature_extraction.text import CountVectorizer
        from sklearn.naive_bayes import MultinomialNB
        from targem.dialect import normalize

        train = [e for e in load_examples() if e.split == "train"]
        vectorizer = CountVectorizer(analyzer="char_wb", ngram_range=(1, detector.order), preprocessor=normalize)
        nb = MultinomialNB(alpha=0.1).fit(vectorizer.fit_transform([e.text for e in train]), [e.label for e in train])
        results["sklearn_naive_bayes"] = score(lambda texts: list(nb.predict(vectorizer.transform(texts))))

    if as_json:
        click.echo(json.dumps(results, indent=2))
        return
    for model_name, by_source in results.items():
        click.echo(f"── {model_name} ──")
        for src, m in by_source.items():
            click.echo(
                f"  {src:<14} n={m['n']:<6} accuracy={m['accuracy']:.3f}  "
                f"egyptian P={m['egyptian_precision']:.3f} R={m['egyptian_recall']:.3f} F1={m['egyptian_f1']:.3f}"
            )
