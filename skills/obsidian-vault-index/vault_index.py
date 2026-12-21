#!/usr/bin/env python3
"""
vault_index.py - retrieval engine for the `obsidian-vault-index` skill.

Builds a persistent, incrementally-updated index of an Obsidian vault so that a
new paper can be compared against *all* existing (organized) notes for:
  - top-N most similar notes (similarity / relationship)
  - which folder a new note belongs in (neighbor-vote filing)

Similarity uses LOCAL SENTENCE EMBEDDINGS when `sentence-transformers` is
installed (default, multilingual so English + Chinese both work). If that
package isn't available it transparently falls back to a stdlib lexical
(keyword/tag overlap) scorer so the skill still works.

"Organized" corpus = every note EXCEPT those under the inbox folders
(default: `inbox`). Inbox notes are the new/unsorted ones you file.

Index lives in <vault>/.vault_index/  (index.json + vectors.npy).
Optional per-vault settings live in <vault>/.vault_index/config.json:
    {"inbox": ["inbox"],            folders of unsorted notes
     "include": [],                 only index notes under these folders ([] = all)
     "exclude": ["transcripts"],    raw material: never recommended
     "aggregate_markers": ["_all"], filename parts of concatenated files
     "copy_markers": ["(analysis)"]} filename parts of generated analysis notes
Build once; later runs only re-embed notes whose mtime/content changed.

Commands:
    python3 vault_index.py build    --vault V [--rebuild] [--model NAME] [--lexical]
    python3 vault_index.py search   --vault V (--file F | --query TXT) [--top 10]
    python3 vault_index.py concepts --vault V --queries "a|b|c" [--top 5]
    python3 vault_index.py verify   --file COPY --vault V
    python3 vault_index.py locate   --vault V --name "filename"
    python3 vault_index.py tree     --vault V
    python3 vault_index.py inspect  --file F        (no --vault)
"""

import argparse
import functools
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

INDEX_DIR = ".vault_index"
# The five settings below are defaults; <vault>/.vault_index/config.json overrides them.
DEFAULT_INBOX = ["inbox", "Inbox"]
# Only index notes under these folders. Empty = everything except inbox / exclude.
CORPUS_INCLUDE = set()
# Raw material you have not distilled yet (transcripts, book dumps). A few very long
# files can hold most of a vault's text and drown every search, so they are never
# recommended. `verify` still reads them: a quote may legitimately come from one.
CORPUS_EXCLUDE = set()
# Concatenations of other notes ("everything.md"). They match every query and inform
# none, and the embedding only sees their first few thousand characters.
AGGREGATE_MARKERS = ()
# Generated analysis notes: near-duplicates of their originals.
COPY_MARKERS = ()


def load_config(vault):
    """Apply <vault>/.vault_index/config.json, if there is one."""
    global DEFAULT_INBOX, CORPUS_INCLUDE, CORPUS_EXCLUDE, AGGREGATE_MARKERS, COPY_MARKERS
    path = Path(vault) / INDEX_DIR / "config.json"
    if not path.exists():
        return
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        sys.exit(f"bad config {path}: {e}")
    DEFAULT_INBOX = list(cfg.get("inbox", DEFAULT_INBOX))
    CORPUS_INCLUDE = set(cfg.get("include", ()))
    CORPUS_EXCLUDE = set(cfg.get("exclude", ()))
    AGGREGATE_MARKERS = tuple(cfg.get("aggregate_markers", ()))
    COPY_MARKERS = tuple(cfg.get("copy_markers", ()))


STUB_MIN_CHARS = 25  # notes with less real (non-heading/link) body text than this
                     # are stubs (title-only / link-only) → skip, don't index/relate
DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
SKIP_DIRS = {".obsidian", ".trash", ".git", ".vault_index", "node_modules", ".claude",
             "img", "imgs", "image", "images", "video", "videos", "media",
             "assets", "attachments", "_resources", "files"}

# Chunking for embeddings (chars). Header chunk + up to MAX_BODY_CHUNKS body chunks.
CHUNK_CHARS = 1000
MAX_BODY_CHUNKS = 6

STOPWORDS = set("""
a an the and or but if then else for to of in on at by with from as is are was
were be been being this that these those it its i you he she they we them his
her their our your my me us not no nor so than too very can will just should
now into out up down over under again further once here there all any both each
few more most other some such only own same about above after before below
between during through against while where when which who whom what how why also
however thus therefore via using use used one two three new etc per vs within
without across among toward
""".split())

