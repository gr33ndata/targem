# Targem

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](https://github.com/the-shop/mitnc/blob/main/LICENSE)

Ask an AI to translate something into Egyptian Arabic and you'll usually get one of two results: 
- Formal Fus'ha (or MSA) that no one actually speaks, 
- Or an over-corrected street dialect with inconsistent spelling that reads like a caricature. 

The middle ground — the educated, natural spoken Arabic spoken by well educated Egyptians   — rarely survives the translation.

**Targem solves this by steering the model with examples, i.e. Few-shot learning (FSL).** 

Before each translation, it retrieves the most relevant sentence pairs from a curated bilingual corpus and feeds them to the model as few-shot demonstrations. The model learns your register from the examples, not just from instructions, which keeps the output consistent and grounded.

This README translated into Egyptian Arabic using Targem: [README_ARZ.md](README_ARZ.md)

## Why Targem Helps

A plain prompt like `Translate this to Egyptian Arabic` often gets you Arabic that is understandable but still drifts toward `MSA`.

Example input:

```text
The Dutch department store that sells everything — and somehow feels like home
```

Typical vanilla LLM output:

```text
المتجر الهولندي الذي يبيع كل شيء ويمنحك بطريقة ما شعور المنزل
```

Targem-style output:

```text
المحل الهولندي اللي بيبيع كل حاجة وبيحسسك إنك في بيتك
```

Why the second one is better:

- `اللي` instead of `الذي`
- `كل حاجة` instead of `كل شيء`
- `بيحسسك` instead of the stiffer `يمنحك شعور`
- overall rhythm sounds like educated spoken Egyptian, not cleaned-up formal Arabic

That difference is the whole point of `targem`: not just translating the meaning, but pulling the register toward the Egyptian Arabic you actually want.

## Installation

Targem uses [uv](https://docs.astral.sh/uv/) for everything: Python itself, dependencies, the lockfile, builds and the CLI install. You don't need pip, a virtualenv tool or a system Python; uv downloads the Python version pinned in `.python-version` (3.13) on first use.

Install the `targem` command with `uv` in editable mode from the repo root. That makes it available anywhere on your machine while still reflecting local code changes. The default install includes both Claude and OpenAI support.

```bash
# after cloning the repo
cd /path/to/targem
uv tool install --editable .
```

If `uv`'s bin directory is not already on your `PATH`, add it once:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

Useful maintenance commands:

```bash
# reinstall / refresh after dependency or metadata changes
uv tool install --editable --reinstall .

# remove the global command
uv tool uninstall targem
```

You can also run it without a global install from the repo root:

```bash
uv run targem "Life is a terminal disease."
```

Environment loading behavior:

- `targem` first respects existing environment variables
- then loads `~/.targem`
- provider defaults to `auto`
- `auto` prefers Claude if both providers are configured; otherwise it uses whichever provider key is present
- supported keys:
  - `ANTHROPIC_API_KEY`
  - `OPENAI_API_KEY`

## Usage

```bash
# translate a string
targem "Life is a terminal disease."

# translate a file
targem --in essay.txt

# pipe input
cat article.txt | targem

# write translation directly to a file
targem "Some text." --out translation.txt

# file-to-file translation
targem --in article.txt --out translation.txt

# show which corpus examples were used
targem "Some text." --show-examples

# print retrieved exemplars and full prompt
targem "Some text." --debug-prompt

# control how many examples to retrieve (default 5)
targem "Some text." --k 3

# let targem infer provider from your keys
targem "Some text."

# use OpenAI instead of Claude
targem "Some text." --provider openai

# override the model
targem "Some text." --provider openai --model gpt-4-turbo

# run provider/network/model diagnostics
targem --doctor --provider openai

# check whether Arabic text is Egyptian or MSA (see Dialect Detector below)
targem detect "انا عايز اروح البيت"

# list all commands
targem --help
```

Recommended setup: fill in the repo template file `.targem`, then copy it to your home directory as `~/.targem`.

```bash
cp .targem ~/.targem
```

Example `~/.targem`:

```env
ANTHROPIC_API_KEY=...   # for --provider claude or auto
OPENAI_API_KEY=...      # for --provider openai or auto
```

Resolution order:

1. existing environment variables
2. `~/.targem`

That keeps credentials out of the repo and makes `targem` work from any folder on the machine.

Supported keys:

```env
ANTHROPIC_API_KEY=...   # for --provider claude or auto
OPENAI_API_KEY=...      # for --provider openai or auto
```

## Dialect Detector: An Eval For LLM Translations

`targem detect` answers one question: **does this Arabic read as Egyptian, or as MSA / another dialect?** Use it to check the output of any LLM, Targem's own or someone else's, without a second LLM call.

It is a small statistical model, not an LLM: one character n-gram language model per class (4-grams with Laplace smoothing), following [URL-Based Web Page Classification Using N-Gram Language Models](https://tarekamr.com/static/pdf/URL_Classification_MSc_Dissertation_CCBYSA.pdf) (Tarek Amr, MSc dissertation, 2013). The signal sits in small, frequent words and prefixes such as `اللي`, `مش`, `بـ`, `عشان` vs `الذي`, `ليس`, `لكي`, which character n-grams pick up without any hand-written rules. A pre-trained model ships in `models/`, so there is nothing to download or train before using it.

```bash
# one verdict for the whole text
targem detect "المحل الهولندي اللي بيبيع كل حاجة وبيحسسك إنك في بيتك"
# egyptian  (egyptian probability 0.98)

targem detect "المتجر الهولندي الذي يبيع كل شيء ويمنحك بطريقة ما شعور المنزل"
# other  (egyptian probability 0.23)

# score each sentence, to find where a translation drifts into MSA
targem detect --sentences --in translation.txt

# JSON for scripts and LLM tools
targem detect --json "أنا مش فاهم الموضوع ده خالص"

# pipe a translation straight in
targem "Some text." | targem detect -
```

Classes are `egyptian` and `other` (MSA or any non-Egyptian dialect). `egyptian_probability` above `0.5` means Egyptian. `margin_nats_per_char` is the raw difference between the two models per character; the further from zero, the more confident.

### Using it as an eval

**As a pass/fail check.** `--min-prob` makes the command exit with status `1` when the text is not Egyptian enough, so it works in shell scripts, CI, or an eval harness:

```bash
targem "$(cat source.txt)" > out.txt
targem detect --in out.txt --min-prob 0.7 || echo "translation drifted away from Egyptian"
```

**From Python**, to score a batch of model outputs:

```python
from targem.dialect import detect_variety, get_detector

detect_variety("انا عايز اروح البيت")
# {'label': 'egyptian', 'egyptian_probability': 0.98, ...}

detector = get_detector()
outputs = ["...", "..."]  # translations from the model you are testing
share_egyptian = sum(detector.detect(t).label == "egyptian" for t in outputs) / len(outputs)

# per-sentence breakdown
for sentence, result in detector.detect_sentences(outputs[0]):
    print(result.label, round(result.egyptian_probability, 2), sentence)
```

**As a tool an LLM can call.** Give the model a tool that runs the detector on its draft, and tell it to revise when the verdict is `other`. With the Anthropic SDK, the tool definition can be as small as:

```python
tool = {
    "name": "check_egyptian_arabic",
    "description": "Check whether Arabic text reads as Egyptian Arabic or as MSA/another dialect. "
                   "Returns a label, an Egyptian probability, and per-sentence scores.",
    "input_schema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
}

def run_tool(text: str) -> dict:
    detector = get_detector()
    result = detector.detect(text).as_dict()
    result["sentences"] = [{"text": s, **r.as_dict()} for s, r in detector.detect_sentences(text)]
    return result
```

Any agent that can run shell commands can also simply call `targem detect --json --sentences`.

**Limits.** Very short texts with no dialect markers (`مساء الخير`, a sentence that is mostly names or numbers) are genuinely ambiguous and can go either way; read their probability, not just the label. The detector checks the variety, not the translation quality: fluent but wrong Egyptian still scores as Egyptian.

### How good is it?

`targem dialect eval` scores the bundled model on held-out data. Current results (accuracy):

- El-Haj et al. dialect sentences (Egyptian vs Gulf, Levantine, North African, MSA): **0.952**
- Miscovery facts, Egyptian vs MSA, on topics unseen in training: **0.908** (some rows labelled MSA are actually written in Egyptian, so part of the error is label noise)
- amany99 Egyptian vs MSA sentence pairs: **0.929**
- Egyptian side of Targem's own corpus: **35 of 39** recognised as Egyptian; the four misses are short sentences with no dialect markers

`targem dialect eval --baseline` adds a scikit-learn character n-gram Naive Bayes for comparison; the n-gram language model beats it on every set.

### Retraining after adding examples

You never need to train to use the detector. Retrain only when you want to teach it more:

1. Add your own examples to `corpus/Targem.dialect.csv`, one per line, with the columns `text,label` and the label `egyptian` or `other`. To use a separate file, pass it with `--extra my_examples.csv`.
2. Retrain:

   ```bash
   targem dialect train            # saves to ~/.cache/targem/dialect/, used instead of the bundled model
   targem dialect eval             # check it got better, not worse
   targem dialect reset            # optional: delete your local model and go back to the bundled one
   ```

   The first retrain downloads the public training data (a few MB) into `~/.cache/targem/dialect/raw/`. `targem dialect fetch` does only that step.
3. If you maintain the repo and want everyone to get the new model, retrain with `targem dialect train --bundled` to overwrite `models/dialect.json.gz`, run `targem dialect eval`, and commit the model together with the examples. Options: `--order` (n-gram length, default 4) and `--gamma` (smoothing, default 0.1).

Training data (downloaded, not stored in the repo; see `models/README.md` for credits):

- [drelhaj/Arabic-Dialects](https://huggingface.co/datasets/drelhaj/Arabic-Dialects), CC BY 4.0
- [miscovery/General_Facts_in_English_Arabic_Egyptian_Arabic](https://huggingface.co/datasets/miscovery/General_Facts_in_English_Arabic_Egyptian_Arabic), MIT
- [amany99/arabic-dialect-to-msa](https://huggingface.co/datasets/amany99/arabic-dialect-to-msa), Apache 2.0

## Layout

- `corpus/` — committed bilingual corpus assets, plus `Targem.dialect.csv` for extra dialect-detector examples
- `models/` — the pre-trained dialect detector and its data credits
- `src/targem/` — package code
- `tests/` — automated tests
- `pyproject.toml` — package metadata

## Development Notes

Everything goes through uv:

```bash
uv sync                    # create .venv with the pinned Python, runtime and dev dependencies (from uv.lock)
uv run pytest -q           # run the tests
uv run targem "Some text." # run the working tree without the global install
uv add <package>           # add a runtime dependency (updates pyproject.toml and uv.lock)
uv add --dev <package>     # add a development dependency
uv lock --upgrade          # refresh locked versions
uv build                   # build sdist and wheel with the uv build backend
```

- Dev tools live in the `dev` dependency group in `pyproject.toml`, which `uv sync` installs by default.
- Commit `uv.lock` and `.python-version` together with dependency changes.
- The editable install points at this working tree, so changes under `src/targem/` are reflected the next time you run `targem`.
- If you change dependencies, entry points, or package metadata in `pyproject.toml`, run `uv tool install --editable --reinstall .` again.
- Don't use `pip install` here; uv keeps the environment in sync with the lockfile.

## Doctor

Use `--doctor` when you want diagnostics without mixing them into translation workflows.

Checks include:

- provider selected
- key present
- package installed
- DNS works
- HTTPS connection works
- model call works

Example:

```bash
targem --doctor --provider openai
```

## License

Targem is licensed under the [MIT + NO CLAUDE License (`MITNC-1.0`)](https://github.com/the-shop/mitnc), SPDX `LicenseRef-MITNC-1.0`. See [`LICENSE`](LICENSE).

In short, everyone can use, modify, redistribute and sell Targem under MIT-style terms, except Anthropic, PBC and its affiliates, crawlers, training and evaluation pipelines, products and models, which get no rights to it. Using Targem with whatever model provider you choose (including the Claude API) for your own purposes is fine (see section 2(c) of the license).

`MITNC-1.0` is source-available, not OSI open source, because it excludes a named organisation.

The dialect detector's bundled model is derived from third-party datasets under CC BY 4.0, MIT and Apache 2.0. Their notices and credits are kept in [`models/README.md`](models/README.md) and still apply.

