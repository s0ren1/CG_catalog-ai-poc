# Create an "aggressive merge" variant of the script so the user can download & drop-in.
# This version adds ENRICH_AGGRESSIVE support and the _is_weak_desc() helper,
# and uses the smarter merge logic.

from pathlib import Path


"""
enrich_catalog_poc.py  (aggressive-merge capable)
-------------------------------------------------
Same as your current script, but supports a smarter merge when ENRICH_AGGRESSIVE=true:
- Replaces weak titles/descriptions (very short or placeholder-y) with LLM output.
- Still conservative for everything else unless OVERWRITE=true.
"""

import os, json, yaml, textwrap, re, sys
from pathlib import Path

# --- Third-party deps ----
# pip install requests pyyaml python-dotenv
try:
    import requests  # type: ignore
except Exception:
    raise SystemExit("Please install dependencies first: pip install requests pyyaml python-dotenv")

try:
    from dotenv import load_dotenv  # type: ignore
except Exception:
    raise SystemExit("python-dotenv not installed. Run: pip install python-dotenv")

# --- Paths & config ----
THIS_FILE = Path(__file__).resolve()
PROJECT_ROOT = THIS_FILE.parent.parent
DATA_ROOT = PROJECT_ROOT / "data"
OUTPUT_ROOT = PROJECT_ROOT / "output"
SYSTEM_PROMPT_PATH = THIS_FILE.with_name("PROMPT_SYSTEM.md")

# Load .env
load_dotenv(dotenv_path=PROJECT_ROOT / ".env")

# Env config
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
MODEL = os.environ.get("OPENAI_CHAT_MODEL", "gpt-4o")
OPENAI_API_URL = os.environ.get("OPENAI_API_URL", "https://api.openai.com/v1/chat/completions")
OVERWRITE = os.environ.get("OVERWRITE", "false").lower() == "true"
MAX_BYTES = int(os.environ.get("MAX_BYTES", "120000"))
TEMPERATURE = float(os.environ.get("TEMPERATURE", "1"))  # safe default for gpt-5
AGGRESSIVE = os.environ.get("ENRICH_AGGRESSIVE", "false").lower() == "true"  # <— NEW

if not OPENAI_API_KEY:
    raise SystemExit("OPENAI_API_KEY is not set (from .env). Please set it and rerun.")
if not SYSTEM_PROMPT_PATH.exists():
    raise SystemExit(f"PROMPT_SYSTEM.md not found at {SYSTEM_PROMPT_PATH}")

# Files to include as repo context
CONTEXT_GLOBS = [
    "README.md", "readme.md",
    "docs/*.md",
    "openapi*.y*ml", "swagger*.y*ml", "spec/*.y*ml",
    "package.json",
    "requirements.txt", "pyproject.toml", "poetry.lock", "Pipfile", "Pipfile.lock",
    "pom.xml", "build.gradle", "build.gradle.kts",
    "Dockerfile",
    "CODEOWNERS", ".github/CODEOWNERS",
    ".github/workflows/*.yml", ".github/workflows/*.yaml",
]

# ---------- helpers ----------
def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""

def _safe_yaml_load(text: str):
    try:
        return yaml.safe_load(text)
    except Exception:
        return None

def _safe_yaml_dump(obj) -> str:
    return yaml.safe_dump(obj, sort_keys=False, width=1000)

def _read_yaml_docs(path: Path):
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
        return list(yaml.safe_load_all(text))
    except Exception:
        return []

def _flatten_mapping_docs(docs):
    out = []
    for d in docs:
        if isinstance(d, dict):
            out.append(d)
        elif isinstance(d, list):
            out.extend([x for x in d if isinstance(x, dict)])
    return out

