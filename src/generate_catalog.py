# Write the updated generate_catalog.py with all requested changes into a downloadable file.
from pathlib import Path

code = r''"""
generate_catalog.py — repo-agnostic Backstage YAML generator

- Works with --source <git url or local path> OR --repo <local checkout path>
- Prefers API.spec.definition as a URL when it can infer one; otherwise embeds spec
- If no OpenAPI/Swagger spec is found, emits a Component-only entity using heuristics
- Improved fallback:
  * metadata.name derived from repo name (not literal "repo")
  * metadata.description from README first paragraph (markdown cleaned)
  * adds github.com/project-slug when source is GitHub
"""

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse
import yaml

# Uses your existing helper to resolve hashed workspace for --source
from src.utils.ids import workspace_paths


# --------------------------- small helpers ---------------------------
def _read_git_remote(repo_root: str | Path) -> str:
    """Return the remote URL from .git/config (prefer origin)."""
    cfg = Path(repo_root) / ".git" / "config"
    if not cfg.exists():
        return ""
    text = cfg.read_text(encoding="utf-8", errors="ignore")
    # crude parse: find [remote "origin"] first, else any 'url ='
    in_origin = False
    remote_any = ""
    for line in text.splitlines():
        ls = line.strip()
        if ls.startswith("[") and 'remote "origin"' in ls:
            in_origin = True
            continue
        if ls.startswith("[") and ls != '[remote "origin"]':
            in_origin = False
        if ls.lower().startswith("url"):
            val = ls.split("=", 1)[-1].strip()
            if in_origin:
                return val
            if not remote_any:
                remote_any = val
    return remote_any

def _remote_to_https(remote: str) -> str:
    """Normalize git remotes to https://github.com/org/repo (no .git)."""
    if not remote:
        return ""
    r = remote.strip().rstrip("/")
    r = r[:-4] if r.lower().endswith(".git") else r
    if r.startswith("git@github.com:"):
        slug = r.split("git@github.com:", 1)[1]
        return f"https://github.com/{slug}"
    if "github.com/" in r:
        # already https/http or other; normalize scheme to https
        tail = r.split("github.com/", 1)[1]
        return f"https://github.com/{tail}"
    return r  # fallback

def _remote_to_slug(remote: str) -> str:
    """Extract org/repo from HTTPS or SSH GitHub remote."""
    if not remote:
        return ""
    r = remote.strip().rstrip("/")
    r = r[:-4] if r.lower().endswith(".git") else r
    if r.startswith("git@github.com:"):
        return r.split("git@github.com:", 1)[1].lower()
    if "github.com/" in r:
        return r.split("github.com/", 1)[1].lower()
    return ""

def add_github_links(metadata: dict, repo_root: str | Path, source_url: str | None = None) -> dict:
    """
    Ensures metadata.links includes the GitHub repo,
    and metadata.annotations has github.com/project-slug (+ optional source-location).
    """
    metadata = dict(metadata or {})
    remote = source_url or _read_git_remote(repo_root)
    https = _remote_to_https(remote)
    slug = _remote_to_slug(remote)

    # links
    links = list(metadata.get("links") or [])
    if https and not any((isinstance(l, dict) and l.get("url") == https) for l in links):
        links.insert(0, {"url": https, "title": "Repository"})
    if links:
        metadata["links"] = links

    # annotations
    ann = dict(metadata.get("annotations") or {})
    if slug and not ann.get("github.com/project-slug"):
        ann["github.com/project-slug"] = slug
    if https and not ann.get("backstage.io/source-location"):
        ann["backstage.io/source-location"] = f"url:{https}"
    if ann:
        metadata["annotations"] = ann

    return metadata

def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.strip().lower()).strip("-") or "component"


def read_first_paragraph(p: Path) -> str | None:
    for name in ["README.md", "readme.md", "README", "README.txt"]:
        f = p / name
        if f.exists():
            txt = f.read_text(encoding="utf-8", errors="ignore")
            # strip image lines
            lines = [ln for ln in txt.splitlines() if not re.search(r"!\[[^\]]*\]\([^)]+\)", ln)]
            body = "\n".join(lines).strip()
            parts = [x.strip() for x in re.split(r"\n\s*\n", body) if x.strip()]
            if parts:
                return parts[0][:800]
    return None


