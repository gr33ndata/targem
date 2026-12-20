# Changelog

## 2026-12-20 (license)

- Relicensed from MIT to the [MIT + NO CLAUDE License (`MITNC-1.0`)](https://github.com/the-shop/mitnc): MIT-style terms for everyone except Anthropic, PBC. SPDX `LicenseRef-MITNC-1.0` in `pyproject.toml` (PEP 639), license badge and License section in the README. Third-party dataset credits for the bundled dialect model stay in `models/README.md`.

## 2026-12-20 (tooling)

### Moved fully to uv

- Build backend switched from setuptools to `uv_build`.
- Dev tools (pytest, pytest-mock) moved from a pip-style `dev` extra to a `dev` dependency group, so `uv sync` installs them and `uv run pytest` just works.
- Pinned Python 3.13 in `.python-version`; uv downloads it, so no system or Conda Python is needed.
- README development notes now list the uv commands for syncing, testing, adding dependencies, locking and building.

## 2026-12-20

### Added an Egyptian-vs-MSA dialect detector, usable as an eval for LLM translations

- New `targem detect` command and `targem.dialect` module: checks whether Arabic text reads as Egyptian or as MSA / another dialect, for the whole text or per sentence (`--sentences`), with JSON output (`--json`) and a pass/fail exit code (`--min-prob`).
- The model is a character 4-gram language model per class with Laplace smoothing, following the method in Tarek Amr's MSc dissertation on n-gram language-model classification.
- A pre-trained model ships in `models/dialect.json.gz`, so the detector works without downloading or training anything.
- `targem dialect train | eval | fetch | reset` to retrain after adding examples to `corpus/Targem.dialect.csv`, score the model on held-out data, and go back to the bundled model. `eval --baseline` compares against a scikit-learn Naive Bayes.
- Trained on openly licensed data (CC BY 4.0, MIT, Apache 2.0), credited in `models/README.md`. The data itself is downloaded at train time and not stored in the repo.
- Fixed the CLI entry point: the `translate` command function shadowed the command group, so subcommands could not be registered. Bare `targem "text"` still translates as before, and `targem --help` now lists all commands.

Why this matters:

- Translation output can drift back into MSA while still looking fluent, and BLEU-style metrics don't catch it. The detector gives a cheap, fast check (about a millisecond per text once loaded) that a script, eval harness or the model itself can call.
- Held-out accuracy: 0.952 on El-Haj et al. dialect sentences, 0.908 on Miscovery facts with unseen topics, 0.929 on amany99 sentence pairs; ahead of the Naive Bayes baseline on every set.

## 2026-05-31

### Added glossary-aware prompt injection

- Introduced a separate glossary layer in `corpus/Targem.glossary.yaml` for preferred lexical choices such as `passport -> باسبور` and `calendar -> أجندة`.
- Added `src/targem/glossary.py` to load glossary entries and match only the relevant ones against the current English input.
- Kept glossary injection separate from few-shot retrieval so sentence examples continue to teach style, while glossary entries enforce lexical consistency.
- Added lightweight English morphology handling so entries can still match simple inflections such as `recommend`, `recommended`, `recommending`, and plurals like `books`.
- Wired the glossary into the CLI and debug prompt flow, including a `--glossary` option and visibility into matched entries during `--debug-prompt`.

Why this matters:

- Before this change, Targem had only sentence-level few-shot control. That helped with register, but it was weak at consistently preferring specific Egyptian lexical choices.
- After this change, Targem can inject only the vocabulary that matters for the current sentence, which improves consistency without wasting prompt space on irrelevant terms.

### Added conditional numeral hinting

- Updated prompt construction so if the English source contains digits, the prompt adds an explicit reminder to prefer Eastern Arabic numerals like `١٢٣`.
- Kept this conditional instead of global in the user block, so the prompt stays cleaner when numbers are not present.

Why this matters:

- The style policy already preferred Eastern Arabic numerals, but the model benefits from a stronger local reminder exactly when numeric fidelity matters.
- This reduces drift back to `123` in otherwise Egyptian output.

### Added Obsidian wikilink handling

- Updated prompt construction so when the input contains Obsidian wikilinks like `[[target|label]]`, the prompt adds a markup-preservation rule.
- The rule tells the model to preserve the wikilink syntax exactly, keep the `target` side unchanged, and translate only the `label`.
- For proper names in link labels, the rule tells the model to transliterate rather than translate.
- Added corpus examples for both a normal translated label and a proper-name label:
  - `[[theInternet|The Internet]] -> [[theInternet|الإنترنت]]`
  - `[[NaguibMahfouz|Naguib Mahfouz]] -> [[NaguibMahfouz|نجيب محفوظ]]`

Why this matters:

- Wikilinks are structured markup, not just text style. Few-shot examples alone are not reliable enough to preserve the syntax and semantics consistently.
- This keeps Obsidian links usable after translation instead of corrupting the `target` side or translating the wrong segment.

### Expanded corpus coverage

- Added new English -> Egyptian Arabic pairs covering:
  - short conversational phrases
  - explanatory and reflective sentences
  - Dutch politics/government examples
  - simple question forms
  - wikilink examples
- Avoided duplicate English entries where male/female Arabic variants would have reduced retrieval diversity.

Why this matters:

- The corpus now covers more of the register Targem is actually meant to translate, while preserving better few-shot variety.