def strip_yaml_fences(text: str) -> str:
    m = re.match(r"^```(yaml|yml)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    return m.group(2).strip() if m else text

def gather_context(repo_root: Path, max_bytes: int = MAX_BYTES) -> str:
    chunks = []
    total = 0
    for pattern in CONTEXT_GLOBS:
        for p in repo_root.glob(pattern):
            if not p.is_file():
                continue
            rel = p.relative_to(repo_root)
            content = _read(p)
            if not content.strip():
                continue
            header = f"\n\n===== FILE: {rel.as_posix()} =====\n"
            piece = header + content
            enc_len = len(piece.encode("utf-8"))
            if total + enc_len > max_bytes:
                remaining = max_bytes - total
                if remaining > 0:
                    chunks.append((header + content)[:remaining])
                    total = max_bytes
                break
            chunks.append(piece)
            total += enc_len
        if total >= max_bytes:
            break
    return "".join(chunks)

def extract_repo_facts(repo_root: Path) -> dict:
    facts = {}
    pkg = repo_root / "package.json"
    if pkg.exists():
        try:
            data = json.loads(_read(pkg) or "{}")
            if "name" in data:
                facts["npm_name"] = data["name"]
            if data.get("description"):
                facts["pkg_description"] = data["description"]
        except Exception:
            pass
    for candidate in ["CODEOWNERS", ".github/CODEOWNERS"]:
        p = repo_root / candidate
        if p.exists():
            facts["has_codeowners"] = True
            facts["codeowners_excerpt"] = "\n".join((_read(p) or "").splitlines()[:50])
            break
    if (repo_root / "pom.xml").exists() or list(repo_root.glob("**/*.java")):
        facts["language_hint"] = "java"
    elif (repo_root / "requirements.txt").exists() or list(repo_root.glob("**/*.py")):
        facts["language_hint"] = "python"
    elif (repo_root / "package.json").exists() or list(repo_root.glob("**/*.js")) or list(repo_root.glob("**/*.ts")):
        facts["language_hint"] = "javascript"
    return facts

def _git_remote_url(repo_root: Path) -> str:
    cfg = repo_root / ".git" / "config"
    if not cfg.exists(): return ""
    text = _read(cfg)
    for line in text.splitlines():
        line = line.strip()
        if line.lower().startswith("url"):
            return line.split("=", 1)[-1].strip()
    return ""

def _to_slug_from_url(u: str) -> str:
    u = (u or "").strip().lower().rstrip("/")
    if u.endswith(".git"):
        u = u[:-4]
    if "github.com/" in u:
        return u.split("github.com/")[-1]
    if "git@github.com:" in u:
        return u.split("git@github.com:")[-1]
    return u

def _yaml_repo_hints(yaml_obj: dict) -> dict:
    hints = {}
    if not isinstance(yaml_obj, dict): return hints
    md = (yaml_obj.get("metadata") or {}) if isinstance(yaml_obj.get("metadata"), dict) else {}
    ann = (md.get("annotations") or {}) if isinstance(md.get("annotations"), dict) else {}
    links = md.get("links") or []
    if isinstance(ann, dict) and "github.com/project-slug" in ann:
        hints["slug"] = ann["github.com/project-slug"]
    if isinstance(links, list):
        for l in links:
            if isinstance(l, dict):
                url = l.get("url", "")
                if "github.com/" in str(url):
                    hints["url"] = str(url)
                    break
    name = md.get("name")
    if isinstance(name, str): hints["name"] = name
    return hints

def _find_repo_root_for_yaml(yaml_obj: dict) -> Path | None:
    repo_roots = [p for p in DATA_ROOT.glob("**/repo") if p.is_dir()]
    if not repo_roots: return None

    hints = _yaml_repo_hints(yaml_obj)
    slug = (hints.get("slug") or "").strip().strip("/")
    url_hint = hints.get("url", "")
    want_slug = _to_slug_from_url(url_hint) or slug.lower()

    if want_slug:
        for r in repo_roots:
            remote = _git_remote_url(r)
            have = _to_slug_from_url(remote)
            if have.endswith(want_slug):
                return r

    name_guess = (hints.get("name") or "").lower()
    if name_guess:
        for r in repo_roots:
            if r.name.lower() == name_guess:
                return r

    return None

def build_messages(skeleton_yaml: str, context_text: str, repo_facts: dict, system_prompt: str):
    repo_facts_text = json.dumps(repo_facts, indent=2)
    user_prompt = textwrap.dedent(f"""
    You are given:
    1) A Backstage skeleton YAML that may be incomplete.
    2) A compact snapshot of repository files.
    3) Some auto-detected repo facts (JSON).

    Your job:
    - Enrich the YAML with human-quality descriptions, tags, links, owner guesses, systems/domains, and API definitions where relevant.
    - Preserve existing correct fields; fill or refine missing/placeholder parts.
    - Respect Backstage concepts (Component/API/System/Resource; type: service|library|website|api, etc.).
    - Suggest relations (dependsOn/providesApis) only when clearly implied.
    - If you cannot infer a field, leave it unchanged.

    Output:
    - Return ONLY a complete YAML document. No commentary. No backticks.

    ---
    # SKELETON YAML
    {skeleton_yaml}

    ---
    # REPO FACTS (JSON)
    {repo_facts_text}

    ---
    # REPO CONTEXT (TRUNCATED)
    {context_text}
    """).strip()
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

def call_openai(messages: list) -> str:
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }
    body = {
        "model": MODEL,
        "messages": messages,
        "response_format": {"type": "text"},
    }
    # gpt-5 only supports default temperature; include temperature for others
    if not str(MODEL).lower().startswith("gpt-5"):
        body["temperature"] = TEMPERATURE

    r = requests.post(OPENAI_API_URL, headers=headers, json=body, timeout=120)
    if r.status_code != 200:
        raise RuntimeError(f"OpenAI API error {r.status_code}: {r.text}")
    j = r.json()
    try:
        return j["choices"][0]["message"]["content"].strip()
    except Exception:
        raise RuntimeError(f"Unexpected response: {json.dumps(j, indent=2)}")