def clean_md(text: str) -> str:
    """Very light markdown cleanup for one-liners."""
    if not text:
        return text
    # images already removed in read_first_paragraph; handle links/formatting
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)  # [txt](url) -> txt
    text = text.replace("**", "").replace("*", "").replace("`", "")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def github_slug_from_source(source: str | None) -> str | None:
    if not source:
        return None
    try:
        u = urlparse(source)
        if u.netloc.lower() != "github.com":
            return None
        parts = [p for p in u.path.split("/") if p]
        if len(parts) >= 2:
            repo = re.sub(r"\.git$", "", parts[1])
            return f"{parts[0]}/{repo}"
    except Exception:
        pass
    return None


def repo_name_from_source_or_git(repo_root: Path, source: str | None) -> str:
    # Prefer name from source URL
    if source:
        try:
            u = urlparse(source)
            parts = [p for p in u.path.split("/") if p]
            if parts:
                name = re.sub(r"\.git$", "", parts[-1])
                if name:
                    return name
        except Exception:
            pass
    # Try reading Git remote
    try:
        from git import Repo
        url = Repo(str(repo_root)).remotes.origin.url
        u = urlparse(url)
        parts = [p for p in u.path.split("/") if p]
        if parts:
            name = re.sub(r"\.git$", "", parts[-1])
            if name:
                return name
    except Exception:
        pass
    # Fallback to folder name (avoid literal "repo")
    name = repo_root.name
    return name if name.lower() != "repo" else repo_root.parent.name


# --------------------------- tech-type detectors ---------------------------

