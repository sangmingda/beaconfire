"""在受限环境里直接抓取 wheel 并解包到本地库目录（不走 pip 解析器）。

背景：本机 pip 在当前沙箱里会长时间空转（`pip install` 卡在解析阶段），
但到 PyPI 的 HTTPS 直连是通的（0.2s 级）。因此这里用 PyPI JSON API 取
元数据、按 wheel 标签挑选文件、解包到 `--target` 目录，行为等价于
`pip install --no-deps`，再由调用方按需递归补齐缺失依赖。

用法：
    python tools/fetch_wheels.py --target .pylibs fastapi uvicorn sqlalchemy
    python tools/fetch_wheels.py --target .pylibs --from-txt requirements.txt
    python tools/fetch_wheels.py --target .pylibs --probe fastapi,uvicorn   # 只检查 import
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

INDEX = "https://pypi.org/pypi/{name}/json"
CACHE = Path(__file__).resolve().parent / ".wheel-cache"
PURE_TAGS = ("py3-none-any", "py2.py3-none-any")
CP_TAGS = ("cp312-cp312-win_amd64", "cp312-cp312-win32", "cp312-abi3-win_amd64")
MAX_MAJOR_JUMP = 0


def _get_json(name: str) -> dict:
    with urllib.request.urlopen(INDEX.format(name=name), timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _ver_key(text: str) -> tuple:
    parts = re.split(r"[._-]", text)
    key = []
    for part in parts:
        key.append((0, int(part)) if part.isdigit() else (1, part))
    return tuple(key)


def _is_prerelease(version: str) -> bool:
    return bool(re.search(r"(a|b|rc|dev|alpha|beta|pre)\d", version.lower()))


def _pick(name: str, spec: str | None) -> tuple[str, str]:
    """返回 (版本, wheel 下载地址)。"""
    meta = _get_json(name)
    if spec:
        candidates = [v for v in meta["releases"] if _match_spec(v, spec)]
    else:
        candidates = [v for v in meta["releases"]]
    candidates = [v for v in candidates if meta["releases"][v] and not _is_prerelease(v)]
    for version in sorted(candidates, key=_ver_key, reverse=True):
        files = meta["releases"][version]
        for table in (PURE_TAGS, CP_TAGS):
            for tag in table:
                for item in files:
                    if item["packagetype"] != "bdist_wheel":
                        continue
                    if tag in item["filename"]:
                        return version, item["url"]
    raise SystemExit(f"没有可用的 wheel：{name}{spec or ''}")


def _match_spec(version: str, spec: str) -> bool:
    spec = spec.strip()
    if not spec:
        return True
    for piece in spec.split(","):
        piece = piece.strip()
        m = re.match(r"^(>=|<=|==|~=|>|<)\s*([0-9a-zA-Z.]+)$", piece)
        if not m:
            continue
        op, want = m.groups()
        left, right = _ver_key(version), _ver_key(want)
        ok = {
            ">=": left >= right,
            "<=": left <= right,
            "==": left == right,
            ">": left > right,
            "<": left < right,
            "~=": left >= right,
        }[op]
        if not ok:
            return False
    return True


def _fetch(url: str, name: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    target = CACHE / url.rsplit("/", 1)[-1]
    if target.exists() and target.stat().st_size > 0:
        return target
    with urllib.request.urlopen(url, timeout=60) as resp:
        target.write_bytes(resp.read())
    return target


def install(name: str, spec: str | None, target: Path) -> str:
    version, url = _pick(name, spec)
    wheel = _fetch(url, name)
    with zipfile.ZipFile(wheel) as zf:
        for member in zf.namelist():
            if member.endswith("/"):
                continue
            # dist-info 里的 entry_points.txt 是插件发现的关键（pytest / coverage 等
            # 都靠它注册），早先只解 METADATA 会把 plugin 静默丢掉。
            zf.extract(member, target)
    return f"{name}=={version}"


def parse_requirements(path: Path) -> list[tuple[str, str | None]]:
    out: list[tuple[str, str | None]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#")[0].strip()
        if not line or line.startswith("-"):
            continue
        m = re.match(r"^([A-Za-z0-9_.\-]+)\s*(.*)$", line)
        if m:
            out.append((m.group(1), m.group(2) or None))
    return out


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def installed_dists(target: Path) -> dict[str, str]:
    """读取 target 下已解包 dist 的 name → version。"""
    found: dict[str, str] = {}
    for meta in target.glob("*.dist-info/METADATA"):
        name, version = None, None
        with meta.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("Name: "):
                    name = line[6:].strip()
                elif line.startswith("Version: "):
                    version = line[9:].strip()
                elif not line.strip():
                    break
        if name:
            found[_norm(name)] = version or ""
    return found


def _requires(target: Path, name: str) -> list[tuple[str, str | None]]:
    """解析某个已装 dist 的 Requires-Dist，过滤掉 extras 与不适用标记。"""
    try:
        from pip._vendor.packaging.requirements import Requirement
        from pip._vendor.packaging.markers import default_environment
    except Exception:  # pragma: no cover - 无 pip 时退化为朴素解析
        Requirement = None  # type: ignore[assignment]
    env = None
    if Requirement is not None:
        env = default_environment()
        env["extra"] = ""
    out: list[tuple[str, str | None]] = []
    for meta in target.glob("*.dist-info/METADATA"):
        text = meta.read_text(encoding="utf-8", errors="replace")
        header = text.split("\n\n", 1)[0]
        dist = ""
        for line in header.splitlines():
            if line.startswith("Name: "):
                dist = _norm(line[6:].strip())
                break
        if dist != _norm(name):
            continue
        for line in header.splitlines():
            if not line.startswith("Requires-Dist: "):
                continue
            raw = line[len("Requires-Dist: "):].strip()
            if Requirement is not None and env is not None:
                try:
                    req = Requirement(raw)
                    if req.marker is not None and not req.marker.evaluate(env):
                        continue
                    out.append((req.name, str(req.specifier) or None))
                    continue
                except Exception:
                    pass
            plain = raw.split(";")[0].strip()
            m = re.match(r"^([A-Za-z0-9_.\-]+)\s*(.*)$", plain)
            if m:
                out.append((m.group(1), m.group(2) or None))
    return out


def install_closure(specs: list[tuple[str, str | None]], target: Path) -> None:
    """按依赖闭包递归补装，直到没有新的发行包。"""
    done: set[str] = set()
    queue = list(specs)
    while queue:
        name, spec = queue.pop(0)
        key = _norm(name)
        if key in done:
            continue
        have = installed_dists(target)
        if key in have and _match_spec(have[key], spec or ""):
            done.add(key)
        else:
            print("installed", install(name, spec, target))
            done.add(key)
        for dep_name, dep_spec in _requires(target, name):
            if _norm(dep_name) not in done:
                queue.append((dep_name, dep_spec))


def repair_dist_info(target: Path) -> None:
    """按已装版本重新下载 wheel，只补解 dist-info 成员。

    旧版本安装器只保留 METADATA，丢掉了 entry_points.txt，导致 pytest 插件
    （pytest-asyncio / coverage 等）不被发现。这里按精确版本回补。
    """
    for meta in sorted(target.glob("*.dist-info/METADATA")):
        header = meta.read_text(encoding="utf-8", errors="replace")
        name = version = None
        for line in header.splitlines():
            if line.startswith("Name: "):
                name = line[len("Name: "):].strip()
            elif line.startswith("Version: "):
                version = line[len("Version: "):].strip()
            elif not line.strip():
                break
        if not name or not version:
            continue
        try:
            _, url = _pick(name, f"=={version}")
        except Exception as exc:  # 网络或版本已下架
            print("skip", name, version, exc)
            continue
        wheel = _fetch(url, name)
        with zipfile.ZipFile(wheel) as zf:
            for member in zf.namelist():
                if ".dist-info/" in member and not member.endswith("/"):
                    zf.extract(member, target)
        print("repaired", f"{name}=={version}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("packages", nargs="*")
    parser.add_argument("--target", required=True)
    parser.add_argument("--from-txt")
    parser.add_argument("--repair-dist-info", action="store_true")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    target.mkdir(parents=True, exist_ok=True)
    if args.repair_dist_info:
        repair_dist_info(target)
        return
    specs: list[tuple[str, str | None]] = [(p, None) for p in args.packages]
    if args.from_txt:
        specs += parse_requirements(Path(args.from_txt))
    install_closure(specs, target)



if __name__ == "__main__":
    sys.exit(main())
