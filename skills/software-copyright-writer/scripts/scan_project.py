# -*- coding: utf-8 -*-
"""
scan_project.py — 采集源系统工程信息，输出 project_info.json

用法:
    python scan_project.py --repo D:\\projects\\example-app --out project_info.json
    python scan_project.py --repo . --out project_info.json --max-file-kb 2048

输出内容（供 01-08 各文档编写使用）:
    - 名称/版本候选、代码规模统计、技术栈、模块结构
    - 接口/路由/功能点、数据库表、关键文件
"""
from __future__ import annotations

import os
import re
import sys
import json
import argparse
import datetime
from collections import defaultdict, Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scwlib import SENSITIVE_DIRS, read_text, write_json, expand_tabs  # noqa

# ---------------------------------------------------------------------------
LANG_BY_EXT = {
    ".java": "Java", ".kt": "Kotlin", ".scala": "Scala", ".groovy": "Groovy",
    ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".vue": "Vue", ".svelte": "Svelte",
    ".py": "Python", ".c": "C", ".h": "C/C++ Header", ".cpp": "C++", ".cc": "C++",
    ".cxx": "C++", ".hpp": "C/C++ Header", ".hh": "C/C++ Header",
    ".cs": "C#", ".go": "Go", ".rs": "Rust", ".php": "PHP", ".rb": "Ruby",
    ".swift": "Swift", ".m": "Objective-C", ".mm": "Objective-C++",
    ".lua": "Lua", ".dart": "Dart", ".sql": "SQL", ".sh": "Shell", ".bash": "Shell",
    ".ps1": "PowerShell", ".bat": "Batch", ".html": "HTML", ".htm": "HTML",
    ".css": "CSS", ".scss": "SCSS", ".less": "Less", ".xml": "XML",
    ".json": "JSON", ".yml": "YAML", ".yaml": "YAML", ".properties": "Properties",
    ".jsp": "JSP", ".ftl": "FreeMarker", ".vm": "Velocity", ".aspx": "ASP.NET",
    ".r": "R", ".jl": "Julia", ".pl": "Perl", ".clj": "Clojure", ".ex": "Elixir",
    ".qml": "QML", ".ui": "Qt UI", ".proto": "Protobuf", ".gradle": "Gradle",
    ".pro": "Qt Project", ".cmake": "CMake",
}

SOURCE_LANGS = {
    "Java", "Kotlin", "Scala", "Groovy", "JavaScript", "TypeScript", "Vue", "Svelte",
    "Python", "C", "C++", "C/C++ Header", "C#", "Go", "Rust", "PHP", "Ruby", "Swift",
    "Objective-C", "Objective-C++", "Lua", "Dart", "SQL", "Shell", "PowerShell",
    "Batch", "HTML", "CSS", "SCSS", "Less", "JSP", "FreeMarker", "Velocity",
    "ASP.NET", "R", "Julia", "Perl", "Clojure", "Elixir", "QML",
}

CODE_EXT = set(LANG_BY_EXT.keys())

FG_RE = re.compile(
    r"spring-boot|spring-boot-starter|spring-cloud|spring-security|spring-authorization-server|"
    r"mybatis|mybatis-plus|hibernate|jpa|"
    r"vue|react|angular|next\.js|nuxt|element-ui|element-plus|ant-design|antd|vant|"
    r"django|flask|fastapi|tornado|scrapy|"
    r"express|koa|nestjs|egg\.js|"
    r"qt|qtwidgets|mfc|duilib|electron|tauri|"
    r"spring-boot-maven-plugin|maven|gradle|"
    r"shiro|sa-token|jwt|jjwt|oauth2|oidc|"
    r"redis|jedis|lettuce|redisson|"
    r"kafka|rocketmq|rabbitmq|activemq|"
    r"elasticsearch|solr|"
    r"netty|grpc|dubbo|feign|"
    r"hutool|lombok|fastjson|jackson|gson|"
    r"numpy|pandas|scikit-learn|sklearn|tensorflow|pytorch|torch|opencv|"
    r"three\.js|echarts|d3\.js|cesium|leaflet|openlayers|mapbox",
    re.I,
)