def detect_node_type(root: Path) -> str | None:
    pkg = root / "package.json"
    if not pkg.exists():
        return None
    try:
        data = json.loads(pkg.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return None
    deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
    dep_names = " ".join(deps.keys()).lower()
    if any(k in dep_names for k in ["express", "fastify", "koa", "nest"]):
        return "service"
    if any(k in dep_names for k in ["next", "vite", "react-scripts"]):
        return "website"
    return "library"


def detect_python_type(root: Path) -> str | None:
    txt = ""
    for f in ["pyproject.toml", "requirements.txt", "Pipfile"]:
        p = root / f
        if p.exists():
            txt += p.read_text(encoding="utf-8", errors="ignore").lower() + "\n"
    if any(k in txt for k in ["fastapi", "flask", "django"]):
        return "service"
    return None if not txt else "library"


def detect_java_type(root: Path) -> str | None:
    for f in ["pom.xml", "build.gradle", "build.gradle.kts"]:
        p = root / f
        if p.exists():
            t = p.read_text(encoding="utf-8", errors="ignore").lower()
            if "spring-boot-starter" in t:
                return "service"
            return "library"
    return None


def detect_go_type(root: Path) -> str | None:
    mod = root / "go.mod"
    if not mod.exists():
        return None
    src = ""
    main_go = root / "main.go"
    if main_go.exists():
        src = main_go.read_text(encoding="utf-8", errors="ignore").lower()
    if any(k in src for k in ["net/http", "gin", "fiber", "echo"]):
        return "service"
    return "library"


def detect_dotnet_type(root: Path) -> str | None:
    csprojs = list(root.glob("**/*.csproj"))
    if not csprojs:
        return None
    t = "".join(p.read_text(encoding="utf-8", errors="ignore").lower() for p in csprojs)
    if "microsoft.aspnetcore" in t:
        return "service"
    return "library"


def detect_type(root: Path) -> str:
    for fn in ["Dockerfile", "dockerfile"]:
        if (root / fn).exists():
            return "service"
    for det in [detect_node_type, detect_python_type, detect_java_type, detect_go_type, detect_dotnet_type]:
        t = det(root)
        if t:
            return t
    return "library"


# --------------------------- spec discovery & parsing ---------------------------

def discover_spec(repo_root: Path) -> Path | None:
    pats = ["**/openapi*.y*ml", "**/openapi*.json", "**/swagger*.y*ml", "**/swagger*.json"]
    cands = []
    for pat in pats:
        cands += list(repo_root.glob(pat))
    cands = [p for p in cands if p.is_file()]
    cands.sort(key=lambda p: (0 if any(k in p.name.lower() for k in ["openapi", "swagger"]) else 1, len(str(p))))
    return cands[0] if cands else None


def load_spec(path: Path):
    txt = path.read_text(encoding="utf-8", errors="ignore")
    try:
        if path.suffix.lower() == ".json":
            return json.loads(txt), txt
        else:
            return yaml.safe_load(txt), txt
    except Exception:
        return {}, txt


def infer_spec_url(spec: dict) -> str | None:
    """Prefer a URL for definition when possible."""
    if not isinstance(spec, dict):
        return None
    # OpenAPI 3
    if str(spec.get("openapi", "")).startswith("3"):
        for srv in spec.get("servers", []) or []:
            u = (srv or {}).get("url")
            if not isinstance(u, str) or not u:
                continue
            u = u.rstrip("/")
            if u.endswith((".json", ".yaml", ".yml")):
                return u
            return f"{u}/openapi.json"
    # Swagger 2.0
    if str(spec.get("swagger", "")) == "2.0":
        host = spec.get("host")
        base = spec.get("basePath", "") or ""
        schemes = spec.get("schemes") or ["https", "http"]
        if not host:
            return None
        scheme = "https" if "https" in schemes else schemes[0]
        base = ("/" + base.strip("/")) if base else ""
        return f"{scheme}://{host}{base}/swagger.json"
    return None


# --------------------------- entity construction ---------------------------

def make_api_and_component(repo_root: Path, owner: str, source_url: str | None = None):
    # Nice defaults for Component, even if no spec exists
    repo_display_name = repo_name_from_source_or_git(repo_root, source_url)
    slug = slugify(repo_display_name)
    readme = read_first_paragraph(repo_root)
    desc = clean_md(readme) if readme else f"Generated component from repository {repo_display_name}."

    comp = {
        "apiVersion": "backstage.io/v1alpha1",
        "kind": "Component",
        "metadata": {
            "name": slug,
            "description": desc,
            "annotations": {
                "backstage.io/techdocs-ref": "dir:.",
            },
        },
        "spec": {
            "type": detect_type(repo_root),
            "lifecycle": "experimental",
            "owner": owner,
        },
    }
    comp["metadata"] = add_github_links(comp["metadata"], repo_root, source_url)

    gh = github_slug_from_source(source_url)
    if gh:
        comp["metadata"]["annotations"]["github.com/project-slug"] = gh

    # Try to find an OpenAPI/Swagger spec
    spec_path = discover_spec(repo_root)
    if not spec_path:
        return None, comp, None

    spec_obj, spec_text = load_spec(spec_path)
    info = spec_obj.get("info", {}) if isinstance(spec_obj, dict) else {}
    title = (info.get("title") or repo_display_name).strip()
    api_name = slugify(title)
    # prefer a URL if we can infer one
    url = infer_spec_url(spec_obj)

    api = {
        "apiVersion": "backstage.io/v1alpha1",
        "kind": "API",
        "metadata": {
            "name": api_name,
            "description": desc,
        },
        "spec": {
            "type": "openapi",
            "lifecycle": "experimental",
            "owner": owner,
            "definition": url if url else spec_text,
        },
    }

    api["metadata"]  = add_github_links(api["metadata"],  repo_root, source_url)

    # align component with API info
    comp["metadata"]["description"] = desc
    comp["spec"]["providesApis"] = [api_name]
    rel = str(spec_path.relative_to(repo_root))
    comp["metadata"]["annotations"]["catalog.openapi.spec-path"] = rel

    return api, comp, rel


# --------------------------- main ---------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=None, help="Git URL or local path; derives workspace automatically")
    ap.add_argument("--repo", default=None, help="Explicit repo path (overrides --source)")
    ap.add_argument("--out", default="output/catalog-info.yaml", help="Output YAML path")
    ap.add_argument("--owner", default="group:default/owners", help="Backstage owner (e.g., group:default/platform)")
    ap.add_argument("--spec-url", default=None, help="Override spec URL (forces URL in API.spec.definition)")
    args = ap.parse_args()

    # Resolve repo_root from repo or source
    if args.repo:
        repo_root = Path(args.repo).resolve()
        source_url = None
    elif args.source:
        _, work_dir, _, repo_root = workspace_paths(args.source, None, None)
        repo_root = repo_root.resolve()
        source_url = args.source
    else:
        raise SystemExit("Provide --source or --repo.")

    root = repo_root
    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)

    api, comp, rel = make_api_and_component(root, owner=args.owner, source_url=source_url)
    docs = []
    if api:
        if args.spec_url:
            api["spec"]["definition"] = args.spec_url
        docs.append(api)
    docs.append(comp)

    with out.open("w", encoding="utf-8", newline="\n") as fh:
        for i, d in enumerate(docs):
            yaml.safe_dump(d, fh, sort_keys=False)
            if i < len(docs) - 1:
                fh.write("\n---\n")

    if api:
        print(f"Wrote {out} (API: {api['metadata']['name']} ; Component: {comp['metadata']['name']})")
        print(f"Spec discovered at: {rel}")
        if isinstance(api["spec"].get("definition"), str) and api["spec"]["definition"].startswith("http"):
            print(f"Spec URL used: {api['spec']['definition']}")
        else:
            print("Embedded spec used (no spec URL inferred).")
    else:
        print(f"Wrote {out} (Component only; no API spec found).")


if __name__ == "__main__":
    main()