# ---- Aggressive-merge helpers ----
def _is_weak_desc(s: str) -> bool:
    s = (s or "").strip().lower()
    return (len(s) < 40) or ("generated component" in s) or (s in {"sample", "example", "demo"})

def _merge_preferring_original(original, enriched, overwrite: bool):
    if isinstance(original, dict) and isinstance(enriched, dict):
        out = dict(original)
        for k, v in enriched.items():
            if k not in out:
                out[k] = v
            else:
                if isinstance(out[k], dict) and isinstance(v, dict):
                    out[k] = _merge_preferring_original(out[k], v, overwrite)
                elif isinstance(out[k], list) and isinstance(v, list):
                    out[k] = (v if overwrite else (out[k] if out[k] else v))
                else:
                    # Aggressive path for title/description only
                    if AGGRESSIVE and k in ("description", "title"):
                        if k == "description":
                            if _is_weak_desc(out[k]):
                                out[k] = v
                        else:  # title
                            if not out[k] or len(str(out[k])) < 3:
                                out[k] = v
                    elif overwrite or out[k] in (None, "", [], {}):
                        out[k] = v
        return out
    return enriched if overwrite or original in (None, "", [], {}) else original

def main():
    if not OUTPUT_ROOT.exists():
        raise SystemExit(f"Expected output/ folder at {OUTPUT_ROOT}, but it doesn't exist.")
    if not SYSTEM_PROMPT_PATH.exists():
        raise SystemExit(f"PROMPT_SYSTEM.md not found at {SYSTEM_PROMPT_PATH}")
    system_prompt = _read(SYSTEM_PROMPT_PATH)

    catalog_files = list(OUTPUT_ROOT.rglob("*.yaml"))
    if not catalog_files:
        raise SystemExit(f"No YAMLs found under {OUTPUT_ROOT}. Generate deterministic YAMLs first, then rerun.")

    print(f"[PoC] Found {len(catalog_files)} YAML file(s) under {OUTPUT_ROOT}")
    for cat in catalog_files:
        print(f" - Enriching: {cat}")
        docs = _read_yaml_docs(cat)
        mapping_docs = _flatten_mapping_docs(docs)
        if not mapping_docs:
            print("   WARN: no mapping documents found in YAML; skipping")
            continue

        multi = len(mapping_docs) > 1
        for idx, original_doc in enumerate(mapping_docs, start=1):
            # Resolve repo root for context (best effort)
            repo_root = _find_repo_root_for_yaml(original_doc)
            if not repo_root:
                print("   WARN: could not match a repo under data/**/repo; enriching with minimal context")
                repo_root = cat.parent

            # Per-doc skeleton
            skeleton_text = yaml.safe_dump(original_doc, sort_keys=False, width=1000)

            # Context + facts
            context_text = gather_context(repo_root, max_bytes=MAX_BYTES)
            facts = extract_repo_facts(repo_root)
            messages = build_messages(skeleton_text, context_text, facts, system_prompt)

            # Call model
            try:
                raw = call_openai(messages)
            except Exception as e:
                print(f"   ERROR calling model: {e}")
                continue

            raw = strip_yaml_fences(raw)
            enriched_obj = _safe_yaml_load(raw)
            if not isinstance(enriched_obj, dict):
                print("   ERROR: model did not return a YAML mapping; skipping one doc")
                print("   Received:", (raw or "")[:400])
                continue

            # Merge
            merged = _merge_preferring_original(original_doc, enriched_obj, OVERWRITE)

            # Output naming
            if OVERWRITE and not multi:
                out_path = cat
            elif OVERWRITE and multi:
                out_path = cat.with_name(f"{cat.stem}.enriched.{idx}.yaml")
            else:
                out_path = cat.with_name(f"{cat.stem}.enriched.yaml") if not multi \
                           else cat.with_name(f"{cat.stem}.enriched.{idx}.yaml")

            out_path.write_text(_safe_yaml_dump(merged), encoding="utf-8")
            print(f"   Wrote: {out_path}")

if __name__ == "__main__":
    main()
