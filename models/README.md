# Models

## `dialect.json.gz`

The pre-trained Egyptian-vs-other dialect detector used by `targem detect`. It is a gzipped JSON file of character 4-gram counts for two classes (`egyptian`, `other`), trained with `targem dialect train --bundled` (order 4, Laplace smoothing gamma 0.1). Method: Tarek Amr, [URL-Based Web Page Classification Using N-Gram Language Models](https://tarekamr.com/static/pdf/URL_Classification_MSc_Dissertation_CCBYSA.pdf), MSc dissertation, 2013.

The counts are derived from these datasets. Their text is not stored in this repository.

- **Arabic Dialects Dataset**: [drelhaj/Arabic-Dialects](https://huggingface.co/datasets/drelhaj/Arabic-Dialects), licensed CC BY 4.0. El-Haj M., Rayson P., Aboelezz M. (2018). *Arabic Dialect Identification in the Context of Bivalency and Code-Switching.* LREC 2018, pp. 3622–3627. Labels mapped: `EGY` → `egyptian`; `GLF`, `LAV`, `NOR`, `MSA` → `other`.
- **World Facts in English, Arabic & Egyptian Arabic v1.0**: [miscovery/General_Facts_in_English_Arabic_Egyptian_Arabic](https://huggingface.co/datasets/miscovery/General_Facts_in_English_Arabic_Egyptian_Arabic), MIT License, by Miscovery. Labels mapped: `ar_eg` → `egyptian`; `ar` → `other`; English rows unused.
- **arabic-dialect-to-msa**: [amany99/arabic-dialect-to-msa](https://huggingface.co/datasets/amany99/arabic-dialect-to-msa), Apache License 2.0. Labels mapped: `dialect` column → `egyptian`; `msa` column → `other`.

Plus any rows in `corpus/Targem.dialect.csv`.
