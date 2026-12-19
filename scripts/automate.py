#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""壓縮鍛造坊 ArchiveForge Pro by LightSalt 一鍵自動化流水線。

一個指令完成：環境/引擎偵測 → 全部測試 → 同步交付版與倉庫版 →
產生交付 zip＋SHA-256 校驗檔 → 上載清單 manifest → 合併報告。
任何一步失敗即停低、寫明邊步出事、exit code 非零，唔會扮成功。

用法：
  python3 scripts/automate.py              # 全流程
  python3 scripts/automate.py --no-install # 唔自動裝依賴（CI 用）
  python3 scripts/automate.py release --bump patch [--dry-run]
  python3 scripts/automate.py release --check

唔會掂 GitHub 帳號、唔會上載、唔會打 tag、唔會發布。
"""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, os, platform, re, shutil
import subprocess, sys, zipfile
from datetime import datetime, timezone
from pathlib import Path

EXCLUDE_DIRS = {".venv", ".venv-test", ".git", "__pycache__", "dist", "build", ".pytest_cache"}
REQUIRED_MODULES = ["py7zr", "pyzipper", "zstandard", "brotli", "lz4"]
EXTERNAL_ENGINES = ["7z", "7zz", "bsdtar", "unrar", "zstd"]


def find_source_root() -> Path:
    """倉庫版係 canonical source；獨立 clone 時用自己所在目錄。"""
    here = Path(__file__).resolve().parent.parent
    candidates = [Path.home() / "workspace" / "ArchiveForgePro-repo", here]
    for c in candidates:
        if (c / "archiveforge_core.py").exists():
            return c
    return here


ROOT = find_source_root()
DELIVERY = Path.home() / "workspace" / "your_files" / "ArchiveForgePro"
DIST = ROOT / "dist"


def version() -> str:
    m = re.search(r'^VERSION = "([^"]+)"', (ROOT / "archiveforge_core.py").read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else "0.0.0"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def iter_files(base: Path, include_github: bool = True):
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(base)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if not include_github and rel.parts and rel.parts[0] == ".github":
            continue
        if p.is_file() and not p.is_symlink():
            yield p, rel


class Pipeline:
    def __init__(self):
        self.steps = []          # (名稱, 成功?, 詳情)
        self.failed = None

    def step(self, name, fn):
        if self.failed:
            self.steps.append((name, None, "因前一步失敗而跳過"))
            return None
        try:
            detail = fn()
            self.steps.append((name, True, detail or ""))
            print(f"[OK] {name} {detail or ''}")
            return detail
        except Exception as e:
            self.failed = name
            self.steps.append((name, False, f"{type(e).__name__}: {e}"))
            print(f"[FAIL] {name}: {e}", file=sys.stderr)
            return None


def ensure_env(no_install: bool) -> str:
    missing = [m for m in REQUIRED_MODULES if importlib.util.find_spec(m) is None]
    engines = {e: shutil.which(e) for e in EXTERNAL_ENGINES}
    info = (f"Python {platform.python_version()}（{platform.system()} {platform.machine()}）；"
            f"外部引擎：" + "、".join(f"{k}={'有' if v else '冇'}" for k, v in engines.items()))
    if not missing:
        return info + "；依賴齊全（" + "、".join(REQUIRED_MODULES) + "）"
    if no_install:
        raise RuntimeError(f"缺少依賴 {missing}，而 --no-install 已設定；請先 pip install -r requirements.txt")
    if os.environ.get("AF_AUTOMATE_REEXEC"):
        raise RuntimeError(f"venv 內仍然缺少依賴 {missing}，安裝可能失敗，請檢查網絡後重跑")
    venv = ROOT / ".venv"
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not py.exists():
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    print(f"自動安裝依賴到 {venv}：{missing}")
    subprocess.run([str(py), "-m", "pip", "install", "--quiet", "-r", str(ROOT / "requirements.txt")], check=True)
    os.environ["AF_AUTOMATE_REEXEC"] = "1"
    os.execv(str(py), [str(py), str(Path(__file__).resolve())] + sys.argv[1:])
    return info  # 不會到達


def run_tests() -> str:
    r = subprocess.run([sys.executable, str(ROOT / "test_archiveforge.py")],
                       capture_output=True, text=True, cwd=ROOT, timeout=1800)
    m = re.search(r"=== (\d+) passed, (\d+) failed ===", r.stdout)
    passed, failed = (int(m.group(1)), int(m.group(2))) if m else (0, 1)
    tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-5:])
    if r.returncode != 0 or failed:
        raise RuntimeError(f"測試失敗（PASS {passed}／FAIL {failed}，exit {r.returncode}）：\n{tail}")
    return f"{passed} 項全通過"


def sync_delivery() -> str:
    if not DELIVERY.exists() or DELIVERY.resolve() == ROOT.resolve():
        return "冇交付版目錄（獨立 clone 模式），跳過同步"
    n = 0
    for p, rel in iter_files(ROOT, include_github=False):
        dest = DELIVERY / rel
        if not dest.exists() or sha256_file(p) != sha256_file(dest):
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest)
            n += 1
    return f"倉庫版 → 交付版（{DELIVERY}），更新 {n} 個檔案（.github 只留倉庫版）"


def build_zip() -> str:
    DIST.mkdir(exist_ok=True)
    ver = version()
    zpath = DIST / f"ArchiveForgePro-{ver}.zip"
    files = list(iter_files(ROOT, include_github=False))
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p, rel in files:
            z.write(p, f"ArchiveForgePro/{rel.as_posix()}")
    digest = sha256_file(zpath)
    (DIST / f"ArchiveForgePro-{ver}.zip.sha256").write_text(
        f"{digest}  ArchiveForgePro-{ver}.zip\n", encoding="utf-8")
    # 同步更新 your_files 交付 zip（Kenny 慣常攞檔位置）
    legacy = Path.home() / "workspace" / "your_files" / "ArchiveForgePro.zip"
    if legacy.parent.exists():
        shutil.copy2(zpath, legacy)
        (legacy.parent / "ArchiveForgePro.zip.sha256").write_text(
            f"{digest}  ArchiveForgePro.zip\n", encoding="utf-8")
    return f"{zpath}（{zpath.stat().st_size:,} bytes，{len(files)} 檔）SHA-256 {digest[:16]}…"


def build_manifest() -> str:
    DIST.mkdir(exist_ok=True)
    uploadable, separate = [], []
    for p, rel in iter_files(ROOT, include_github=True):
        entry = {"path": rel.as_posix(), "size": p.stat().st_size, "sha256": sha256_file(p)}
        if rel.parts[0] == ".github":
            entry["reason"] = "GitHub workflow 檔案：連接器無 workflow 權限，須帳號擁有人放入一次或經已授權嘅 git push"
            separate.append(entry)
            continue
        try:
            p.read_text(encoding="utf-8")
            uploadable.append(entry)
        except (UnicodeDecodeError, ValueError):
            entry["reason"] = "二進制檔案：snapshot 上載只支援 UTF-8，須經 git push 或 GitHub 網頁上載"
            separate.append(entry)
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "version": version(),
        "source_root": str(ROOT),
        "uploadable_utf8": uploadable,
        "separate_handling": separate,
        "excluded": "dist/、build/、.venv/、__pycache__/ 係產生檔或本機環境，唔上載",
    }
    (DIST / "upload-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (DIST / "upload-manifest.txt").write_text(
        "\n".join(e["path"] for e in uploadable) + "\n", encoding="utf-8")
    return f"可直接上載 {len(uploadable)} 個 UTF-8 檔；需另行處理 {len(separate)} 個（見 manifest 原因）"


def write_report(pipe: Pipeline) -> Path:
    DIST.mkdir(exist_ok=True)
    ver = version()
    ok = pipe.failed is None
    lines = [
        f"# 壓縮鍛造坊 ArchiveForge Pro by LightSalt 自動化合併報告（v{ver}）",
        "",
        f"產生時間：{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M %Z')}",
        f"結果：{'✅ 全流程成功' if ok else '❌ 喺「' + pipe.failed + '」一步失敗，已停低，唔會扮成功'}",
        "",
        "## 步驟結果",
    ]
    for name, success, detail in pipe.steps:
        mark = "✅" if success else ("❌" if success is False else "⏭️")
        lines.append(f"- {mark} **{name}**：{detail}")
    lines += [
        "",
        "## 產出檔案",
        f"- 交付 zip：`dist/ArchiveForgePro-{ver}.zip` ＋ `.sha256` 校驗檔（同時更新 `~/workspace/your_files/ArchiveForgePro.zip`）",
        "- 上載清單：`dist/upload-manifest.json`（連每個檔 SHA-256）同 `dist/upload-manifest.txt`（純路徑清單）",
        "- 本報告：`dist/AUTOMATION-REPORT.md`",
        "",
        "## 下一步",
        "- GitHub 倉庫授權完成後：按 manifest 上載 UTF-8 檔；workflow 同 icon.png 按 manifest 標示嘅原因另行處理一次，之後 push main 自動測試、打 v* tag 自動四平台打包＋Release。",
        "- 詳見 AUTOMATION.md。",
        "",
    ]
    path = DIST / "AUTOMATION-REPORT.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def bump_version(kind: str) -> str:
    major, minor, patch = (int(x) for x in version().split("."))
    if kind == "major":
        major, minor, patch = major + 1, 0, 0
    elif kind == "minor":
        minor, patch = minor + 1, 0
    else:
        patch += 1
    return f"{major}.{minor}.{patch}"


VERSION_FILES = ["archiveforge_core.py", "archiveforge.py", "README.md", "README_EN.md", "格式支援表.md", "VERSION"]


def release_check() -> list[str]:
    items = []
    items.append(f"目前版本：v{version()}")
    r = subprocess.run([sys.executable, str(ROOT / "test_archiveforge.py")],
                       capture_output=True, text=True, cwd=ROOT, timeout=1800)
    items.append(f"測試：{'✅ 全通過' if r.returncode == 0 else '❌ 有失敗，唔好打 tag'}")
    if (ROOT / ".git").exists():
        s = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"],
                           capture_output=True, text=True)
        items.append("工作區：" + ("✅ 乾淨" if not s.stdout.strip() else "⚠️ 有未提交改動，打 tag 前請先提交"))
    else:
        items.append("工作區：⚠️ 本機未有 .git（倉庫未建立／未 clone），打 tag 要喺 GitHub 倉庫做")
    items.append("CHANGELOG：確認新版本條目已填好（唔好留草稿字眼）")
    items.append("打 tag 指令（授權後先做，本腳本唔會代打）：git tag v<版本> && git push origin v<版本>")
    return items


def release(bump: str, dry_run: bool) -> int:
    old, new = version(), bump_version(bump)
    print(f"版本遞增（{bump}）：v{old} → v{new}" + ("（dry-run，唔會改檔）" if dry_run else ""))
    for name in VERSION_FILES:
        p = ROOT / name
        if not p.exists():
            continue
        text = p.read_text(encoding="utf-8")
        if old in text:
            print(f"  {'[dry-run] ' if dry_run else ''}更新 {name}")
            if not dry_run:
                p.write_text(text.replace(old, new), encoding="utf-8")
    today = datetime.now().astimezone().strftime("%Y-%m-%d")
    entry = (f"## v{new}（{today}）\n\n- （草稿：請填寫今版改動）\n\n")
    changelog = ROOT / "CHANGELOG.md"
    print(f"  {'[dry-run] ' if dry_run else ''}CHANGELOG.md 加 v{new} 條目草稿")
    if not dry_run:
        old_text = changelog.read_text(encoding="utf-8") if changelog.exists() else "# 更新紀錄（CHANGELOG）\n\n"
        head, _, rest = old_text.partition("\n\n")
        changelog.write_text(head + "\n\n" + entry + rest, encoding="utf-8")
        sync_delivery()
    print("\n打 tag 前檢查清單：")
    for item in release_check():
        print(f"  - {item}")
    print("\n本腳本唔會打 tag、唔會發布；確認清單後先手動打 tag 觸發 Actions 自動打包＋Release。")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="壓縮鍛造坊 ArchiveForge Pro by LightSalt 一鍵自動化流水線")
    ap.add_argument("--no-install", action="store_true", help="唔自動安裝缺少嘅依賴")
    sub = ap.add_subparsers(dest="cmd")
    rel = sub.add_parser("release", help="版本與發布自動化")
    rel.add_argument("--bump", choices=["patch", "minor", "major"], default="patch")
    rel.add_argument("--dry-run", action="store_true")
    rel.add_argument("--check", action="store_true", help="只做打 tag 前檢查")
    args = ap.parse_args()

    if args.cmd == "release":
        if args.check:
            print("打 tag 前檢查清單：")
            for item in release_check():
                print(f"  - {item}")
            return 0
        return release(args.bump, args.dry_run)

    pipe = Pipeline()
    pipe.step("環境／引擎偵測", lambda: ensure_env(args.no_install))
    pipe.step("全部自動測試", run_tests)
    pipe.step("同步交付版與倉庫版", sync_delivery)
    pipe.step("產生交付 zip＋SHA-256", build_zip)
    pipe.step("產生上載清單 manifest", build_manifest)
    report = write_report(pipe)
    print(f"\n合併報告：{report}")
    if pipe.failed:
        print(f"❌ 流水線喺「{pipe.failed}」失敗，已停低。詳見報告。", file=sys.stderr)
        return 1
    print("✅ 全流程成功。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
