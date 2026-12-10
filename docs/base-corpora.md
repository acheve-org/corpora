# Base corpora

A base corpus is a general-language reference, one per language. It answers: is this word domain vocabulary or ordinary language?

- Kept apart from your projects: never a working side, never mixed into their concordances, frequencies or n-grams.
- Used by:
  - **Keyness**: default reference (another corpus can be chosen).
  - **Frequency, Collocations**: tick *compare with base corpus* to add *Base per M*.
  - **Related terms**: optionally *add the base corpus* to the training text.
  - **Terms & translations**: the *Domain* verdict compares each translation with the target language's base corpus ([termbase.md](termbase.md#the-panel)).

## Importing

*Languages* screen: choose the language, then its *Base corpus* section. The section lists the tools that use the base corpus; before one exists it shows the recipe's main rules with links to the Leipzig Corpora Collection and to this page; afterwards it lists the files the base corpus was built from (parts and words per file), with the rules folded under *How to build a good base corpus*. *Import even if the language looks wrong* (at the end of that section) skips the language check for those uploads. Input: sentence files (one sentence per line, or Leipzig `<id><TAB><sentence>`), split into documents of 5000 sentences.

| Route | Limit |
|---|---|
| Web upload | 25 MB per file |
| Command line | Streams from disk; any size |

```bash
uv run corpora-import-reference --lang es spa_news_2023_300K-sentences.txt --max-sentences 300000
# Docker
docker compose run --rm -v "$PWD/corpora:/in" corpora corpora-import-reference --lang es /in/spa_news_2023_300K-sentences.txt
```

- Corpora downloads nothing. Get a file and check its licence (Leipzig files: CC BY).
- 300k sentences (~7M words) take over 30 minutes to annotate with `sm`. Start with `--max-sentences 100000`.
- Sentences are shuffled: *Docs* columns are meaningless for base corpora.

## Recipe: a reliable base corpus

Aim: **general, large, clean, varied**.

**Files** (Leipzig Corpora Collection, <https://wortschatz.uni-leipzig.de>, CC BY; the list changes yearly):

| Language | Files |
|---|---|
| Spanish | `spa_news_<year>_*`, `spa_web_<year>_*`, `spa_wikipedia_<year>_*` |
| Italian | `ita_news_<year>_*`, `ita_web_<year>_*`, `ita_wikipedia_<year>_*` |

**Size and mix**: ~250k sentences per language (~5M words), e.g. 100k news + 100k web + 50k Wikipedia, capped with `--max-sentences`. Beyond 300k adds little and slows annotation.

**Rules**:

| Rule | Why |
|---|---|
| Match register to your work; mix news, web, Wikipedia. | News alone flags "formal" words as key terms in legal, technical, commercial texts. |
| One year or period per source. | Vocabulary drifts. |
| One file per source and type. | The 300K file contains the 100K file; both would count sentences twice. |
| Never add your own documents. | Shrinks the contrast keyness shows. |
| Use your target's language variety (European Spanish for Spain). | Regional words become key terms. |
| Credit the source (CC BY); use `lg` models (Docker default). | Same lemmatisation in base and corpora. |

**Sanity check**: run Keyness of a small neutral text (a general article) against the base. Expect few or no key terms; many means the base is too narrow or its register is off.