WORD_RE = re.compile(r"[A-Za-z一-鿿][A-Za-z0-9'\-一-鿿]{1,}")
WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)")
INLINE_TAG_RE = re.compile(r"(?:^|\s)#([A-Za-z0-9_一-鿿][\w/\-一-鿿]*)")
HEADING_RE = re.compile(r"^#{1,6}\s+(.*)")


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def parse_frontmatter(text):
    fm, body = {}, text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            raw, body = text[3:end], text[end + 4:]
            key = None
            for line in raw.splitlines():
                if not line.strip():
                    continue
                if re.match(r"^\s*-\s+", line) and key:
                    fm.setdefault(key, [])
                    if isinstance(fm[key], list):
                        fm[key].append(line.strip()[1:].strip().strip("'\""))
                    continue
                m = re.match(r"^([A-Za-z0-9_\- ]+):\s*(.*)$", line)
                if m:
                    key, val = m.group(1).strip().lower(), m.group(2).strip()
                    if val.startswith("[") and val.endswith("]"):
                        fm[key] = [v.strip().strip("'\"") for v in val[1:-1].split(",") if v.strip()]
                    else:
                        fm[key] = val.strip("'\"") if val else []
    return fm, body


def collect_tags(fm, body):
    tags = set()
    for k in ("tags", "tag"):
        v = fm.get(k)
        if isinstance(v, list):
            tags.update(t for t in v if t)
        elif isinstance(v, str):
            tags.update(t.strip() for t in re.split(r"[,\s]+", v) if t.strip())
    for m in INLINE_TAG_RE.finditer(body):
        tags.add(m.group(1))
    return sorted({t.lstrip("#") for t in tags})


def headings_of(body):
    return [HEADING_RE.match(l).group(1).strip()
            for l in body.splitlines() if HEADING_RE.match(l)]


def headings_with_level(body):
    out = []
    for l in body.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*)", l)
        if m:
            out.append((len(m.group(1)), m.group(2).strip()))
    return out


def first_heading(body):
    hs = headings_of(body)
    return hs[0] if hs else None


def keywords(body, limit=40):
    counts = Counter(w.lower() for w in WORD_RE.findall(body) if w.lower() not in STOPWORDS)
    return dict(counts.most_common(limit))


def content_chars(body):
    """Real body chars, excluding heading lines, wikilink-only lines and meta lines."""
    n = 0
    for l in body.splitlines():
        s = l.strip()
        if not s or s.startswith("#") or s.startswith("---") or s.startswith("- 原始路径") or s.startswith("原始路径"):
            continue
        s = re.sub(r"\[\[[^\]]*\]\]", "", s)          # drop wikilinks
        s = re.sub(r"[#>*\-\[\]()`|!^~ \t]", "", s).strip()  # drop md punctuation
        n += len(s)
    return n


def iter_md_files(vault):
    for root, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if f.lower().endswith((".md", ".markdown")):
                yield Path(root) / f


def path_parts(rel):
    return set(Path(rel).parts)


def is_inbox(rel, inbox_set):
    return bool(path_parts(rel) & inbox_set)


def extract_summary(body):
    """Pull the text of an auto-written 摘要, if any.

    This auto-written 摘要 is a concise, high-signal representation — far better
    to embed/read than a huge OCR/transcript body. Returns plain text or None.

    Recognizes BOTH formats:
      1. the plain `# 摘要` (/总结/概要/导读/小结/TL;DR/Abstract/Summary) section the
         skill actually writes now (text up to the next heading), and
      2. the legacy `%% obs_analysis:start %% … %% obs_analysis:end %%` callout.
    (Before this fix it only matched #2, so the real `# 摘要` was never picked up and
    the bulky raw body got embedded instead — defeating the optimization.)
    """
    m = re.search(r"%%\s*obs_analysis:start\s*%%(.*?)%%\s*obs_analysis:end\s*%%", body, re.S)
    if m:
        block = m.group(1)
    else:
        hm = re.search(r"(?im)^#{1,3}[ \t]*(?:摘要|总结|概要|导读|小结|tl;?dr|abstract|summary)\b.*$",
                       body)
        if not hm:
            return None
        rest = body[hm.end():]
        nxt = re.search(r"(?m)^#{1,6}[ \t]", rest)
        block = rest[:nxt.start()] if nxt else rest
    lines = []
    for ln in block.splitlines():
        ln = ln.strip().lstrip(">").strip()
        if not ln or ln.startswith("[!") or ln.startswith("%%") or ln.startswith("#"):
            continue
        lines.append(ln)
    text = " ".join(lines).strip()
    return text[:600] or None


