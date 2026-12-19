#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""壓縮鍛造坊 ArchiveForge Pro by LightSalt 自動測試：逐格式壓縮→列出→測試→解壓→SHA-256 比對 + 安全/分割/parity/CLI。"""
import os, random, shutil, subprocess, sys, tempfile, threading, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import archiveforge_core as core

PASS, FAIL = [], []
def check(name, fn):
    try:
        fn(); PASS.append(name); print(f"PASS {name}")
    except Exception as e:
        FAIL.append((name, repr(e))); print(f"FAIL {name}: {e!r}")

def tree_hashes(root):
    root = Path(root)
    return {p.relative_to(root).as_posix(): core.sha256_file(p)
            for p in sorted(root.rglob("*")) if p.is_file()}

def main():
    td = Path(tempfile.mkdtemp(prefix="af-test-"))
    src = td / "資料夾"
    (src / "巢狀" / "深層").mkdir(parents=True)
    (src / "空資料夾").mkdir()
    (src / "中文檔名.txt").write_text("你好，ArchiveForge！\n" * 500, encoding="utf-8")
    (src / "巢狀" / "深層" / "data.bin").write_bytes(os.urandom(300_000))
    (src / "photo.jpg").write_bytes(b"\xff\xd8\xff\xe0" + os.urandom(200_000))   # 已壓縮樣本
    (src / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + os.urandom(200_000))
    (src / ".hidden.txt").write_text("hidden", encoding="utf-8")
    big = td / "big.bin"; big.write_bytes((b"ArchiveForge0123456789" * 1024 * 1024)[:24 * 1024 * 1024])  # 24MB
    orig = tree_hashes(src)

    def roundtrip(fmt, ext, inputs=None, expect=None, **kw):
        out = td / f"out.{ext}"
        core.compress(inputs or [str(src)], out, fmt=fmt, **kw)
        items = core.list_archive(out, password=kw.get("password"))
        assert items, "list empty"
        assert core.test_archive(out, password=kw.get("password"))["ok"]
        dest = td / f"ext-{ext.replace('.','_')}"
        core.extract(out, dest, password=kw.get("password"), overwrite_policy="overwrite")
        got = tree_hashes(dest)
        exp = expect if expect is not None else {f"資料夾/{k}": v for k, v in orig.items()}
        assert got == exp, f"hash mismatch {set(got)^set(exp)}"
    for fmt, ext, kw in [("zip", "zip", {}), ("zip", "zip-lzma.zip", {"method": "lzma"}),
                         ("zip", "zip-store.zip", {"method": "store"}),
                         ("7z", "7z", {}),
                         ("7z", "7z-zstd.7z", {"method": "zstd"}), ("7z", "7z-brotli.7z", {"method": "brotli"}),
                         ("tar", "tar", {}), ("tar.gz", "tar.gz", {}), ("tar.bz2", "tar.bz2", {}),
                         ("tar.xz", "tar.xz", {}), ("tar.zst", "tar.zst", {})]:
        check(f"roundtrip {ext}", lambda f=fmt, e=ext, k=kw: roundtrip(f, e, **k))
    def ppmd_policy():
        # 回歸：內置 py7zr/pyppmd PPMd 建立實測寫出損壞檔甚至 segfault，已停用。
        # 有外部 7z/7zz/7za → 經外部引擎 roundtrip；冇 → 誠實報錯、唔 crash、唔留半成品。
        out = td / "7z-ppmd.7z"
        if core._sevenzip_exe():
            roundtrip("7z", "7z-ppmd.7z", method="ppmd")
        else:
            for _ in range(3):  # 重複呼叫都只報錯，唔 crash（舊引擎間歇 segfault）
                try:
                    core.compress([str(src)], out, fmt="7z", method="ppmd")
                    raise AssertionError("冇外部引擎時 PPMd 建立應該誠實報錯")
                except core.ArchiveError as e:
                    assert "PPMd" in str(e) and "LZMA2" in str(e), str(e)
                assert not out.exists(), "報錯後唔應留低半成品檔"
        # 防禦層：_seven_filters 永不回傳 PPMd filter
        try:
            core._seven_filters("ppmd", 6, None)
            raise AssertionError("_seven_filters 唔應容許 ppmd")
        except core.ArchiveError:
            pass
        assert core.detect_engines()["ppmd_create"] == bool(core._sevenzip_exe())
    check("PPMd 建立政策（外部引擎/誠實報錯/唔crash）", ppmd_policy)
    for fmt in ["gz", "bz2", "xz", "lzma", "zst", "br", "lz4"]:
        def single(f=fmt):
            out = td / f"big.bin.{f}"
            core.compress([str(big)], out, fmt=f)
            assert core.test_archive(out)["ok"]
            dest = td / f"single-{f}"; core.extract(out, dest, overwrite_policy="overwrite")
            assert core.sha256_file(dest / "big.bin") == core.sha256_file(big)
        check(f"single {fmt} 24MB", single)
    check("zip container docx list", lambda: (
        core.compress([str(src / "中文檔名.txt")], td / "a.docx", fmt="zip"),
        (_ for _ in ()).throw(AssertionError()) if not core.list_archive(td / "a.docx") else None))
    # 加密
    def enc7z():
        out = td / "enc.7z"
        core.compress([str(src)], out, fmt="7z", password="Test-Pass-123!", header_encryption=True)
        try:
            names = [i["name"] for i in core.list_archive(out)]
            assert not any("中文" in n for n in names), f"檔名加密失效 {names}"
        except core.ArchiveError:
            pass  # 無密碼列唔到 = 正確
        assert core.list_archive(out, password="Test-Pass-123!")
        try:
            core.extract(out, td / "enc-bad", password="wrong", overwrite_policy="overwrite")
            raise AssertionError("錯密碼應該失敗")
        except core.ArchiveError:
            pass
        core.extract(out, td / "enc-ok", password="Test-Pass-123!", overwrite_policy="overwrite")
        assert tree_hashes(td / "enc-ok") == {f"資料夾/{k}": v for k, v in orig.items()}
    check("7z AES+檔名加密+錯密碼", enc7z)
    def enczip():
        out = td / "enc.zip"
        core.compress([str(src)], out, fmt="zip", password="Test-Pass-123!")
        try:
            core.extract(out, td / "enczip-bad", password="wrong", overwrite_policy="overwrite")
            raise AssertionError("錯密碼應該失敗")
        except core.ArchiveError:
            pass
        core.extract(out, td / "enczip-ok", password="Test-Pass-123!", overwrite_policy="overwrite")
        assert tree_hashes(td / "enczip-ok") == {f"資料夾/{k}": v for k, v in orig.items()}
    check("zip AES 加密+錯密碼", enczip)
    check("RAR 建立明確拒絕", lambda: _raises(lambda: core.compress([str(src)], td / "x.rar", fmt="rar")))
    check("RAR 解壓無引擎誠實報錯", lambda: _raises(lambda: core.list_archive(_fake(td, "x.rar"))))
    # 分割/合併/parity
    def split_join_parity():
        out = td / "split.zip"
        r = core.compress([str(big)], out, fmt="zip", level=0, method="store", split_size=2 * 1024 * 1024)
        parts = [Path(p) for p in r["parts"]]
        assert len(parts) > 3 and not out.exists()
        par = core.parity_create(parts)
        victim = parts[1]; saved = victim.read_bytes(); victim.unlink()
        res = core.parity_recover(par)
        assert res["sha256_ok"] and victim.read_bytes() == saved
        joined = core.join_files(parts[0], td / "joined.zip")
        core.extract(joined, td / "split-ext", overwrite_policy="overwrite")
        assert core.sha256_file(td / "split-ext" / "big.bin") == core.sha256_file(big)
    check("分割→parity復原→合併→解壓", split_join_parity)
    # 安全
    def zip_slip():
        evil = td / "evil.zip"
        with zipfile.ZipFile(evil, "w") as z:
            z.writestr("../evil.txt", "pwned"); z.writestr("/abs.txt", "pwned")
        try:
            core.extract(evil, td / "evil-out", overwrite_policy="overwrite")
            raise AssertionError("路徑穿越應該被攔截")
        except core.UnsafeArchiveError:
            pass
        assert not (td / "evil.txt").exists()
    check("Zip Slip 路徑穿越攔截", zip_slip)
    def bomb():
        out = td / "bomb.zip"
        core.compress([str(big)], out, fmt="zip", level=9)
        try:
            core.extract(out, td / "bomb-out", overwrite_policy="overwrite", max_total_size=1024)
            raise AssertionError("炸彈上限應該攔截")
        except core.UnsafeArchiveError:
            pass
    check("解壓炸彈上限", bomb)
    def overwrite_policies():
        out = td / "ow.zip"; core.compress([str(src / "中文檔名.txt")], out, fmt="zip")
        dest = td / "ow"; dest.mkdir(); (dest / "中文檔名.txt").write_text("old")
        r = core.extract(out, dest, overwrite_policy="skip"); assert r["skipped"]
        assert (dest / "中文檔名.txt").read_text() == "old"
        core.extract(out, dest, overwrite_policy="rename")
        assert (dest / "中文檔名 (2).txt").exists()
        core.extract(out, dest, overwrite_policy="overwrite")
        assert "ArchiveForge" in (dest / "中文檔名.txt").read_text(encoding="utf-8")
    check("覆寫政策 skip/rename/overwrite", overwrite_policies)
    def exclude_rules():
        out = td / "ex.zip"
        core.compress([str(src)], out, fmt="zip", exclude=["*.mp4", "*.jpg"], hidden=False)
        names = [i["name"] for i in core.list_archive(out)]
        assert not any(n.endswith((".mp4", ".jpg")) or ".hidden" in n for n in names), names
    check("排除規則+隱藏檔開關", exclude_rules)
    def convert_modify():
        z = td / "c.zip"; core.compress([str(src)], z, fmt="zip")
        s = td / "c.7z"; core.convert_archive(z, s, fmt="7z")
        core.extract(s, td / "c-ext", overwrite_policy="overwrite")
        assert tree_hashes(td / "c-ext") == {f"資料夾/{k}": v for k, v in orig.items()}
        extra = td / "extra.txt"; extra.write_text("extra")
        core.modify_archive(z, add=[str(extra)])
        assert any(i["name"] == "extra.txt" for i in core.list_archive(z))
        core.modify_archive(z, rename={"extra.txt": "renamed.txt"})
        assert any(i["name"] == "renamed.txt" for i in core.list_archive(z))
        core.modify_archive(z, remove=["renamed.txt"])
        assert not any(i["name"] == "renamed.txt" for i in core.list_archive(z))
    check("格式轉換+加入/改名/移除", convert_modify)
    def checksum_dup_bench_pw():
        cs = core.checksum_create([big, src / "中文檔名.txt"], td / "sums.sha256")
        # 校驗檔以檔名為準，放同目錄驗證 big
        cs2 = core.checksum_create([big], td / "big.sha256")
        assert all(r["ok"] for r in core.checksum_verify(cs2))
        dup_dir = td / "dups"; dup_dir.mkdir()
        (dup_dir / "a.txt").write_bytes(b"same" * 1000); (dup_dir / "b.txt").write_bytes(b"same" * 1000)
        (dup_dir / "c.txt").write_bytes(b"diff" * 1000)
        reps = core.duplicate_report([str(dup_dir)])
        assert len(reps) == 1 and len(reps[0]["files"]) == 2
        rows = core.benchmark(size_mb=2); assert len(rows) >= 5
        assert core.password_strength("abc")["score"] < core.password_strength(core.generate_password())["score"]
    check("校驗檔/重複報告/benchmark/密碼", checksum_dup_bench_pw)
    def smart_and_queue():
        # 智能解壓：頂層同名資料夾唔巢狀
        inner = td / "mydocs"; inner.mkdir(); (inner / "a.txt").write_text("hi")
        out = td / "mydocs.zip"; core.compress([str(inner)], out, fmt="zip")
        dest = td / "smart"; r = core.extract(out, dest, smart=True, overwrite_policy="overwrite")
        assert (dest / "mydocs" / "a.txt").exists() and not (dest / "mydocs" / "mydocs").exists()
        # 批量佇列失敗跳過（模擬 GUI worker 邏輯）
        results = []
        for job in [(str(src), td / "q1.zip"), (str(td / "不存在"), td / "q2.zip"), (str(inner), td / "q3.zip")]:
            try:
                core.compress([job[0]], job[1], fmt="zip"); results.append("ok")
            except Exception:
                results.append("fail")
        assert results == ["ok", "fail", "ok"]
    check("智能解壓+批量失敗跳過", smart_and_queue)
    def cli_all():
        py, script = sys.executable, str(Path(__file__).parent / "archiveforge.py")
        def run(*args):
            r = subprocess.run([py, script, *args], capture_output=True, text=True, timeout=180)
            assert r.returncode == 0, f"{args}: {r.stderr}"
            return r.stdout
        run("compress", str(src), "-o", str(td / "cli.zip"))
        assert "中文" in run("list", str(td / "cli.zip"))
        run("test", str(td / "cli.zip"))
        run("extract", str(td / "cli.zip"), "-d", str(td / "cli-ext"))
        run("convert", str(td / "cli.zip"), "-o", str(td / "cli.7z"))
        run("split", str(td / "cli.zip"), "--size", "50KB", "--parity")
        run("join", str(td / "cli.zip.001"), "-o", str(td / "cli-joined.zip"))
        assert core.sha256_file(td / "cli.zip") == core.sha256_file(td / "cli-joined.zip")
        run("checksum", str(td / "cli.zip"), "-o", str(td / "cli.sha256"))
        run("checksum", "--verify", str(td / "cli.sha256"))
        assert "Deflate" in run("benchmark")
        assert "py7zr" in run("engines")
    check("CLI compress/extract/list/test/convert/split/join/checksum", cli_all)
    print(f"\n=== {len(PASS)} passed, {len(FAIL)} failed ===")
    for n, e in FAIL: print("FAIL", n, e)
    shutil.rmtree(td, ignore_errors=True)
    return 1 if FAIL else 0

def _raises(fn):
    try:
        fn()
    except core.ArchiveError:
        return
    raise AssertionError("應該拋出 ArchiveError")

def _fake(td, name):
    p = td / name; p.write_bytes(b"Rar!\x1a\x07\x00" + os.urandom(100)); return p

if __name__ == "__main__":
    sys.exit(main())
