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

    def smart_plan_modes():
        # 單一根資料夾（同壓縮檔唔同名）：唔多包一層
        root = td / "photos2024"; root.mkdir(); (root / "a.txt").write_text("a")
        (root / "sub").mkdir(); (root / "sub" / "b.txt").write_text("b")
        out = td / "backup.zip"; core.compress([str(root)], out, fmt="zip")
        plan = core.smart_extract_plan(out, td / "p1")
        assert plan["mode"] == "single_root" and plan["dest"].endswith("photos2024"), plan
        r = core.extract(out, td / "p1", smart=True, overwrite_policy="overwrite")
        assert (td / "p1" / "photos2024" / "a.txt").exists()
        assert not (td / "p1" / "backup").exists() and not (td / "p1" / "photos2024" / "photos2024").exists()
        assert r["smart_mode"] == "single_root"
        # 重名根資料夾已存在且非空 → 自動 (2)，唔混埋
        plan2 = core.smart_extract_plan(out, td / "p1")
        assert plan2["dest"].endswith("photos2024 (2)"), plan2["dest"]
        # 多個散檔 → 入同名資料夾防散落
        loose = td / "loose.zip"
        with zipfile.ZipFile(loose, "w") as z:
            z.writestr("x.txt", "x"); z.writestr("y.txt", "y"); z.writestr("d/z.txt", "z")
        plan3 = core.smart_extract_plan(loose, td / "p2")
        assert plan3["mode"] == "wrap" and plan3["dest"].endswith("loose"), plan3
        core.extract(loose, td / "p2", smart=True, overwrite_policy="overwrite")
        assert (td / "p2" / "loose" / "x.txt").exists() and not (td / "p2" / "x.txt").exists()
        # 單一檔案 → 直接放目的地
        one = td / "one.zip"
        with zipfile.ZipFile(one, "w") as z: z.writestr("only.txt", "1")
        plan4 = core.smart_extract_plan(one, td / "p3")
        assert plan4["mode"] == "single_file" and plan4["dest"].endswith("p3"), plan4
        core.extract(one, td / "p3", smart=True, overwrite_policy="overwrite")
        assert (td / "p3" / "only.txt").exists()
    check("智能解壓計劃：單根/散檔/單檔/重名", smart_plan_modes)

    def danger_warnings():
        codes = lambda n, **kw: {w["code"] for w in core.analyze_member_name(n, **kw)}
        assert "dangerous_ext" in codes("setup.exe")
        assert {"dangerous_ext", "double_ext"} <= codes("報告.pdf.exe")
        assert {"dangerous_ext", "double_ext"} <= codes("photo.jpg.scr")
        assert "traversal" in codes("../evil.txt") and "traversal" in codes("a/../../evil.txt")
        assert "absolute_path" in codes("/etc/passwd")
        assert "bidi_spoof" in codes("report\u202egnp.exe")
        assert "reserved_name" in codes("CON.txt")
        assert codes("正常文件.pdf") == set() and codes("photo.jpg") == set()
        # 解壓前清單標示 + 解壓結果附警告，唔自動執行/刪除
        bad = td / "bad.zip"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("報告.pdf.exe", b"MZ"); z.writestr("ok.txt", "ok")
        rep = core.analyze_archive(bad)
        assert {w["code"] for w in rep["warnings"]} >= {"dangerous_ext", "double_ext"}
        items = core.list_archive(bad)
        assert any(i["warnings"] for i in items if i["name"].endswith(".exe"))
        r = core.extract(bad, td / "bad-ext", overwrite_policy="overwrite")
        assert r["warnings"] and (td / "bad-ext" / "ok.txt").exists()
        # 路徑穿越仍然硬攔截
        evil = td / "evil.zip"
        with zipfile.ZipFile(evil, "w") as z: z.writestr("../evil.txt", "x")
        assert "traversal" in {w["code"] for w in core.analyze_archive(evil)["warnings"]}
        _raises(lambda: core.extract(evil, td / "evil-ext", overwrite_policy="overwrite"))
    check("危險檔/雙副檔名/穿越警告", danger_warnings)

    def mojibake_detect():
        # Big5 檔名被當 cp437 解碼嘅經典亂碼
        garbled = "中文檔名.txt".encode("big5").decode("cp437")
        m = core.detect_mojibake(garbled)
        assert m and m["candidates"] and m["candidates"][0]["text"] == "中文檔名.txt", m
        assert "big5" in m["candidates"][0]["encoding"]
        garbled_gb = "简体文件.txt".encode("gb18030").decode("cp437")
        m2 = core.detect_mojibake(garbled_gb)
        assert m2 and any(c["text"] == "简体文件.txt" for c in m2["candidates"]), m2
        # 正常檔名唔誤判
        assert core.detect_mojibake("中文檔名.txt") is None
        assert core.detect_mojibake("report.pdf") is None
        assert core.detect_mojibake("café.txt") is None
        # 壓縮檔層面：list/analyze 附候選預覽
        zpath = td / "garbled.zip"
        with zipfile.ZipFile(zpath, "w") as z: z.writestr(garbled, "hi")
        rep = core.analyze_archive(zpath)
        assert rep["mojibake"] and rep["mojibake"][0]["candidates"][0]["text"] == "中文檔名.txt"
    check("亂碼檔名偵測（cp437→big5/gb18030 候選）", mojibake_detect)


    def dupes_v120():
        d = td / "dupes120"; d.mkdir()
        (d / "a.bin").write_bytes(b"X" * 5000)
        (d / "b.bin").write_bytes(b"X" * 5000)
        (d / "c.bin").write_bytes(b"Y" * 5000)   # 同大小唔同內容
        (d / "unique.bin").write_bytes(b"Z" * 1234)
        (d / "empty1").write_bytes(b""); (d / "empty2").write_bytes(b"")
        s = core.duplicate_summary([str(d), str(d)])  # 重複輸入唔重複計
        assert s["groups"] == 1 and s["files"] == 2 and s["wasted_bytes"] == 5000, s
        assert s["report"][0]["count"] == 2 and not s["report"][0]["hardlinks_only"]
        try:
            os.link(d / "a.bin", d / "hard.bin")
            s2 = core.duplicate_summary([str(d)])
            g = s2["report"][0]
            assert g["count"] == 3 and g["wasted"] == 5000, g  # 硬連結唔當可回收
        except (OSError, AttributeError):
            pass
    check("重複報告 v1.2（大小分組/零檔唔列/硬連結/摘要）", dupes_v120)

    def version_consistency():
        here = Path(__file__).parent
        assert (here / "VERSION").read_text(encoding="utf-8").strip() == core.VERSION
        for name in ("README.md", "README_EN.md", "格式支援表.md", "archiveforge.py", "archiveforge_core.py"):
            assert core.VERSION in (here / name).read_text(encoding="utf-8"), name
        import archiveforge as gui_mod
        ks = [set(v) for v in gui_mod.I18N.values()]
        assert ks[0] == ks[1] == ks[2], (ks[0] ^ ks[1], ks[0] ^ ks[2])
    check("VERSION 一致＋三語字串齊全", version_consistency)

    def cli_all():
        py, script = sys.executable, str(Path(__file__).parent / "archiveforge.py")
        def run(*args):
            r = subprocess.run([py, script, *args], capture_output=True, text=True, timeout=180)
            assert r.returncode == 0, f"{args}: {r.stderr}"
            return r.stdout
        run("compress", str(src), "-o", str(td / "cli.zip"))
        assert "中文" in run("list", str(td / "cli.zip"))
        assert '"mode"' in run("inspect", str(td / "cli.zip"), "-d", str(td / "cli-plan"))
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