DB_RE = {
    "MySQL": re.compile(r"mysql", re.I),
    "PostgreSQL": re.compile(r"postgres", re.I),
    "SQLite": re.compile(r"sqlite", re.I),
    "Oracle": re.compile(r"oracle|ojdbc", re.I),
    "SQL Server": re.compile(r"sqlserver|mssql", re.I),
    "达梦 DM": re.compile(r"dm8|dameng|DmDriver|dm\.jdbc", re.I),
    "人大金仓 KingBase": re.compile(r"kingbase", re.I),
    "Redis": re.compile(r"redis", re.I),
    "MongoDB": re.compile(r"mongo", re.I),
    "Elasticsearch": re.compile(r"elasticsearch", re.I),
    "H2": re.compile(r"\bh2\b", re.I),
    "GaussDB": re.compile(r"gaussdb|opengauss", re.I),
}

# 接口/路由抽取（多语言）
ENDPOINT_PATTERNS = [
    re.compile(r"@(RequestMapping|GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping)\s*\(\s*(?:value\s*=\s*)?[\"']([^\"']*)[\"']"),
    re.compile(r"@(Path|GET|POST|PUT|DELETE|PATCH)\s*\(\s*[\"']([^\"']*)[\"']"),
    re.compile(r"\b(?:app|router|server)\.(get|post|put|delete|patch)\s*\(\s*[\"']([^\"']+)[\"']", re.I),
    re.compile(r"path\s*\(\s*[\"']([^\"']+)[\"']\s*,"),
    re.compile(r"@(?:app|router)\.(?:get|post|put|delete|patch)\s*\(\s*[\"']([^\"']+)[\"']", re.I),
]

ROUTE_PATTERNS = [
    re.compile(r"path\s*:\s*[\"']([^\"']+)[\"']"),               # vue-router
    re.compile(r"<Route[^>]*\bpath\s*=\s*[\"']([^\"']+)[\"']"),  # react-router
    re.compile(r"name\s*:\s*[\"']([A-Za-z][\w\-]*)[\"']\s*,\s*component"),
]

TABLE_PATTERNS = [
    re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"\[]?([A-Za-z_][\w]*)", re.I),
    re.compile(r"@TableName\s*\(\s*[\"']([^\"']+)[\"']"),
    re.compile(r"@Table\s*\(\s*name\s*=\s*[\"']([^\"']+)[\"']"),
    re.compile(r"db\.define\s*\(\s*[\"']([^\"']+)[\"']"),
    re.compile(r"model\s+([A-Z]\w+)\s*\{"),
]

MANIFESTS = {
    "pom.xml": "Maven", "build.gradle": "Gradle", "build.gradle.kts": "Gradle",
    "package.json": "npm", "requirements.txt": "pip", "setup.py": "setuptools",
    "pyproject.toml": "poetry/pip", "go.mod": "Go Modules", "Cargo.toml": "Cargo",
    "composer.json": "Composer", "Gemfile": "Bundler", "CMakeLists.txt": "CMake",
}


def flatten(matches):
    """把正则结果（str 或 tuple）统一成字符串列表。"""
    out = []
    for m in matches:
        if isinstance(m, tuple):
            for x in reversed(m):
                if isinstance(x, str) and x:
                    out.append(x)
                    break
        elif isinstance(m, str):
            out.append(m)
    return out


def find_endpoints(content: str, patterns):
    out = []
    for pat in patterns:
        out += flatten(pat.findall(content))
    return out


def is_binary(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            chunk = f.read(4096)
        return b"\x00" in chunk
    except OSError:
        return True


def walk_repo(repo: str, max_file_kb: int):
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SENSITIVE_DIRS and not d.startswith(".git")]
        for fn in files:
            fp = os.path.join(root, fn)
            try:
                if os.path.getsize(fp) > max_file_kb * 1024:
                    continue
            except OSError:
                continue
            yield fp


