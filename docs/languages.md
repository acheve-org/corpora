# Languages

**Settings** > **Languages** is a list and a panel, like *Projects*. The list names each language you work with (a new install has none) with its code and three status dots: **Model**, **OCR** and **Base corpus**. Each dot has its label beside it and a shape per state, so colour is never the only signal: a filled disc when it is installed (or the base corpus exists), a half disc while installing, a disc with a cross when an install failed, an empty ring when it is missing. *+ Add language* opens the catalog; the language you add becomes the chosen one. The first language is chosen when you open the screen.

The panel shows the chosen language: its name, its code, *Used by N corpora* (your own corpora, trashed ones included; the base corpus is not counted), *Edit* (model size, OCR code) and a *⋯* menu (*Language actions*) with *Remove*. While corpora use the language *Remove* is shown but unavailable, and a line under the header says why. Removing a language deletes its base corpus for good (the confirmation says so when there is one). Below come four sections:

- **Language model**: the spaCy model in use (name, version, size) with *Install*, *Change size* and *Uninstall* (uninstalling asks first and warns when corpora use the language). Models are downloaded from the official spaCy releases (or from `SPACY_WHEELS` offline) into `CORPORA_MODELS_DIR` (Docker: `/models`) while you keep working; a failed download leaves nothing half-installed.
- **OCR data**: whether the Tesseract program is present (it needs `--build-arg WITH_OCR=1` in Docker) and whether the data for the language is installed. *Install data* downloads `<code>.traineddata` from Tesseract's `tessdata_fast` set (or copies it from the folder in `TESSDATA_FILES`) into the same volume, so no root or `apt` is needed.
- **Base corpus**: create, fill and delete the language's general-language corpus ([base-corpora.md](base-corpora.md)). It says which tools use it, guides you to good sentence files while it is missing, and once built lists the files it was built from. *Import even if the language looks wrong* sits at the end of this section; it skips the language check for the files you upload to the base corpus ([importing.md](importing.md#checks-on-import)).
- **Lemma corrections**: the lemmas you corrected by hand (see [below](#lemma-corrections)): word form, part of speech (*Any* or one), lemma and the number of words it applies to, with *Remove*; and a line to add one.

Below 900 px the list shows first; choosing a language shows its panel in its place with a *Back* button, which returns to the list with focus on that language.

*Add language* offers spaCy's official pipelines (model size `lg` by default): Catalan, Croatian, Danish, Dutch, English, Finnish, French, German, Greek, Italian, Lithuanian, Macedonian, Norwegian Bokmål, Polish, Portuguese, Romanian, Slovenian, Spanish and Swedish. Languages written without spaces (Chinese, Japanese, Korean), Russian and Ukrainian are not offered yet.

## Rules

| Topic | Detail |
|---|---|
| Removing | Refused while any corpus of that language exists (the Trash counts). The model stays installed unless you tick *Also uninstall the model*. |
| Model size | Per language; empty = the default `SPACY_SIZE`. Changing it installs the new size. |
| Translations | Termbase entries, aligned texts and *Check text* need two languages. With more than two set up, you choose the language of the translation. |
| Backups | A backup with a corpus in a language you have not set up rejects only that corpus, naming the language. |
| Language check | Uses the stop words of the languages you set up, so it only helps with at least two ([importing.md](importing.md#checks-on-import)). |

## Lemma corrections

spaCy guesses some lemmas from their endings and sometimes gets them wrong (Spanish *petates* → *petat* instead of *petate*). A correction says which lemma a word form has. Add one under **Lemma corrections** in the language's panel, or with *Correct…* on a row of the **Frequency list**: the dialog lists the word forms behind that lemma (or that form), each with its count, so you can fix the one that is wrong.

| Topic | Detail |
|---|---|
| Reach | The whole language: every corpus in it, the base corpus and trashed corpora included, and everything annotated later (imports, *Re-annotate*, *Check text*, term look-ups). |
| Part of speech | *Any* (default) or one tag (e.g. `NOUN`). A correction for the word's own part of speech wins over one for *Any*. Use a tag for forms that are different words depending on use. |
| Matching | One word, compared without case (the form as it appears, lower-cased). Lemmas are stored lower-case. |
| Saving | Rewrites the stored words straight away; nothing is re-annotated. The message says how many words changed. Results already on screen refresh when the dialog closes. |
| Removing | The words get spaCy's lemma back (their sentences are run through the model again), or the lemma of an *Any* correction for the same form. |
| Model changes | Corrections survive *Change size* and *Re-annotate*: they apply after spaCy. |
| API | `GET`/`PUT`/`DELETE /api/languages/{code}/lemma-fixes` (`PUT` body `{form, upos, lemma}`; `DELETE ?form=&upos=`); `GET /api/corpora/{id}/lemma-forms?lemma=` or `?form=`. |
