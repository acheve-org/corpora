"""Helpers shared by the test modules: sample texts and the usual project/corpus/document set-up over the API."""
import itertools
import time
import uuid

ES_TEXT = (
    "El traductor revisa la terminología del cliente. La terminología técnica debe ser coherente.\n"
    "Un buen traductor consulta el corpus para elegir la terminología adecuada.\n"
    "El cliente envía documentos técnicos y el traductor prepara un glosario."
)
IT_TEXT = (
    "Il traduttore consulta il corpus per scegliere la terminologia corretta. "
    "La terminologia tecnica deve essere coerente in tutti i documenti."
)
CONTRACT = "El contrato establece las obligaciones del arrendador y las garantías del inquilino durante el plazo."
MANUAL = "El manual describe el funcionamiento del motor y las instrucciones de mantenimiento del equipo."


def make_project(client, src="es", tgt="it", name=None) -> dict:
    """A new project `src` -> `tgt` (uniquely named: the database lives for the whole run): the POST response
    (`id`, `source_corpus_id`, `target_corpus_id`) plus `src_lang` and `tgt_lang`."""
    name = name or f"Project {uuid.uuid4().hex[:10]}"
    r = client.post("/api/projects", json={"name": name, "src_lang": src, "tgt_lang": tgt})
    assert r.status_code == 201, r.text
    return {**r.json(), "src_lang": src, "tgt_lang": tgt}


def make_corpus(client, lang="es", name="t", side="source") -> int:
    """One side of a new project `lang` -> other (other = the first of es/it that is not `lang`): its source corpus
    (in `lang`) or, with side="target", its target corpus (in other)."""
    other = next(code for code in ("es", "it") if code != lang)
    p = make_project(client, lang, other, name=f"{name} {uuid.uuid4().hex[:10]}")
    return p[f"{side}_corpus_id"]


def default_project(client) -> int:
    """Id of the shared `Test project` (es -> it), created on first use (the database lives for the whole run)."""
    for p in client.get("/api/projects").json():
        if p["name"] == "Test project":
            return p["id"]
    return make_project(client, name="Test project")["id"]


def add(client, cid, text, title="doc"):
    return client.post(f"/api/corpora/{cid}/documents", json={"title": title, "text": text})


def wait_for_jobs(client, cid, timeout=60):
    """Poll until every background job of the corpus has finished; returns the jobs."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        jobs = client.get(f"/api/corpora/{cid}/jobs").json()
        if jobs and all(j["status"] in ("done", "error") for j in jobs):
            return jobs
        time.sleep(0.05)
    raise AssertionError("jobs did not finish")


_project_seq = itertools.count(1)


def project(client, name=None):
    """A new es -> it project; names are unique per call because the test database is shared by the whole run."""
    return make_project(client, name=name or f"Client {next(_project_seq)}")["id"]


def doc(client, cid, text, **fields):
    r = client.post(f"/api/corpora/{cid}/documents", json={"title": fields.pop("title", "d"), "text": text, **fields})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def make_reference(client, lang="es"):
    r = client.post("/api/references", json={"lang": lang})
    assert r.status_code == 201, r.text
    return r.json()["id"]