def collect(repo: str, max_file_kb: int = 2048):
    repo = os.path.abspath(repo)
    lang_files = Counter()
    lang_lines = Counter()
    file_list = []
    manifests = []
    endpoints = []
    routes = []
    tables = set()
    dep_pool = []          # 用于框架/DB 关键字提取
    readme_text = ""
    titles = []
    versions = []
    descs = []

    for fp in walk_repo(repo, max_file_kb):
        rel = os.path.relpath(fp, repo).replace("\\", "/")
        ext = os.path.splitext(fp)[1].lower()
        base = os.path.basename(fp).lower()

        if base in ("readme.md", "readme.txt", "readme") and not readme_text:
            try:
                readme_text = read_text(fp)[:8000]
            except Exception:
                pass

        if ext in CODE_EXT:
            if is_binary(fp):
                continue
            try:
                content = read_text(fp)
            except Exception:
                continue
            n = content.count("\n") + 1
            lang = LANG_BY_EXT[ext]
            lang_files[lang] += 1
            lang_lines[lang] += n
            file_list.append({"path": rel, "lang": lang, "lines": n, "size": os.path.getsize(fp)})
            dep_pool.append(content[:60000])

            lang_lower = lang
            if lang_lower in ("Java", "Kotlin"):
                endpoints += find_endpoints(content, ENDPOINT_PATTERNS[:2])
            if lang_lower in ("JavaScript", "TypeScript", "Vue"):
                endpoints += find_endpoints(content, ENDPOINT_PATTERNS[2:])
                for pat in ROUTE_PATTERNS:
                    routes += flatten(pat.findall(content))
            if lang_lower in ("Python",):
                endpoints += find_endpoints(content, ENDPOINT_PATTERNS[3:5])
            if lang_lower in ("SQL", "Java", "Kotlin", "JavaScript", "TypeScript", "Python", "C#"):
                for pat in TABLE_PATTERNS:
                    for m in flatten(pat.findall(content)):
                        if 2 <= len(m) <= 64:
                            tables.add(m)

        if base in MANIFESTS:
            manifests.append({"name": base, "type": MANIFESTS[base], "path": rel})
            try:
                mtext = read_text(fp)
            except Exception:
                mtext = ""
            dep_pool.append(mtext[:30000])
            if base == "package.json":
                try:
                    pj = json.loads(mtext)
                    if pj.get("name"):
                        titles.append(pj["name"])
                    if pj.get("description"):
                        descs.append(pj["description"])
                    if pj.get("version"):
                        versions.append(str(pj["version"]))
                    dep_pool.append(" ".join(list(pj.get("dependencies", {}).keys())))
                    dep_pool.append(" ".join(list(pj.get("devDependencies", {}).keys())))
                except Exception:
                    pass
            if base == "pom.xml":
                for tag in ("name", "description", "artifactId"):
                    m = re.search(rf"<{tag}>\s*([^<]+?)\s*</{tag}>", mtext)
                    if not m:
                        continue
                    if tag == "name":
                        titles.append(m.group(1))
                    elif tag == "description":
                        descs.append(m.group(1))
                    else:
                        dep_pool.append(m.group(1))
                mv = re.search(r"<version>\s*([^<]+?)\s*</version>", mtext)
                if mv:
                    versions.append(mv.group(1))
            if base in ("setup.py", "pyproject.toml"):
                m = re.search(r"(?:name\s*=|^\s*name\s*=)\s*[\"']([^\"']+)[\"']", mtext, re.M)
                if m:
                    titles.append(m.group(1))
                m = re.search(r"(?:description\s*=)\s*[\"']([^\"']+)[\"']", mtext)
                if m:
                    descs.append(m.group(1))

        if base in ("index.html", "index.htm"):
            try:
                htext = read_text(fp)
                m = re.search(r"<title>\s*([^<]+?)\s*</title>", htext, re.I)
                if m:
                    titles.append(m.group(1))
            except Exception:
                pass

    blob = "\n".join(dep_pool)
    frameworks = sorted({m.group(0).lower() for m in FG_RE.finditer(blob)})

    databases = [name for name, rx in DB_RE.items() if rx.search(blob)]

    # 模块结构（一级/二级目录）
    top_dirs = []
    for d in sorted(os.listdir(repo)):
        p = os.path.join(repo, d)
        if os.path.isdir(p) and d not in SENSITIVE_DIRS and not d.startswith("."):
            sub = [s for s in sorted(os.listdir(p)) if os.path.isdir(os.path.join(p, s)) and s not in SENSITIVE_DIRS][:12]
            top_dirs.append({"name": d, "subdirs": sub})

    # 名称候选
    name_cands = []
    for t in titles + descs:
        t = t.strip()
        if 1 < len(t) <= 60 and t not in name_cands:
            name_cands.append(t)
    dirname = os.path.basename(repo.rstrip("\\/"))
    if dirname and dirname not in name_cands:
        name_cands.insert(0, dirname)

    norm_versions = []
    for v in versions + ["V1.0"]:
        v = str(v).strip()
        if re.match(r"^[vV]?\d+(\.\d+)*", v) and v not in norm_versions:
            norm_versions.append(v if v.lower().startswith("v") else "V" + v)

    langs_sorted = lang_lines.most_common()
    total_lines = sum(lang_lines.values())
    primary_lang = langs_sorted[0][0] if langs_sorted else ""

    return {
        "repo": repo,
        "scan_time": datetime.datetime.now().isoformat(timespec="seconds"),
        "dirname": dirname,
        "name_candidates": name_cands[:12],
        "version_candidates": norm_versions[:6],
        "description_candidates": [d.strip() for d in descs if d.strip()][:6],
        "code_stats": {
            "total_files": len(file_list),
            "total_lines": total_lines,
            "primary_language": primary_lang,
            "by_language": [{"lang": l, "files": lang_files[l], "lines": n} for l, n in langs_sorted],
            "est_source_lines_for_doc": total_lines,
        },
        "tech_stack": {
            "languages": [l for l, _ in langs_sorted],
            "frameworks": frameworks[:60],
            "databases": databases,
            "build_tools": [m["type"] for m in manifests],
        },
        "manifests": manifests,
        "structure": {"top_dirs": top_dirs},
        "features": {
            "api_endpoints": sorted({"/" + e.strip("/") for e in endpoints if e})[:400],
            "frontend_routes": sorted({r for r in routes if r.startswith("/")})[:200],
        },
        "database_tables": sorted(tables)[:200],
        "readme_excerpt": readme_text[:4000],
        "largest_files": sorted(file_list, key=lambda x: -x["lines"])[:40],
        "file_list_sample": file_list[:200],
    }


