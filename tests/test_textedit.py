"""Editing a document's text and re-indexing it: POST /api/documents/{id}/text and /revert."""
import pytest

from .test_api import make_corpus, wait_for_jobs
from .test_parallel import import_tmx, tmx

NOISY = ("El traductor revisa RUIDOXYZ la terminología del cliente. La terminología técnica RUIDOXYZ debe ser "
         "coherente.\nUn buen traductor consulta el corpus RUIDOXYZ para elegir la terminología adecuada.")
CLEAN = NOISY.replace(" RUIDOXYZ", "")


def hits(client, cid, word):
    return client.get(f"/api/corpora/{cid}/concordance", params={"q": word}).json()["lines"]


def edit(client, doc_id, text):
    return client.post(f"/api/documents/{doc_id}/text", json={"text": text})


def finish(client, cid, res):
    assert res.status_code == 202, res.text
    job = next(j for j in wait_for_jobs(client, cid) if j["id"] == res.json()["job_id"])
    assert job["status"] == "done", job
    return job


@pytest.fixture()
def doc(client):
    cid = make_corpus(client, "es", "edit")
    r = client.post(f"/api/corpora/{cid}/documents", json={"title": "noisy", "text": NOISY})
    assert r.status_code == 201, r.text
    return cid, r.json()["id"]


def test_edit_removes_word_and_reindexes(client, doc):
    cid, doc_id = doc
    assert len(hits(client, cid, "RUIDOXYZ")) == 3
    finish(client, cid, edit(client, doc_id, CLEAN))
    assert hits(client, cid, "RUIDOXYZ") == []
    assert len(hits(client, cid, "terminología")) == 3
    got = client.get(f"/api/documents/{doc_id}").json()
    assert got["text"] == CLEAN and got["can_revert"] is True and "prev_text" not in got


def test_revert_restores_previous_text(client, doc):
    cid, doc_id = doc
    finish(client, cid, edit(client, doc_id, CLEAN))
    finish(client, cid, client.post(f"/api/documents/{doc_id}/revert"))
    assert len(hits(client, cid, "RUIDOXYZ")) == 3
    finish(client, cid, client.post(f"/api/documents/{doc_id}/revert"))      # and back again
    assert hits(client, cid, "RUIDOXYZ") == []
    assert client.get(f"/api/documents/{doc_id}").json()["text"] == CLEAN


def test_unchanged_text_is_a_noop(client, doc):
    _, doc_id = doc
    r = edit(client, doc_id, NOISY + "  \n")
    assert r.status_code == 200 and r.json() == {"job_id": None}
    assert client.get(f"/api/documents/{doc_id}").json()["can_revert"] is False


def test_refusals(client, doc):
    cid, doc_id = doc
    assert edit(client, doc_id, "corto").status_code == 400
    other = "Otro documento distinto con bastante texto para pasar el mínimo de longitud."
    assert client.post(f"/api/corpora/{cid}/documents", json={"title": "b", "text": other}).status_code == 201
    r = edit(client, doc_id, other)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "duplicate"
    assert edit(client, 999999, CLEAN).status_code == 404
    assert client.post(f"/api/documents/{doc_id}/revert").status_code == 404     # nothing to revert
    assert client.post("/api/documents/999999/revert").status_code == 404


def test_aligned_document_keeps_line_count(client):
    es, it = make_corpus(client, "es", "ES side"), make_corpus(client, "it", "IT side")
    pairs = [(f"Frase número {n} del texto alineado.", f"Frase numero {n} del testo allineato.") for n in range(4)]
    import_tmx(client, es, tmx(pairs), partner_corpus_id=it)
    assert wait_for_jobs(client, es)[0]["status"] == "done"
    d = client.get(f"/api/corpora/{es}/documents").json()[0]
    text = client.get(f"/api/documents/{d['id']}").json()["text"]
    finish(client, es, edit(client, d["id"], text.replace("número 2", "2")))
    lines = text.split("\n")
    r = edit(client, d["id"], "\n".join(lines[:-1]))
    assert r.status_code == 400 and r.json()["detail"]["code"] == "line_count"


def test_failed_reindex_changes_nothing(client, doc, monkeypatch):
    """The text is stored with its new tokens or not at all: a failed re-index leaves the document as it was."""
    from corpora import nlp

    cid, doc_id = doc

    def broken(*args, **kwargs):
        raise RuntimeError("model crashed")
    monkeypatch.setattr(nlp, "annotate", broken)
    r = edit(client, doc_id, CLEAN)
    assert r.status_code == 202
    job = next(j for j in wait_for_jobs(client, cid) if j["id"] == r.json()["job_id"])
    assert job["status"] == "error"
    got = client.get(f"/api/documents/{doc_id}").json()
    assert got["text"] == NOISY and got["can_revert"] is False
    monkeypatch.undo()
    assert len(hits(client, cid, "RUIDOXYZ")) == 3
    finish(client, cid, edit(client, doc_id, CLEAN))                  # the same save works once the model is back
    assert hits(client, cid, "RUIDOXYZ") == []


def test_edited_tmx_segment_drops_its_stale_markup(client):
    from .test_tmxexport import MARKED
    es, it = make_corpus(client, "es", "ES side"), make_corpus(client, "it", "IT side")
    import_tmx(client, es, MARKED, partner_corpus_id=it)
    assert wait_for_jobs(client, es)[0]["status"] == "done"
    d = next(x for x in client.get(f"/api/corpora/{es}/documents").json() if x["segmented"])
    text = client.get(f"/api/documents/{d['id']}").json()["text"]
    assert "Firme el contrato hoy." in text
    finish(client, es, edit(client, d["id"], text.replace("Firme el contrato hoy.", "Firme el acuerdo hoy.")))
    tmx_out = client.get(f"/api/corpora/{es}/export-tmx").text
    assert "acuerdo" in tmx_out and "contrato<" not in tmx_out and ">contrato" not in tmx_out
    assert '<ph x="1">{1}</ph>' in tmx_out                              # untouched segments keep their markup