def build_repr(title, tags, headings, body, summary=None):
    """Return list of text chunks to embed for one note."""
    header = title or ""
    if summary:
        header += "\n摘要: " + summary
    if tags:
        header += "\nTAGS: " + ", ".join(tags)
    if headings:
        header += "\nSECTIONS: " + " / ".join(headings[:20])
    chunks = [header.strip()]
    body = body.strip()
    for i in range(0, min(len(body), CHUNK_CHARS * MAX_BODY_CHUNKS), CHUNK_CHARS):
        chunks.append(body[i:i + CHUNK_CHARS])
    return [c for c in chunks if c.strip()] or [title or "untitled"]


# --------------------------------------------------------------------------- #
# Encoder (overridable for testing)
# --------------------------------------------------------------------------- #
@functools.lru_cache(maxsize=2)
def load_encoder(model_name):
    """Return an object with .encode(list[str]) -> np.ndarray (normalized rows).

    Raises RuntimeError if sentence-transformers / numpy aren't available so the
    caller can fall back to lexical mode.

    Cached: constructing SentenceTransformer costs ~20s. Without this, the skill's
    per-concept retrieval (#4) reloads the model once per query — 5 concepts = 100s,
    which timed out in practice and got the step skipped entirely. One process now
    pays the cost once.
    """
    try:
        import numpy as np  # noqa: F401
        from sentence_transformers import SentenceTransformer
    except Exception as e:  # pragma: no cover - exercised on machines w/o deps
        raise RuntimeError(
            f"embeddings unavailable ({e}). Install with:\n"
            f"  pip install sentence-transformers\n"
        )
    model = SentenceTransformer(model_name)

    class _Enc:
        def encode(self, texts):
            return model.encode(texts, normalize_embeddings=True,
                                convert_to_numpy=True, show_progress_bar=False)
    return _Enc()


def embed_notes(encoder, chunk_lists):
    """chunk_lists: list[list[str]] -> np.ndarray [n_notes, dim] (normalized, mean-pooled)."""
    import numpy as np
    flat, offsets = [], []
    for chunks in chunk_lists:
        offsets.append((len(flat), len(flat) + len(chunks)))
        flat.extend(chunks)
    vecs = encoder.encode(flat) if flat else np.zeros((0, 1), dtype="float32")
    vecs = np.asarray(vecs, dtype="float32")
    out = []
    for a, b in offsets:
        pooled = vecs[a:b].mean(axis=0)
        n = float((pooled ** 2).sum() ** 0.5) or 1.0
        out.append(pooled / n)
    return np.asarray(out, dtype="float32")


# --------------------------------------------------------------------------- #
# Index build (incremental)
# --------------------------------------------------------------------------- #
def index_paths(vault):
    d = Path(vault) / INDEX_DIR
    return d, d / "index.json", d / "vectors.npy"


def scan_organized(vault, inbox_set):
    """Yield (rel_path, abs_path, mtime) for organized notes; final tuple carries inbox count."""
    inbox_count = 0
    for ap in iter_md_files(vault):
        rel = str(ap.relative_to(vault))
        if path_parts(rel) & CORPUS_EXCLUDE:
            continue  # raw/reference folders: skip entirely
        if any(m in ap.name for m in COPY_MARKERS):
            continue  # night-mode analysis copy: near-dup of its original
        if any(m in ap.name for m in AGGREGATE_MARKERS):
            continue  # ghost doc: the other notes concatenated → matches all, says nothing
        if is_inbox(rel, inbox_set):
            inbox_count += 1
            continue
        if CORPUS_INCLUDE and not (path_parts(rel) & CORPUS_INCLUDE):
            continue  # not in a knowledge tree → not part of the corpus
        yield rel, ap, ap.stat().st_mtime
    yield ("__inbox_count__", None, inbox_count)