def main():
    ap = argparse.ArgumentParser(description="采集源系统工程信息")
    ap.add_argument("--repo", required=True, help="源工程根目录")
    ap.add_argument("--out", default="project_info.json", help="输出 JSON 路径")
    ap.add_argument("--max-file-kb", type=int, default=2048, help="单文件大小上限(KB)")
    args = ap.parse_args()

    info = collect(args.repo, args.max_file_kb)
    write_json(args.out, info)
    cs = info["code_stats"]
    print(f"[OK] 采集完成 -> {args.out}")
    print(f"     工程: {info['dirname']}  文件 {cs['total_files']} 个, 代码 {cs['total_lines']} 行")
    print(f"     主语言: {cs['primary_language']}  语言分布: "
          + ", ".join(f"{x['lang']}:{x['lines']}" for x in cs["by_language"][:5]))
    print(f"     框架: {', '.join(info['tech_stack']['frameworks'][:10]) or '—'}")
    print(f"     数据库: {', '.join(info['tech_stack']['databases']) or '—'}")
    print(f"     接口: {len(info['features']['api_endpoints'])}  前端路由: {len(info['features']['frontend_routes'])}  表: {len(info['database_tables'])}")
    print(f"     名称候选: {info['name_candidates'][:4]}")


if __name__ == "__main__":
    main()