def note_metadata(rel, ap, body_text):
    fm, body = parse_frontmatter(body_text)
    title = fm.get("title") or first_heading(body) or ap.stem
    aliases = fm.get("aliases")
    aliases = aliases if isinstance(aliases, list) else ([aliases] if aliases else [])
    tags = collect_tags(fm, body)
    heads = headings_of(body)
    summary = extract_summary(body)
    rec = {
        "path": rel,
        "folder": str(Path(rel).parent) if str(Path(rel).parent) != "." else "",
        "title": title,
        "aliases": aliases,
        "tags": tags,
        "links": sorted({m.group(1).strip() for m in WIKILINK_RE.finditer(body)}),
        "headings": heads[:25],
        "words": len(WORD_RE.findall(body)),
        "content_chars": content_chars(body),
        "keywords": keywords(body),
        "hash": hashlib.md5(body_text.encode("utf-8", "ignore")).hexdigest(),
    }
    return rec, build_repr(title, tags, heads, body, summary)


def build_index(vault, model_name, inbox, rebuild=False, force_lexical=False):
    vault = Path(vault).resolve()
    inbox_set = set(inbox)
    idx_dir, idx_json, vec_npy = index_paths(vault)
    idx_dir.mkdir(exist_ok=True)

    # Decide mode.
    encoder, mode = None, "lexical"
    if not force_lexical:
        try:
            encoder = load_encoder(model_name)
            mode = "embeddings"
        except RuntimeError as e:
            sys.stderr.write(f"[obs_analysis] {e}[obs_analysis] falling back to lexical mode.\n")

    # Load previous index for incremental reuse (only if same mode).
    old_by_path, old_vecs = {}, None
    if idx_json.exists() and not rebuild:
        try:
            prev = json.loads(idx_json.read_text(encoding="utf-8"))
            if prev.get("mode") == mode:
                for i, n in enumerate(prev["notes"]):
                    old_by_path[n["path"]] = (i, n)
                if mode == "embeddings" and vec_npy.exists():
                    import numpy as np
                    old_vecs = np.load(vec_npy)
        except Exception:
            old_by_path, old_vecs = {}, None

    notes, reuse_idx, to_embed_chunks, to_embed_pos = [], {}, [], []
    inbox_count = 0
    for rel, ap, mtime in scan_organized(vault, inbox_set):
        if rel == "__inbox_count__":
            inbox_count = mtime
            continue
        prev = old_by_path.get(rel)
        if prev and abs(prev[1].get("mtime", -1) - mtime) < 1e-6:
            notes.append(dict(prev[1]))
            if mode == "embeddings" and old_vecs is not None:
                reuse_idx[len(notes) - 1] = prev[0]
            continue
        try:
            text = ap.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rec, chunks = note_metadata(rel, ap, text)
        if rec.get("content_chars", 999) < STUB_MIN_CHARS:
            continue  # stub: title-only / link-only note, skip indexing
        rec["mtime"] = mtime
        notes.append(rec)
        if prev and prev[1].get("hash") == rec["hash"] and mode == "embeddings" and old_vecs is not None:
            reuse_idx[len(notes) - 1] = prev[0]
        elif mode == "embeddings":
            to_embed_pos.append(len(notes) - 1)
            to_embed_chunks.append(chunks)

    index = {
        "vault": str(vault), "mode": mode,
        "model": model_name if mode == "embeddings" else None,
        "inbox": sorted(inbox_set), "count": len(notes), "inbox_count": inbox_count,
        "notes": notes,
    }
    idx_json.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")

    if mode == "embeddings":
        import numpy as np
        new_vecs = embed_notes(encoder, to_embed_chunks) if to_embed_chunks else None
        dim = None
        if new_vecs is not None and new_vecs.size:
            dim = new_vecs.shape[1]
        elif old_vecs is not None and old_vecs.size:
            dim = old_vecs.shape[1]
        if dim is None:
            dim = 1
        vectors = np.zeros((len(notes), dim), dtype="float32")
        for dst, src in reuse_idx.items():
            vectors[dst] = old_vecs[src]
        for k, pos in enumerate(to_embed_pos):
            vectors[pos] = new_vecs[k]
        np.save(vec_npy, vectors)
    elif vec_npy.exists():
        vec_npy.unlink()

    return index


# --------------------------------------------------------------------------- #
# Search
# --------------------------------------------------------------------------- #
def load_index(vault, inbox, model_name):
    _, idx_json, _ = index_paths(vault)
    if not idx_json.exists():
        return build_index(vault, model_name, inbox)
    return json.loads(idx_json.read_text(encoding="utf-8"))


def query_repr_from_text(text):
    fm, body = parse_frontmatter(text)
    title = fm.get("title") or first_heading(body) or ""
    tags = set(t.lower() for t in collect_tags(fm, body))
    return build_repr(title, collect_tags(fm, body), headings_of(body), body), tags, body, title


def lexical_scores(index, qbody, qtitle, qtags, self_path):
    qterms = Counter(w.lower() for w in WORD_RE.findall(qbody) if w.lower() not in STOPWORDS)
    top_terms = dict(qterms.most_common(60))
    out = []
    for note in index["notes"]:
        if note["path"] == self_path:
            continue
        score, nkw = 0.0, note.get("keywords", {})
        title = (note.get("title") or "").lower()
        for term, qf in top_terms.items():
            if term in nkw:
                score += qf * (1 + nkw[term])
            if term in title:
                score += 4 * qf
        shared = qtags & {t.lower() for t in note.get("tags", [])}
        score += 6 * len(shared)
        if note.get("words"):
            score /= (1 + note["words"] / 2000.0)
        if score > 0:
            out.append((score, note, sorted(shared)))
    out.sort(key=lambda x: x[0], reverse=True)
    return out


def embedding_scores(vault, index, qchunks, self_path, model_name):
    """Return (ranked, encoder, qvec). encoder/qvec are reused for snippets."""
    import numpy as np
    _, _, vec_npy = index_paths(vault)
    vectors = np.load(vec_npy)
    enc = load_encoder(index.get("model") or model_name)
    qvec = embed_notes(enc, [qchunks])[0]
    sims = vectors @ qvec
    order = np.argsort(-sims)
    out = []
    for i in order:
        note = index["notes"][int(i)]
        if note["path"] == self_path:
            continue
        out.append((float(sims[int(i)]), note, note.get("tags", [])))
    return out, enc, qvec


def split_paragraphs(body):
    parts = re.split(r"\n\s*\n", body)
    return [p.strip() for p in parts if len(p.strip()) >= 15]


def best_snippets_embed(enc, qvec, body, k=5, threshold=None, limit=600):
    """Top-k most query-aligned PARAGRAPHS of `body`, each with its cosine score."""
    import numpy as np
    paras = split_paragraphs(body)
    if not paras:
        return []
    pv = np.asarray(enc.encode(paras), dtype="float32")
    norms = np.linalg.norm(pv, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    pv = pv / norms
    sims = pv @ qvec
    out = []
    for i in np.argsort(-sims)[:k]:
        sc = round(float(sims[int(i)]), 4)
        if threshold is not None and sc < threshold:
            break
        out.append({"text": paras[int(i)][:limit], "score": sc})
    return out


def best_snippets_lexical(qterms, body, k=5, limit=600):
    scored = []
    for p in split_paragraphs(body):
        s = sum(qterms.get(w.lower(), 0) for w in WORD_RE.findall(p))
        if s > 0:
            scored.append((s, p))
    scored.sort(key=lambda x: -x[0])
    return [{"text": p[:limit], "score": s} for s, p in scored[:k]]


def cmd_search(args):
    inbox = args.inbox or DEFAULT_INBOX
    index = load_index(args.vault, inbox, args.model)
    vault = Path(index["vault"])

    if args.file:
        text = Path(args.file).read_text(encoding="utf-8", errors="ignore")
        try:
            self_path = str(Path(args.file).resolve().relative_to(vault))
        except ValueError:
            self_path = None
    else:
        text, self_path = args.query or "", None
    if not text.strip():
        raise SystemExit("Provide --file PATH or --query TEXT.")

    qchunks, qtags, qbody, qtitle = query_repr_from_text(text)

    enc = qvec = None
    if index.get("mode") == "embeddings":
        try:
            ranked, enc, qvec = embedding_scores(vault, index, qchunks, self_path, args.model)
            engine = "embeddings"
        except Exception as e:
            sys.stderr.write(f"[obs_analysis] embedding search failed ({e}); using lexical.\n")
            ranked, engine = lexical_scores(index, qbody, qtitle, qtags, self_path), "lexical"
    else:
        ranked, engine = lexical_scores(index, qbody, qtitle, qtags, self_path), "lexical"

    qterms = Counter(w.lower() for w in WORD_RE.findall(qbody) if w.lower() not in STOPWORDS)

    matches, votes = [], defaultdict(float)
    for rank, (score, note, _) in enumerate(ranked[: args.top], 1):
        m = {
            "rank": rank, "score": round(score, 4), "path": note["path"],
            "folder": note["folder"], "title": note["title"], "tags": note["tags"],
        }
        if args.snippets:
            try:
                body = (vault / note["path"]).read_text(encoding="utf-8", errors="ignore")
                _, nbody = parse_frontmatter(body)
                m["snippets"] = (
                    best_snippets_embed(enc, qvec, nbody, k=args.snippet_k,
                                        threshold=args.snippet_threshold)
                    if engine == "embeddings"
                    else best_snippets_lexical(qterms, nbody, k=args.snippet_k))
            except OSError:
                m["snippets"] = []
        matches.append(m)
    for score, note, _ in ranked[: max(args.top, 20)]:
        if note["folder"]:
            votes[note["folder"]] += max(score, 0)

    print(json.dumps({
        "engine": engine,
        "query": args.file or f"(text) {qtitle or text[:40]}",
        "is_new_file": bool(self_path and is_inbox(self_path, set(inbox))),
        "matches": matches,
        "folder_votes": dict(sorted(votes.items(), key=lambda x: -x[1])[:8]),
    }, ensure_ascii=False, indent=2))


def cmd_locate(args):
    vault = Path(args.vault).resolve()
    name = args.name.strip()
    stem = name[:-3] if name.lower().endswith(".md") else name
    inbox_set = set(args.inbox or DEFAULT_INBOX)
    hits = []
    for ap in iter_md_files(vault):
        if ap.stem.lower() == stem.lower() or ap.name.lower() == name.lower():
            rel = str(ap.relative_to(vault))
            hits.append({"path": rel, "is_new_file": is_inbox(rel, inbox_set)})
    print(json.dumps({"name": name, "hits": hits}, ensure_ascii=False, indent=2))


def cmd_tree(args):
    inbox = args.inbox or DEFAULT_INBOX
    index = load_index(args.vault, inbox, args.model)
    folders, tags = Counter(), Counter()
    for n in index["notes"]:
        folders[n["folder"] or "(root)"] += 1
        for t in n["tags"]:
            tags[t] += 1
    print(json.dumps({
        "vault": index["vault"], "mode": index.get("mode"),
        "organized_notes": index["count"], "inbox_notes": index.get("inbox_count", 0),
        "inbox_folders": index.get("inbox", inbox),
        "folders": dict(sorted(folders.items())),
        "top_tags": dict(tags.most_common(40)),
    }, ensure_ascii=False, indent=2))


SUMMARY_WORDS = re.compile(r"摘要|总结|概要|导读|小结|tl;?dr|abstract|summary", re.I)


def cmd_inspect(args):
    """Report whether a note already has a summary / is already structured.

    Drives the skip-logic for the summary (#1) and structure (#5) steps so they
    don't redo work. Structured = >=3 sub-headings (H2+) below the title.
    """
    text = Path(args.file).read_text(encoding="utf-8", errors="ignore")
    fm, body = parse_frontmatter(text)
    hs = headings_with_level(body)
    sub_count = sum(1 for lvl, _ in hs if lvl >= 2)
    has_obs_analysis_summary = extract_summary(text) is not None
    has_author_summary = any(SUMMARY_WORDS.search(h) for _, h in hs)
    print(json.dumps({
        "path": args.file,
        "headings_total": len(hs),
        "subheadings_h2plus": sub_count,
        "structured": sub_count >= 3,
        "has_obs_analysis_summary": has_obs_analysis_summary,
        "has_author_summary_section": has_author_summary,
        "needs_summary": not (has_obs_analysis_summary or has_author_summary),
        "needs_structure": sub_count < 3,
        "words": len(WORD_RE.findall(body)),
    }, ensure_ascii=False, indent=2))


CITE_RE = re.compile(r"\[\[\^\^(.+?)\]\]")


def cmd_verify(args):
    """Check every [[^^quote]] in a note is a byte-exact substring of some corpus line.

    The rule "never assert a relationship without a quoted sentence" is only worth
    something if it is enforced: a fabricated or drifted quote otherwise surfaces
    months later, when someone clicks a citation that goes nowhere.

    Exit 1 if any citation fails, so a night loop can stop instead of shipping it.
    """
    vault = Path(args.vault).resolve()

    # 🚨 Scan the WHOLE vault, NOT just the indexable corpus.
    # "Does this sentence exist in a source file?" and "is that file indexable?"
    # are different questions. CORPUS_EXCLUDE / CORPUS_INCLUDE govern what may be
    # RECOMMENDED as a related note; they must not govern what text EXISTS.
    # The checked file is skipped (every quote would match itself), and so are other
    # generated copies: a copy quoting a copy is circular.
    checked = Path(args.file).resolve()
    lines = {}
    for ap in iter_md_files(vault):
        if ap.resolve() == checked or any(m in ap.name for m in COPY_MARKERS):
            continue
        rel = str(ap.relative_to(vault))
        raw = bool(path_parts(rel) & CORPUS_EXCLUDE) or \
            any(m in ap.name for m in AGGREGATE_MARKERS)
        try:
            for ln in ap.read_text(encoding="utf-8", errors="ignore").splitlines():
                lines.setdefault(ln.strip(), []).append((ap.stem, raw))
        except OSError:
            continue

    quotes = CITE_RE.findall(Path(args.file).read_text(encoding="utf-8", errors="ignore"))
    results, bad, stale = [], 0, 0
    for q in quotes:
        # The same sentence often sits in a real note AND in a concatenated file.
        # One real note is enough for it to count as ok.
        hits = [f for ln, fs in lines.items() if q in ln for f in fs]
        hit = next((f for f in hits if not f[1]), hits[0] if hits else None)
        if hit is None:
            bad += 1
            results.append({"status": "FABRICATED", "source": None, "quote": q})
        elif hit[1]:
            stale += 1
            results.append({"status": "from_raw_material", "source": hit[0], "quote": q})
        else:
            results.append({"status": "ok", "source": hit[0], "quote": q})
    print(json.dumps({
        "file": args.file, "citations": len(quotes),
        "verified": len(quotes) - bad - stale,
        "from_raw_material": stale,   # real quote, but its source is no longer indexed
        "fabricated": bad,            # exists nowhere in the vault → the real failure
        "results": results,
    }, ensure_ascii=False, indent=2))
    if bad:
        sys.exit(1)  # only outright fabrication stops a night loop


def cmd_concepts(args):
    """Run several concept queries in ONE process → concept-to-notes map (step #4).

    The encoder is lru_cached, so N queries cost one model load instead of N.
    """
    inbox = args.inbox or DEFAULT_INBOX
    vault = Path(args.vault).resolve()
    index = load_index(args.vault, inbox, args.model)
    out = {}
    for raw in args.queries.split("|"):
        q = raw.strip()
        if not q:
            continue
        qchunks, qtags, qbody, qtitle = query_repr_from_text(q)
        try:
            ranked, _, _ = embedding_scores(vault, index, qchunks, None, args.model)
            engine = "embeddings"
        except Exception:
            ranked, engine = lexical_scores(index, qbody, qtitle, qtags, None), "lexical"
        out[q] = [{"score": round(s, 4), "path": n["path"], "title": n["title"]}
                  for s, n, _ in ranked[: args.top]]
    print(json.dumps({"engine": engine, "concepts": out}, ensure_ascii=False, indent=2))



def cmd_slots(args):
    """检索**空壳笔记**（正文 < STUB_MIN_CHARS，主索引会跳过它们）。

    `build` 跳过空壳。对「相关笔记」这是对的：没正文可引证，进来只会挤掉真邻居。
    但对「这篇该归到哪」正好相反：先把文件夹和文件名建好、正文还没写的笔记，
    **就是格子本身**。跳过它们，检索会一直说「库里没有这一支」。
    `tree` 也救不了，它同样是从主索引里数的。

    用法：`vault_index.py slots --vault V --query "道歉 认错"`（不给 query 就全列）。
    """
    vault = Path(args.vault).resolve()
    inbox_set = set(args.inbox or DEFAULT_INBOX)
    slots = []
    for ap in iter_md_files(vault):
        rel = str(ap.relative_to(vault))
        if is_inbox(rel, inbox_set):
            continue
        if any(m in ap.name for m in COPY_MARKERS) or any(m in ap.name for m in AGGREGATE_MARKERS):
            continue
        try:
            text = ap.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rec, _ = note_metadata(rel, ap, text)
        n = rec.get("content_chars", 999)
        if n >= STUB_MIN_CHARS:
            continue
        # 空壳的全部信号 = 文件夹路径 + 文件名（正文本来就没有）
        signal = (rec.get("folder") or "").replace("/", " ") + " " + (rec.get("title") or ap.stem)
        slots.append({"path": rel, "title": rec.get("title") or ap.stem,
                      "folder": rec.get("folder") or "", "content_chars": n,
                      "_signal": signal})

    q = (args.query or "").strip()
    if q:
        try:
            enc = load_encoder(args.model)
            import numpy as np
            qv = enc.encode([q])[0]
            mv = enc.encode([x["_signal"] for x in slots])
            for x, v in zip(slots, mv):
                x["score"] = round(float(np.dot(qv, v)), 4)
            engine = "embeddings"
        except Exception:
            qt = set(re.findall(r"[\w\u4e00-\u9fff]+", q.lower()))
            for x in slots:
                st = set(re.findall(r"[\w\u4e00-\u9fff]+", x["_signal"].lower()))
                x["score"] = round(len(qt & st) / max(len(qt), 1), 4)
            engine = "lexical"
        slots.sort(key=lambda x: -x["score"])
        slots = slots[: args.top]
    else:
        engine = "none (listing all)"
        slots.sort(key=lambda x: (x["folder"], x["title"]))
    for x in slots:
        x.pop("_signal", None)
    print(json.dumps({"engine": engine, "total_slots": len(slots), "slots": slots},
                     ensure_ascii=False, indent=2))


def cmd_build(args):
    index = build_index(args.vault, args.model, args.inbox or DEFAULT_INBOX,
                        rebuild=args.rebuild, force_lexical=args.lexical)
    print(f"Indexed {index['count']} organized notes "
          f"({index.get('inbox_count', 0)} inbox) in {index['mode']} mode "
          f"-> {index_paths(args.vault)[0]}")


def main():
    p = argparse.ArgumentParser(description="obs_analysis vault retrieval engine")
    p.add_argument("--inbox", action="append", help="inbox folder name (repeatable)")
    p.add_argument("--model", default=DEFAULT_MODEL)
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build"); b.add_argument("--vault", required=True)
    b.add_argument("--rebuild", action="store_true"); b.add_argument("--lexical", action="store_true")
    b.set_defaults(func=cmd_build)

    s = sub.add_parser("search"); s.add_argument("--vault", required=True)
    s.add_argument("--file"); s.add_argument("--query"); s.add_argument("--top", type=int, default=10)
    s.add_argument("--snippets", action="store_true", help="include best-matching paragraphs per result")
    s.add_argument("--snippet-k", type=int, default=5, dest="snippet_k",
                   help="how many matching paragraphs to return per result (default 5)")
    s.add_argument("--snippet-threshold", type=float, default=None, dest="snippet_threshold",
                   help="optional min cosine score for a paragraph (embeddings only)")
    s.set_defaults(func=cmd_search)

    lo = sub.add_parser("locate"); lo.add_argument("--vault", required=True)
    lo.add_argument("--name", required=True); lo.set_defaults(func=cmd_locate)

    t = sub.add_parser("tree"); t.add_argument("--vault", required=True); t.set_defaults(func=cmd_tree)
    sl = sub.add_parser("slots"); sl.add_argument("--vault", required=True)
    sl.add_argument("--query", default=""); sl.add_argument("--top", type=int, default=12)
    sl.set_defaults(func=cmd_slots)

    ins = sub.add_parser("inspect"); ins.add_argument("--file", required=True)
    ins.set_defaults(func=cmd_inspect)

    co = sub.add_parser("concepts"); co.add_argument("--vault", required=True)
    co.add_argument("--queries", required=True, help='pipe-separated, e.g. "符号价值|物语消费|品牌"')
    co.add_argument("--top", type=int, default=5); co.set_defaults(func=cmd_concepts)

    ve = sub.add_parser("verify"); ve.add_argument("--vault", required=True)
    ve.add_argument("--file", required=True, help="the analysis copy to check")
    ve.set_defaults(func=cmd_verify)

    args = p.parse_args()
    if getattr(args, "vault", None):
        load_config(args.vault)
    args.func(args)


if __name__ == "__main__":
    main()
