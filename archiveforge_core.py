#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""壓縮鍛造坊 ArchiveForge Pro by LightSalt 核心引擎 v1.2.0
跨平台壓縮／解壓核心。只用標準庫 + 知名開源套件（py7zr / pyzipper / zstandard / brotli / lz4）。
安全底線：防路徑穿越、絕對路徑、連結出界、解壓炸彈上限、密碼不入日誌／設定。
RAR 建立屬專有格式，明確不支援；RAR/ISO/CAB/WIM/DMG 等只經外部引擎（7z/bsdtar/unrar）開啟。
"""
from __future__ import annotations
import bz2, fnmatch, gzip, hashlib, io, json, lzma, os, re, secrets, shutil, string
import subprocess, tarfile, tempfile, time, zipfile
from pathlib import Path, PurePosixPath

VERSION = "1.2.0"

CREATE_FORMATS = ["zip", "7z", "tar", "tar.gz", "tar.bz2", "tar.xz", "tar.zst",
                  "gz", "bz2", "xz", "lzma", "zst", "br", "lz4"]
SINGLE_FORMATS = {"gz", "bz2", "xz", "lzma", "zst", "br", "lz4"}
ZIP_CONTAINER_EXTS = {".zip", ".jar", ".war", ".ear", ".apk", ".ipa", ".epub",
                      ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".cbz"}
EXTERNAL_EXTS = {".rar", ".iso", ".cab", ".wim", ".dmg", ".arj", ".lzh", ".ace", ".zoo", ".cpio", ".rpm", ".deb", ".msi", ".img", ".vhd", ".vhdx"}
SPLIT_PRESETS = {"電郵 20MB": 20 * 1024 * 1024, "電郵 10MB": 10 * 1024 * 1024,
                 "FAT32 4GB": 4 * 1024 * 1024 * 1024 - 1024, "CD 700MB": 700 * 1024 * 1024,
                 "DVD 4.7GB": 4700 * 1024 * 1024}

class ArchiveError(Exception):
    pass
class UnsafeArchiveError(ArchiveError):
    pass
class CancelledError(ArchiveError):
    pass

def _opt(name):
    try:
        __import__(name); return True
    except Exception:
        return False

def detect_engines() -> dict:
    return {
        "python": True, "zipfile": True, "tarfile": True, "lzma": True, "bz2": True, "gzip": True,
        "py7zr": _opt("py7zr"), "pyzipper": _opt("pyzipper"), "zstandard": _opt("zstandard"),
        "brotli": _opt("brotli"), "lz4": _opt("lz4"), "tkinterdnd2": _opt("tkinterdnd2"),
        "zstd_cli": bool(shutil.which("zstd")), "7z": bool(shutil.which("7z") or shutil.which("7zz") or shutil.which("7za")),
        # PPMd 建立只經外部 7-Zip（內置 py7zr/pyppmd 實測不穩定，已停用）；解壓既有 PPMd 不受影響
        "ppmd_create": bool(shutil.which("7z") or shutil.which("7zz") or shutil.which("7za")),
        "bsdtar": bool(shutil.which("bsdtar")), "unrar": bool(shutil.which("unrar")),
    }

def format_support() -> list[dict]:
    e = detect_engines()
    rows = [
        ("ZIP", True, True, "標準庫；AES 加密需 pyzipper" + ("（可用）" if e["pyzipper"] else "（未安裝）")),
        ("7z", e["py7zr"], e["py7zr"], "py7zr；AES-256＋標頭（檔名）加密；PPMd 建立需外部 7-Zip（內置引擎不穩定已停用），解壓 PPMd 照常"),
        ("TAR / TAR.GZ / TAR.BZ2 / TAR.XZ", True, True, "標準庫 tarfile"),
        ("TAR.ZST", e["zstandard"], e["zstandard"], "zstandard 套件"),
        ("GZ / BZ2 / XZ / LZMA（單檔）", True, True, "標準庫"),
        ("ZST（單檔）", e["zstandard"] or e["zstd_cli"], e["zstandard"] or e["zstd_cli"], "zstandard 套件或 zstd 指令"),
        ("BR Brotli（單檔）", e["brotli"], e["brotli"], "brotli 套件"),
        ("LZ4（單檔）", e["lz4"], e["lz4"], "lz4 套件"),
        ("JAR/APK/EPUB/DOCX/XLSX/PPTX 等 ZIP 容器", False, True, "以 ZIP 方式開啟（不建立此類文件）"),
        ("RAR", False, e["7z"] or e["bsdtar"] or e["unrar"], "建立屬專有格式，永不支援；解壓需外部 7z/bsdtar/unrar"),
        ("ISO/CAB/WIM/DMG 等", False, e["7z"] or e["bsdtar"], "解壓需外部 7z/bsdtar"),
    ]
    return [{"format": a, "create": b, "extract": c, "note": d} for a, b, c, d in rows]

# ---------- 檔案收集 ----------
def collect_files(inputs, include=None, exclude=None, hidden=True, follow_links=False, path_mode="relative"):
    """回傳 [(來源Path, 壓縮檔內名稱, is_dir)]。path_mode: relative/full/flat"""
    out, seen = [], set()
    include = include or []; exclude = exclude or []
    def ok(rel_posix, name):
        # Windows 路徑用反斜線，先正規化先好判隱藏檔同排除規則
        rel_posix = str(rel_posix).replace("\\", "/")
        if not hidden and any(p.startswith(".") and p not in (".", "..") for p in PurePosixPath(rel_posix).parts):
            return False
        if include and not any(fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(name, pat) for pat in include):
            return False
        if any(fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(name, pat) for pat in exclude):
            return False
        return True
    def arc_for(src: Path, base: Path):
        if path_mode == "flat":
            return src.name
        if path_mode == "full":
            return str(src.resolve()).lstrip("/").replace(":", "")
        try:
            arc = str(src.relative_to(base.parent)) if base.is_dir() or src != base else src.name
            return arc.replace("\\", "/")
        except Exception:
            return src.name
    for raw in inputs:
        base = Path(raw)
        if not base.exists():
            raise ArchiveError(f"找不到檔案：{raw}")
        if base.is_dir():
            for root, dirs, files in os.walk(base, followlinks=follow_links):
                rootp = Path(root)
                # 連結資料夾預設唔跟隨出界
                if not follow_links:
                    dirs[:] = [d for d in dirs if not (rootp / d).is_symlink()]
                rel_root = rootp.relative_to(base.parent) if path_mode != "flat" else Path()
                if ok(str(rel_root), rootp.name) or rootp == base:
                    arc = arc_for(rootp, base)
                    if arc not in seen:
                        seen.add(arc); out.append((rootp, arc, True))
                for f in sorted(files):
                    src = rootp / f
                    if src.is_symlink() and not follow_links:
                        continue
                    arc = arc_for(src, base)
                    if path_mode == "flat":
                        # 扁平重名自動加序號，避免互相覆蓋
                        stem, suf, n = Path(arc).stem, Path(arc).suffix, 2
                        cand = arc
                        while cand in seen:
                            cand = f"{stem} ({n}){suf}"; n += 1
                        arc = cand
                    if ok(arc, f) and arc not in seen:
                        seen.add(arc); out.append((src, arc, False))
        else:
            arc = arc_for(base, base)
            if ok(arc, base.name) and arc not in seen:
                seen.add(arc); out.append((base, arc, False))
    return out

def _check_cancel(cancel):
    if cancel is not None and getattr(cancel, "is_set", lambda: False)():
        raise CancelledError("已取消")

# ---------- 壓縮 ----------
def _zip_method(method):
    return {"store": zipfile.ZIP_STORED, "deflate": zipfile.ZIP_DEFLATED,
            "bzip2": zipfile.ZIP_BZIP2, "lzma": zipfile.ZIP_LZMA}.get((method or "deflate").lower(), zipfile.ZIP_DEFLATED)

PPMD_DISABLED_MSG = ("PPMd 建立已停用內置引擎：py7zr/pyppmd 實測不穩定"
                     "（會寫出損壞檔，甚至令程式崩潰）。"
                     "安裝外部 7-Zip（7z/7zz）後可經外部引擎建立 PPMd；"
                     "或改用 LZMA2（建議，壓縮率相近且穩定）。"
                     "解壓既有 PPMd 7z 不受影響。")

def _sevenzip_exe():
    for exe in ("7z", "7zz", "7za"):
        if shutil.which(exe):
            return exe
    return None

def _compress_7z_ppmd_external(entries, tmp_out, level, password, header_encryption, tick, cancel):
    """經外部 7-Zip 建立 PPMd 7z（內置 pyppmd 不穩定，永不使用）。
    先將檔案按壓縮檔內名稱 staging 到暫存目錄，再以頂層名稱交畀 7z，
    保持路徑結構同空資料夾。密碼經 -p 參數傳遞（同外部解壓路徑一致）。"""
    exe = _sevenzip_exe()
    if not exe:
        raise ArchiveError(PPMD_DISABLED_MSG)
    lvl = max(0, min(9, int(level if level is not None else 6)))
    with tempfile.TemporaryDirectory(prefix="af-ppmd-") as td:
        stage = Path(td)
        tops = []
        for src, arc, is_dir in entries:
            _check_cancel(cancel)
            target = _safe_member_path(stage, arc)
            top = PurePosixPath(arc).parts[0]
            if top not in tops:
                tops.append(top)
            if is_dir:
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)
                tick(src.stat().st_size)
        if not tops:
            raise ArchiveError("沒有檔案可壓縮。")
        args = [exe, "a", "-t7z", "-m0=PPMd", f"-mx={lvl}", "-y"]
        if password:
            args.append(f"-p{password}")
            if header_encryption:
                args.append("-mhe=on")
        args += [str(Path(tmp_out).resolve())] + tops
        _check_cancel(cancel)
        r = subprocess.run(args, cwd=stage, capture_output=True, text=True, timeout=3600)
        if r.returncode != 0 or not Path(tmp_out).exists():
            tail = (r.stderr or r.stdout or "").strip().splitlines()
            raise ArchiveError("外部 7-Zip 建立 PPMd 失敗" +
                               (f"：{tail[-1]}" if tail else "。") +
                               "可改用 LZMA2。")

def _seven_filters(method, level, dict_size):
    import py7zr
    m = (method or "lzma2").lower()
    if m == "ppmd":
        # 防禦：PPMd 建立永不經 py7zr（實測寫出損壞檔／segfault）
        raise ArchiveError(PPMD_DISABLED_MSG)
    lvl = max(0, min(9, int(level if level is not None else 6)))
    fmap = {"lzma": py7zr.FILTER_LZMA, "lzma2": py7zr.FILTER_LZMA2, "bzip2": py7zr.FILTER_BZIP2,
            "deflate": py7zr.FILTER_DEFLATE, "zstd": py7zr.FILTER_ZSTD,
            "brotli": py7zr.FILTER_BROTLI, "copy": py7zr.FILTER_COPY, "store": py7zr.FILTER_COPY}
    fid = fmap.get(m, py7zr.FILTER_LZMA2)
    f = {"id": fid}
    if m in ("lzma", "lzma2"):
        f["preset"] = lvl
        if dict_size:
            f["dict_size"] = int(dict_size)
    elif m in ("bzip2", "deflate"):
        f["preset"] = lvl
    elif m == "zstd":
        f["level"] = max(1, min(22, lvl * 2))
    elif m == "brotli":
        f["level"] = max(0, min(11, lvl + 2))
    return [f]

def compress(inputs, output, fmt=None, level=6, method=None, password=None, header_encryption=False,
             split_size=None, dict_size=None, solid=True, include=None, exclude=None, hidden=True,
             follow_links=False, path_mode="relative", progress=None, cancel=None, overwrite=True,
             _verify_retry=False):
    output = Path(output)
    fmt = (fmt or _fmt_from_name(output.name) or "zip").lower()
    if fmt == "rar":
        raise ArchiveError("RAR 建立屬專有格式，壓縮鍛造坊 ArchiveForge Pro by LightSalt 不支援建立 RAR；請改用 7z 或 ZIP。")
    if fmt not in CREATE_FORMATS:
        raise ArchiveError(f"不支援建立格式：{fmt}")
    if password and fmt not in ("zip", "7z"):
        raise ArchiveError(f"{fmt} 格式不支援密碼加密；請改用 7z（AES-256＋檔名加密）或 ZIP（AES）。")
    if output.exists() and not overwrite:
        raise ArchiveError(f"輸出檔案已存在：{output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    entries = collect_files(inputs, include, exclude, hidden, follow_links, path_mode)
    files = [e for e in entries if not e[2]]
    if fmt in SINGLE_FORMATS and len(files) != 1:
        raise ArchiveError(f"{fmt.upper()} 是單檔格式，只可壓縮一個檔案（現有 {len(files)} 個）；多檔請用 ZIP/7z/TAR。")
    total = sum(p.stat().st_size for p, _, _ in files) or 1
    done = [0]
    def tick(n=0):
        done[0] += n
        if progress:
            progress(min(1.0, done[0] / total), f"{done[0]}/{total}")
        _check_cancel(cancel)
    tmp_out = output.with_name(output.name + ".part")
    try:
        if fmt == "zip":
            lvl = max(0, min(9, int(level if level is not None else 6)))
            if password:
                try:
                    import pyzipper
                except ImportError:
                    raise ArchiveError("ZIP AES 加密需要 pyzipper 套件（未安裝）；可改用 7z 加密，或安裝 requirements。")
                zf = pyzipper.AESZipFile(tmp_out, "w", compression=_zip_method(method), compresslevel=lvl,
                                         encryption=pyzipper.WZ_AES)
                zf.setpassword(password.encode())
            else:
                zf = zipfile.ZipFile(tmp_out, "w", compression=_zip_method(method), compresslevel=lvl)
            with zf:
                for src, arc, is_dir in entries:
                    _check_cancel(cancel)
                    if is_dir:
                        zf.writestr(arc.rstrip("/") + "/", "")
                    else:
                        zf.write(src, arc); tick(src.stat().st_size)
        elif fmt == "7z" and (method or "").lower() == "ppmd":
            # PPMd 建立只經外部 7-Zip；冇外部引擎就誠實報錯，唔靜默改編碼扮 PPMd
            _compress_7z_ppmd_external(entries, tmp_out, level, password,
                                       header_encryption, tick, cancel)
        elif fmt == "7z":
            try:
                import py7zr
            except ImportError:
                raise ArchiveError("7z 需要 py7zr 套件（未安裝）；請安裝 requirements 或改用 ZIP。")
            filters = _seven_filters(method, level, dict_size)
            with py7zr.SevenZipFile(tmp_out, "w", filters=filters, password=password or None,
                                    header_encryption=bool(header_encryption and password)) as z:
                arcs = [a for _, a, _ in entries]
                for src, arc, is_dir in entries:
                    _check_cancel(cancel)
                    if is_dir:
                        # 非空資料夾由檔案路徑自動建立；只記錄空資料夾
                        if not any(a.startswith(arc.rstrip("/") + "/") for a in arcs if a != arc):
                            z.write(src, arc)
                    else:
                        z.write(src, arc); tick(src.stat().st_size)
        elif fmt.startswith("tar"):
            mode_map = {"tar": "w", "tar.gz": "w:gz", "tar.bz2": "w:bz2", "tar.xz": "w:xz"}
            if fmt == "tar.zst":
                try:
                    import zstandard
                except ImportError:
                    raise ArchiveError("TAR.ZST 需要 zstandard 套件（未安裝）。")
                cctx = zstandard.ZstdCompressor(level=max(1, min(22, int(level or 3))))
                with open(tmp_out, "wb") as fh:
                    with cctx.stream_writer(fh) as zw:
                        with tarfile.open(fileobj=zw, mode="w") as tf:
                            for src, arc, is_dir in entries:
                                _check_cancel(cancel); tf.add(src, arcname=arc, recursive=False)
                                if not is_dir: tick(src.stat().st_size)
            else:
                kwargs = {}
                if fmt in ("tar.gz", "tar.bz2"):
                    kwargs["compresslevel"] = max(0, min(9, int(level if level is not None else 6)))
                elif fmt == "tar.xz":
                    kwargs["preset"] = max(0, min(9, int(level if level is not None else 6)))
                with tarfile.open(tmp_out, mode_map[fmt], **kwargs) as tf:
                    for src, arc, is_dir in entries:
                        _check_cancel(cancel); tf.add(src, arcname=arc, recursive=False)
                        if not is_dir: tick(src.stat().st_size)
        else:  # 單檔
            src = files[0][0]
            data_iter = _read_chunks(src)
            if fmt == "gz":
                fh = gzip.open(tmp_out, "wb", compresslevel=max(0, min(9, int(level or 6))))
                _pump(data_iter, fh, tick)
            elif fmt == "bz2":
                fh = bz2.open(tmp_out, "wb", compresslevel=max(1, min(9, int(level or 9))))
                _pump(data_iter, fh, tick)
            elif fmt == "xz":
                fh = lzma.open(tmp_out, "wb", format=lzma.FORMAT_XZ, preset=max(0, min(9, int(level or 6))))
                _pump(data_iter, fh, tick)
            elif fmt == "lzma":
                fh = lzma.open(tmp_out, "wb", format=lzma.FORMAT_ALONE, preset=max(0, min(9, int(level or 6))))
                _pump(data_iter, fh, tick)
            elif fmt == "zst":
                try:
                    import zstandard
                    cctx = zstandard.ZstdCompressor(level=max(1, min(22, int(level or 3))))
                    with open(tmp_out, "wb") as raw:
                        with cctx.stream_writer(raw) as zw:
                            for chunk in data_iter:
                                _check_cancel(cancel); zw.write(chunk); tick(len(chunk))
                except ImportError:
                    if not shutil.which("zstd"):
                        raise ArchiveError("ZST 需要 zstandard 套件或 zstd 指令（都未找到）。")
                    subprocess.run(["zstd", "-q", "-f", f"-{max(1,min(19,int(level or 3)))}", str(src), "-o", str(tmp_out)], check=True)
                    tick(src.stat().st_size)
            elif fmt == "br":
                try:
                    import brotli
                except ImportError:
                    raise ArchiveError("BR 需要 brotli 套件（未安裝）。")
                comp = brotli.Compressor(quality=max(0, min(11, int(level or 6))))
                with open(tmp_out, "wb") as fh:
                    for chunk in data_iter:
                        _check_cancel(cancel); fh.write(comp.process(chunk)); tick(len(chunk))
                    fh.write(comp.finish())
            elif fmt == "lz4":
                try:
                    import lz4.frame
                except ImportError:
                    raise ArchiveError("LZ4 需要 lz4 套件（未安裝）。")
                with lz4.frame.open(tmp_out, "wb", compression_level=max(0, min(12, int(level or 0)))) as fh:
                    for chunk in data_iter:
                        _check_cancel(cancel); fh.write(chunk); tick(len(chunk))
        os.replace(tmp_out, output)
    except BaseException:
        try: tmp_out.unlink(missing_ok=True)
        except Exception: pass
        raise
    result = {"output": str(output), "format": fmt, "files": len(files),
              "size": output.stat().st_size, "original_size": total,
              "ratio": round(output.stat().st_size / total, 4) if total else 0,
              "solid_note": ("外部 7-Zip PPMd" if (method or "").lower() == "ppmd"
                             else "py7zr 預設固實（solid）壓縮") if fmt == "7z" else None}
    if fmt == "7z":
        # 寫後自動驗證：py7zr 偶發寫出 CRC 損壞嘅 7z，驗證失敗自動重壓一次，
        # 唔好將損壞檔交畀用戶。第二次仍失敗就如實報錯。
        try:
            with tempfile.TemporaryDirectory() as _vtd:
                extract(output, _vtd, password=password, overwrite_policy="overwrite")
            result["verified"] = True
        except Exception:
            if _verify_retry:
                raise ArchiveError("7z 壓縮後驗證失敗（重壓一次仍損壞），已停止；請改用 ZIP 或檢查磁碟空間。")
            return compress(inputs, output, fmt=fmt, level=level, method=method, password=password,
                            header_encryption=header_encryption, split_size=split_size,
                            dict_size=dict_size, solid=solid, include=include, exclude=exclude,
                            hidden=hidden, follow_links=follow_links, path_mode=path_mode,
                            progress=progress, cancel=cancel, overwrite=True, _verify_retry=True)
    if split_size:
        parts = split_file(output, int(split_size))
        output.unlink()
        result["parts"] = [str(p) for p in parts]
        result["output"] = str(parts[0]) if parts else str(output)
    if progress:
        progress(1.0, "完成")
    return result

def _read_chunks(p, n=1024 * 256):
    with open(p, "rb") as fh:
        while True:
            c = fh.read(n)
            if not c: break
            yield c

def _pump(chunks, fh, tick):
    with fh:
        for c in chunks:
            fh.write(c); tick(len(c))

def _fmt_from_name(name: str):
    low = name.lower()
    for suf, fmt in [(".tar.gz", "tar.gz"), (".tgz", "tar.gz"), (".tar.bz2", "tar.bz2"), (".tbz2", "tar.bz2"),
                     (".tar.xz", "tar.xz"), (".txz", "tar.xz"), (".tar.zst", "tar.zst"), (".tar", "tar"),
                     (".zip", "zip"), (".7z", "7z"), (".gz", "gz"), (".bz2", "bz2"), (".xz", "xz"),
                     (".lzma", "lzma"), (".zst", "zst"), (".br", "br"), (".lz4", "lz4")]:
        if low.endswith(suf):
            return fmt
    return None

def archive_kind(path) -> str:
    p = Path(path); low = p.name.lower()
    # 分割檔 .001 等：以主名判斷
    m = re.search(r"\.(\d{3})$", low)
    if m:
        inner = _fmt_from_name(low[:m.start()])
        return inner or "split"
    fmt = _fmt_from_name(low)
    if fmt: return fmt
    if p.suffix.lower() in ZIP_CONTAINER_EXTS: return "zip"
    if p.suffix.lower() in EXTERNAL_EXTS: return "external"
    return "unknown"

# ---------- 列出／測試 ----------
def _is_zip_kind(path):
    return archive_kind(path) == "zip" or Path(path).suffix.lower() in ZIP_CONTAINER_EXTS

def list_archive(path, password=None) -> list[dict]:
    path = Path(path)
    if not path.exists():
        raise ArchiveError(f"找不到壓縮檔：{path}")
    kind = archive_kind(path)
    try:
        if _is_zip_kind(path):
            try:
                import pyzipper; ZF = pyzipper.AESZipFile
            except ImportError:
                ZF = zipfile.ZipFile
            with ZF(path, "r") as zf:
                if password:
                    zf.setpassword(password.encode())
                return _enrich_items([{"name": i.filename, "size": i.file_size, "compressed": i.compress_size,
                         "is_dir": i.is_dir(), "ratio": round(i.compress_size / i.file_size, 4) if i.file_size else 0}
                        for i in zf.infolist()])
        if kind == "7z":
            import py7zr
            with py7zr.SevenZipFile(path, "r", password=password or None) as z:
                out = []
                for f in z.list():
                    out.append({"name": f.filename, "size": f.uncompressed or 0,
                                "compressed": f.compressed or 0, "is_dir": bool(f.is_directory),
                                "ratio": round((f.compressed or 0) / f.uncompressed, 4) if f.uncompressed else 0})
                return _enrich_items(out)
        if kind.startswith("tar"):
            tf = _open_tar_read(path)
            with tf:
                return _enrich_items([{"name": m.name, "size": m.size, "compressed": None, "is_dir": m.isdir(),
                         "is_link": m.issym() or m.islnk(), "linkname": m.linkname,
                         "ratio": None} for m in tf.getmembers()])
        if kind in SINGLE_FORMATS:
            return _enrich_items([{"name": _single_inner_name(path), "size": None, "compressed": path.stat().st_size,
                     "is_dir": False, "ratio": None}])
        if kind == "external":
            return _enrich_items(_external_list(path, password))
    except ArchiveError:
        raise
    except Exception as e:
        msg = str(e)
        if password and ("password" in msg.lower() or "bad" in msg.lower() or "crc" in msg.lower()):
            raise ArchiveError("密碼不正確，或檔案已損壞。請核對密碼再試。") from e
        if kind == "7z" and not password:
            raise ArchiveError("開啟失敗：可能需要密碼（檔名加密），或檔案已損壞。") from e
        raise ArchiveError(f"開啟失敗：{msg}") from e
    raise ArchiveError(f"不支援的格式：{path.suffix}（如屬 RAR/ISO 等需外部引擎）")

def _single_inner_name(path: Path):
    name = path.name
    for suf in (".gz", ".bz2", ".xz", ".lzma", ".zst", ".br", ".lz4"):
        if name.lower().endswith(suf):
            return name[:-len(suf)] or "file"
    return name + ".out"

def _open_tar_read(path):
    kind = archive_kind(path)
    if kind == "tar.zst":
        import zstandard
        # 解壓到暫存檔令 tarfile 可隨機存取（串流模式唔可以 seek）
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".tar")
        with open(path, "rb") as fh:
            zstandard.ZstdDecompressor().copy_stream(fh, tmp)
        tmp.close()
        tf = tarfile.open(tmp.name, "r:")
        tf._af_tmp = tmp.name
        return tf
    return tarfile.open(path, "r:*")

def test_archive(path, password=None) -> dict:
    path = Path(path); kind = archive_kind(path)
    try:
        if _is_zip_kind(path):
            try:
                import pyzipper; ZF = pyzipper.AESZipFile
            except ImportError:
                ZF = zipfile.ZipFile
            with ZF(path, "r") as zf:
                if password: zf.setpassword(password.encode())
                bad = zf.testzip()
                if bad:
                    raise ArchiveError(f"完整性測試失敗：{bad} 損壞")
                return {"ok": True, "files": len(zf.infolist())}
        if kind == "7z":
            # 唔用 py7zr z.test()（平行檢查實測有競態假陽性）；真解壓到暫存逐檔驗 CRC
            with tempfile.TemporaryDirectory() as td:
                r = extract(path, td, password=password, overwrite_policy="overwrite")
                return {"ok": True, "files": r["files"]}
        if kind.startswith("tar") or kind in SINGLE_FORMATS:
            # 串流讀完即驗證校驗
            with tempfile.TemporaryDirectory() as td:
                r = extract(path, td, password=password, overwrite_policy="overwrite")
                return {"ok": True, "files": r["files"]}
        if kind == "external":
            items = _external_list(path, password)
            return {"ok": True, "files": len(items), "note": "外部引擎列出成功（未逐檔解壓測試）"}
    except ArchiveError:
        raise
    except Exception as e:
        if password:
            raise ArchiveError("測試失敗：密碼不正確，或檔案已損壞。") from e
        raise ArchiveError(f"測試失敗：{e}") from e
    raise ArchiveError(f"不支援測試此格式：{path.suffix}")


# ---------- 危險檔／亂碼檔名分析（解壓前清單標示，永不自動執行） ----------
DANGEROUS_EXTS = {".exe", ".scr", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse",
                  ".wsf", ".wsh", ".msi", ".msp", ".dll", ".com", ".pif", ".hta", ".cpl", ".msc",
                  ".reg", ".inf", ".lnk", ".jar", ".application", ".gadget", ".xaml", ".xbap",
                  ".appimage", ".deb", ".rpm", ".pkg", ".dmg", ".sh", ".bash", ".zsh", ".command",
                  ".workflow", ".action", ".scpt", ".apk", ".ipa"}
# 雙副檔名入面「扮無害」嘅前置副檔名（file.pdf.exe 類偽裝）
_INNOCENT_EXTS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".jpg",
                  ".jpeg", ".png", ".gif", ".mp3", ".mp4", ".mov", ".zip", ".rar", ".7z", ".html"}
_BIDI_CHARS = {"\u202a", "\u202b", "\u202c", "\u202d", "\u202e", "\u2066", "\u2067", "\u2068", "\u2069", "\ufeff"}
_WINDOWS_RESERVED = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}

def _warn(code, level, name):
    return {"code": code, "level": level, "name": name}

def analyze_member_name(name, is_dir=False, is_link=False, linkname=None) -> list[dict]:
    """逐項標示危險／可疑檔名。只警告，唔執行、唔自動刪除；路徑穿越另由解壓硬攔截。"""
    out = []
    raw = str(name or "")
    norm = raw.replace("\\", "/")
    parts = [p for p in PurePosixPath(norm).parts if p not in ("", ".")]
    if any(p == ".." for p in parts):
        out.append(_warn("traversal", "high", raw))
    if norm.startswith("/") or norm.startswith("//") or re.match(r"^[A-Za-z]:", raw):
        out.append(_warn("absolute_path", "high", raw))
    if any(c in raw for c in _BIDI_CHARS):
        out.append(_warn("bidi_spoof", "high", raw))  # RTLO 等可偽裝副檔名顯示
    base = parts[-1] if parts else ""
    if base and (base != base.rstrip(" .") ):
        out.append(_warn("trailing_dot_space", "medium", raw))
    stem = base.split(".")[0].lower() if base else ""
    if stem in _WINDOWS_RESERVED:
        out.append(_warn("reserved_name", "medium", raw))
    if not is_dir and base:
        suffixes = ["." + x.lower() for x in base.split(".")[1:] if x]
        if suffixes and suffixes[-1] in DANGEROUS_EXTS:
            out.append(_warn("dangerous_ext", "high", raw))
            if len(suffixes) >= 2 and suffixes[-2] in _INNOCENT_EXTS:
                out.append(_warn("double_ext", "high", raw))
    if is_link:
        ln = str(linkname or "")
        if ln.startswith("/") or ".." in PurePosixPath(ln.replace("\\", "/")).parts:
            out.append(_warn("link_escape", "high", raw))
        else:
            out.append(_warn("link", "medium", raw))
    return out

def _cjk_count(text):
    return sum(1 for c in text if "\u3400" <= c <= "\u9fff" or "\uf900" <= c <= "\ufaff")

def detect_mojibake(name):
    """偵測疑似亂碼檔名並俾修復候選預覽（唔自動改名）。
    常見成因：舊 ZIP 用 Big5/GB18030 寫檔名又冇 UTF-8 標記，讀取時被當 cp437 解碼。"""
    raw = str(name or "")
    if not raw or all(ord(c) < 128 for c in raw):
        return None
    if "\ufffd" in raw:  # 原始 bytes 已遺失，只提示
        return {"name": raw, "suspected": True, "candidates": []}
    candidates, seen = [], set()
    for src_enc in ("cp437", "latin-1"):
        try:
            raw_bytes = raw.encode(src_enc)
        except (UnicodeEncodeError, LookupError):
            continue
        for dst_enc in ("big5", "gb18030", "utf-8"):
            try:
                text = raw_bytes.decode(dst_enc)
            except (UnicodeDecodeError, LookupError):
                continue
            if text == raw or text in seen or "\ufffd" in text:
                continue
            cjk = _cjk_count(text)
            weird = sum(1 for c in text if ord(c) < 32 or "\u2500" <= c <= "\u259f" or "\ue000" <= c <= "\uf8ff")
            # 要有中文字先算修復候選，避免將正常西文檔名誤判
            if cjk == 0 or weird:
                continue
            seen.add(text)
            candidates.append({"encoding": f"{src_enc}→{dst_enc}", "text": text,
                               "score": cjk * 2 - weird})
    if not candidates:
        return None
    # 原名本身已有正常中文字且候選冇更多中文 → 唔當亂碼
    candidates.sort(key=lambda c: -c["score"])
    if _cjk_count(raw) and _cjk_count(candidates[0]["text"]) <= _cjk_count(raw):
        return None
    return {"name": raw, "suspected": True, "candidates": candidates[:3]}

def _enrich_items(items):
    for i in items:
        i["warnings"] = analyze_member_name(i.get("name", ""), bool(i.get("is_dir")),
                                            bool(i.get("is_link")), i.get("linkname"))
        i["mojibake"] = detect_mojibake(i.get("name", ""))
    return items

def analyze_archive(path, password=None, members=None) -> dict:
    """解壓前檢查：危險檔／路徑穿越／亂碼檔名清單（唔解壓、唔執行）。"""
    items = list_archive(path, password=password)
    if members:
        wanted = set(members); items = [i for i in items if i["name"] in wanted]
    warnings = [w for i in items for w in i.get("warnings", [])]
    mojibake = [i["mojibake"] for i in items if i.get("mojibake")]
    return {"archive": str(path), "files": sum(1 for i in items if not i.get("is_dir")),
            "total_size": sum(i.get("size") or 0 for i in items),
            "warnings": warnings, "mojibake": mojibake, "items": items}

# ---------- 安全解壓 ----------
def _safe_member_path(dest: Path, name: str) -> Path:
    if not name or name.startswith("/") or name.startswith("\\") or re.match(r"^[A-Za-z]:", name):
        raise UnsafeArchiveError(f"已攔截不安全路徑（絕對路徑）：{name}")
    parts = [p for p in PurePosixPath(name.replace("\\", "/")).parts if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise UnsafeArchiveError(f"已攔截路徑穿越攻擊：{name}")
    target = (dest / Path(*parts)).resolve() if parts else dest.resolve()
    if dest.resolve() != target and dest.resolve() not in target.parents:
        raise UnsafeArchiveError(f"已攔截出界路徑：{name}")
    return target

def _resolve_overwrite(target: Path, policy: str, confirm=None):
    """回傳實際寫入路徑或 None（跳過）。policy: ask/skip/overwrite/rename"""
    if not target.exists():
        return target
    if policy == "overwrite":
        return target
    if policy == "skip":
        return None
    if policy == "rename":
        stem, suf, n = target.stem, target.suffix, 2
        cand = target.with_name(f"{stem} ({n}){suf}")
        while cand.exists():
            n += 1; cand = target.with_name(f"{stem} ({n}){suf}")
        return cand
    # ask
    if confirm and confirm(target):
        return target
    return None

def _archive_stem(archive) -> str:
    stem = Path(archive).name
    for suf in (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst", ".tgz", ".tbz2", ".txz",
                ".zip", ".7z", ".tar", ".rar", ".gz", ".bz2", ".xz", ".zst", ".br", ".lz4"):
        if stem.lower().endswith(suf) and len(stem) > len(suf):
            return stem[:-len(suf)]
    return Path(stem).stem or stem or "archive"

def _unique_dir(base: Path, name: str) -> Path:
    cand = base / name
    if not cand.exists() or (cand.is_dir() and not any(cand.iterdir())):
        return cand
    n = 2
    while (base / f"{name} ({n})").exists():
        n += 1
    return base / f"{name} ({n})"

def _strip_prefix(name: str, prefix):
    """智能解壓去掉單一根資料夾一層；回傳相對路徑（空字串=根目錄本身）。"""
    norm = str(name).replace("\\", "/").strip("/")
    if not prefix:
        return norm
    if norm == prefix:
        return ""
    if norm.startswith(prefix + "/"):
        return norm[len(prefix) + 1:]
    return norm

def smart_extract_plan(archive, base_dest, password=None, members=None) -> dict:
    """智能解壓預覽計劃（唔真正解壓）：
    - 單一根資料夾：直接用嗰個資料夾名落地，唔多包一層（重名自動加 (2)）；
    - 單一檔案：直接放目的地，唔包資料夾；
    - 多個散檔／多個頂層：自動入同名資料夾防散落。
    同時附危險檔警告同亂碼檔名修復候選，俾用家解壓前確認。"""
    base = Path(base_dest)
    items = list_archive(archive, password=password)
    if members:
        wanted = set(members); items = [i for i in items if i["name"] in wanted]
    file_items = [i for i in items if not i.get("is_dir")]
    def parts_of(i):
        return [p for p in PurePosixPath(str(i["name"]).replace("\\", "/")).parts if p not in ("", ".")]
    tops = {parts_of(i)[0] for i in items if parts_of(i)}
    stem = _archive_stem(archive)
    mode, dest, strip = "wrap", _unique_dir(base, stem), None
    if not file_items:
        mode, dest = "empty", _unique_dir(base, stem)
    elif len(file_items) == 1 and len(parts_of(file_items[0])) == 1 and len(tops) == 1:
        mode, dest = "single_file", base
    elif len(tops) == 1:
        top = next(iter(tops))
        # 全部檔案都喺同一根資料夾入面（至少兩層）先算單一根
        if all(len(parts_of(i)) >= 2 for i in file_items):
            mode, strip = "single_root", top
            dest = _unique_dir(base, top)
    entries = []
    for i in items:
        rel = _strip_prefix(i["name"], strip)
        entries.append({"name": i["name"], "target": str(dest / rel) if rel else str(dest),
                        "size": i.get("size"), "is_dir": bool(i.get("is_dir")),
                        "warnings": i.get("warnings", []), "mojibake": i.get("mojibake")})
    return {"archive": str(archive), "mode": mode, "dest": str(dest), "strip_prefix": strip,
            "files": len(file_items), "total_size": sum(i.get("size") or 0 for i in file_items),
            "warnings": [w for i in items for w in i.get("warnings", [])],
            "mojibake": [i["mojibake"] for i in items if i.get("mojibake")],
            "entries": entries}

def smart_dest(archive, base_dest) -> Path:
    """智能解壓目的地（相容舊呼叫；完整預覽用 smart_extract_plan）。"""
    try:
        return Path(smart_extract_plan(archive, base_dest)["dest"])
    except Exception:
        return _unique_dir(Path(base_dest), _archive_stem(archive))

def extract(path, dest, password=None, members=None, overwrite_policy="ask", confirm=None,
            max_total_size=10 * 1024**3, max_ratio=200, allow_bomb=False, progress=None, cancel=None,
            smart=False, strip_prefix=None):
    path, dest = Path(path), Path(dest)
    smart_mode = None
    if smart:
        plan = smart_extract_plan(path, dest, password=password, members=members)
        dest, strip_prefix, smart_mode = Path(plan["dest"]), plan["strip_prefix"], plan["mode"]
    dest.mkdir(parents=True, exist_ok=True)
    kind = archive_kind(path)
    items = list_archive(path, password=password) if kind not in SINGLE_FORMATS else \
        [{"name": _single_inner_name(path), "size": None, "compressed": path.stat().st_size, "is_dir": False}]
    wanted = set(members) if members else None
    sel = [i for i in items if wanted is None or i["name"] in wanted]
    for i in sel:  # 單檔格式等未經 _enrich_items 嘅路徑補齊
        i.setdefault("warnings", analyze_member_name(i.get("name", ""), bool(i.get("is_dir"))))
        i.setdefault("mojibake", detect_mojibake(i.get("name", "")))
    extract_warnings = [w for i in sel for w in i.get("warnings", [])]
    extract_mojibake = [i["mojibake"] for i in sel if i.get("mojibake")]
    # 先全檢安全路徑，任何一條出界即整體攔截
    for i in sel:
        _safe_member_path(dest, i["name"])
        if i.get("is_link") and i.get("linkname"):
            ln = i["linkname"]
            if ln.startswith("/") or ".." in PurePosixPath(ln.replace("\\", "/")).parts:
                raise UnsafeArchiveError(f"已攔截出界連結：{i['name']} -> {ln}")
    total = sum(i["size"] or 0 for i in sel)
    comp = path.stat().st_size or 1
    if not allow_bomb and (total > max_total_size or (total > 100 * 1024 * 1024 and total / comp > max_ratio)):
        raise UnsafeArchiveError(f"解壓炸彈防護：解壓後約 {total} bytes（壓縮率 {total/comp:.0f}x），超出上限。如確認安全，請在進階設定放寬上限。")
    done_files, skipped, written = 0, [], 0
    try:
        if _is_zip_kind(path):
            try:
                import pyzipper; ZF = pyzipper.AESZipFile
            except ImportError:
                ZF = zipfile.ZipFile
            with ZF(path, "r") as zf:
                if password: zf.setpassword(password.encode())
                for info in zf.infolist():
                    if wanted is not None and info.filename not in wanted: continue
                    _check_cancel(cancel)
                    rel = _strip_prefix(info.filename, strip_prefix)
                    if not rel:
                        continue
                    target = _safe_member_path(dest, rel)
                    if info.is_dir():
                        target.mkdir(parents=True, exist_ok=True); continue
                    # 符號連結（unix mode）
                    mode = (info.external_attr >> 16) & 0o170000
                    if mode == 0o120000:
                        link = zf.read(info).decode("utf-8", "ignore")
                        if link.startswith("/") or ".." in PurePosixPath(link).parts:
                            raise UnsafeArchiveError(f"已攔截出界符號連結：{info.filename}")
                        skipped.append(info.filename); continue
                    real = _resolve_overwrite(target, overwrite_policy, confirm)
                    if real is None:
                        skipped.append(info.filename); continue
                    real.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info) as src, open(real, "wb") as out:
                        shutil.copyfileobj(src, out, 1024 * 256)
                    done_files += 1; written += info.file_size
                    if progress: progress(done_files / max(1, len(sel)), info.filename)
        elif kind == "7z":
            import py7zr
            # py7zr 直接解壓到暫存，再逐檔安全搬移（套用覆寫政策）
            with tempfile.TemporaryDirectory() as td:
                # 用檔案物件開啟：py7zr 對路徑開啟會平行解壓，實測有競態導致 CRC 錯誤；
                # 傳入 file object 會強制單執行緒，穩定可靠。
                with open(path, "rb") as _fh, py7zr.SevenZipFile(_fh, "r", password=password or None) as z:
                    if wanted is not None:
                        z.extract(path=td, targets=list(wanted))
                    else:
                        z.extractall(path=td)
                for i in sel:
                    _check_cancel(cancel)
                    src = Path(td) / i["name"]
                    rel = _strip_prefix(i["name"], strip_prefix)
                    if not rel:
                        continue
                    target = _safe_member_path(dest, rel)
                    if i["is_dir"] or src.is_dir():
                        target.mkdir(parents=True, exist_ok=True); continue
                    if not src.exists(): continue
                    if src.is_symlink():
                        skipped.append(i["name"]); continue
                    real = _resolve_overwrite(target, overwrite_policy, confirm)
                    if real is None:
                        skipped.append(i["name"]); continue
                    real.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src, real)
                    done_files += 1; written += src.stat().st_size
                    if progress: progress(done_files / max(1, len(sel)), i["name"])
        elif kind.startswith("tar"):
            tf = _open_tar_read(path)
            with tf:
                for m in tf.getmembers():
                    if wanted is not None and m.name not in wanted: continue
                    _check_cancel(cancel)
                    rel = _strip_prefix(m.name, strip_prefix)
                    if not rel:
                        continue
                    target = _safe_member_path(dest, rel)
                    if m.isdir():
                        target.mkdir(parents=True, exist_ok=True); continue
                    if m.issym() or m.islnk():
                        # 連結預設唔建立（防出界），記錄跳過
                        skipped.append(m.name); continue
                    if not m.isfile():
                        skipped.append(m.name); continue
                    real = _resolve_overwrite(target, overwrite_policy, confirm)
                    if real is None:
                        skipped.append(m.name); continue
                    real.parent.mkdir(parents=True, exist_ok=True)
                    src = tf.extractfile(m)
                    with open(real, "wb") as out:
                        shutil.copyfileobj(src, out, 1024 * 256)
                    done_files += 1; written += m.size
                    if progress: progress(done_files / max(1, len(sel)), m.name)
        elif kind in SINGLE_FORMATS:
            target = _safe_member_path(dest, _single_inner_name(path))
            real = _resolve_overwrite(target, overwrite_policy, confirm)
            if real is None:
                skipped.append(target.name)
            else:
                _extract_single(path, kind, real, cancel)
                done_files = 1; written = real.stat().st_size
        elif kind == "external":
            r = _external_extract(path, dest, password, overwrite_policy, strip_prefix=strip_prefix)
            done_files, written = r["files"], r["bytes"]
        else:
            raise ArchiveError(f"不支援的格式：{path.suffix}")
    except ArchiveError:
        raise
    except Exception as e:
        msg = str(e).lower()
        if password or "password" in msg or "bad crc" in msg or "encrypted" in msg:
            raise ArchiveError("解壓失敗：密碼不正確，或檔案已損壞。請核對密碼再試。") from e
        raise ArchiveError(f"解壓失敗：{e}") from e
    return {"dest": str(dest), "files": done_files, "bytes": written, "skipped": skipped,
            "warnings": extract_warnings, "mojibake": extract_mojibake, "smart_mode": smart_mode}

def _extract_single(path, kind, real, cancel=None):
    if kind == "gz": fh = gzip.open(path, "rb")
    elif kind == "bz2": fh = bz2.open(path, "rb")
    elif kind in ("xz", "lzma"): fh = lzma.open(path, "rb")
    elif kind == "zst":
        try:
            import zstandard
            raw = open(path, "rb")
            fh = zstandard.ZstdDecompressor().stream_reader(raw)
        except ImportError:
            if not shutil.which("zstd"):
                raise ArchiveError("ZST 需要 zstandard 套件或 zstd 指令。")
            subprocess.run(["zstd", "-d", "-q", "-f", str(path), "-o", str(real)], check=True); return
    elif kind == "br":
        import brotli
        data = brotli.decompress(Path(path).read_bytes())
        real.write_bytes(data); return
    elif kind == "lz4":
        import lz4.frame
        fh = lz4.frame.open(path, "rb")
    else:
        raise ArchiveError(f"不支援單檔格式 {kind}")
    with fh, open(real, "wb") as out:
        while True:
            _check_cancel(cancel)
            c = fh.read(1024 * 256)
            if not c: break
            out.write(c)

# ---------- 外部引擎（RAR/ISO 等只讀） ----------
def _external_cmd():
    for exe in ("7z", "7zz", "7za"):
        if shutil.which(exe): return ("7z", exe)
    if shutil.which("bsdtar"): return ("bsdtar", "bsdtar")
    if shutil.which("unrar"): return ("unrar", "unrar")
    return None

def _external_list(path, password=None):
    cmd = _external_cmd()
    if not cmd:
        raise ArchiveError(f"{Path(path).suffix} 需要外部引擎解壓：請安裝 7-Zip（7z）或 bsdtar（libarchive）或 unrar，安裝後重開程式即可啟用。")
    kind, exe = cmd
    if kind == "7z":
        args = [exe, "l", "-slt", str(path)] + ([f"-p{password}"] if password else [])
        r = subprocess.run(args, capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            raise ArchiveError("外部引擎開啟失敗：可能需要密碼或檔案損壞。")
        items, cur = [], {}
        for line in r.stdout.splitlines():
            if line.startswith("Path = "):
                if cur.get("name"): items.append(cur)
                cur = {"name": line[7:], "size": 0, "compressed": None, "is_dir": False, "ratio": None}
            elif line.startswith("Size = ") and cur:
                try: cur["size"] = int(line[7:])
                except Exception: pass
            elif line.startswith("Folder = +") and cur:
                cur["is_dir"] = True
        if cur.get("name"): items.append(cur)
        # 第一項通常係壓縮檔本身
        return [i for i in items if i["name"] != str(path)][:] or items
    if kind == "bsdtar":
        r = subprocess.run([exe, "-tf", str(path)], capture_output=True, text=True, timeout=120)
        if r.returncode != 0: raise ArchiveError("bsdtar 開啟失敗。")
        return [{"name": n, "size": None, "compressed": None, "is_dir": n.endswith("/"), "ratio": None}
                for n in r.stdout.splitlines() if n]
    r = subprocess.run([exe, "lb", str(path)], capture_output=True, text=True, timeout=120)
    if r.returncode != 0: raise ArchiveError("unrar 開啟失敗：可能需要密碼。")
    return [{"name": n, "size": None, "compressed": None, "is_dir": False, "ratio": None}
            for n in r.stdout.splitlines() if n]

def _external_extract(path, dest, password, overwrite_policy, strip_prefix=None):
    items = _external_list(path, password)
    for i in items:  # 先驗路徑
        _safe_member_path(dest, i["name"])
    kind, exe = _external_cmd()
    with tempfile.TemporaryDirectory() as td:
        if kind == "7z":
            args = [exe, "x", "-y", f"-o{td}", str(path)] + ([f"-p{password}"] if password else [])
        elif kind == "bsdtar":
            args = [exe, "-xf", str(path), "-C", td]
        else:
            args = [exe, "x", "-y", str(path), td + os.sep] + ([f"-p{password}"] if password else [])
        r = subprocess.run(args, capture_output=True, text=True, timeout=3600)
        if r.returncode != 0:
            raise ArchiveError("外部引擎解壓失敗：可能密碼錯誤或檔案損壞。")
        files = written = 0
        for root, dirs, fs in os.walk(td):
            for f in fs:
                src = Path(root) / f
                rel = _strip_prefix(src.relative_to(td).as_posix(), strip_prefix)
                if not rel:
                    continue
                target = _safe_member_path(dest, rel)
                real = _resolve_overwrite(target, overwrite_policy)
                if real is None: continue
                real.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, real); files += 1; written += src.stat().st_size
        return {"files": files, "bytes": written}

# ---------- 分割／合併／parity ----------
def split_file(path, size, out_dir=None) -> list[Path]:
    path = Path(path); size = int(size)
    if size <= 0: raise ArchiveError("分割大小必須大於 0")
    out_dir = Path(out_dir) if out_dir else path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    parts, idx = [], 1
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(size)
            if not chunk: break
            part = out_dir / f"{path.name}.{idx:03d}"
            part.write_bytes(chunk); parts.append(part); idx += 1
    return parts

def find_parts(first) -> list[Path]:
    first = Path(first)
    m = re.match(r"^(.*)\.(\d{3})$", first.name)
    if not m:
        raise ArchiveError("請揀分割檔第一部分（.001）")
    base, parts, idx = m.group(1), [], 1
    while True:
        p = first.parent / f"{base}.{idx:03d}"
        if not p.exists(): break
        parts.append(p); idx += 1
    if not parts:
        raise ArchiveError("找不到分割部分")
    return parts

def join_files(first, output=None) -> Path:
    parts = find_parts(first)
    base = re.match(r"^(.*)\.\d{3}$", Path(first).name).group(1)
    output = Path(output) if output else Path(first).parent / base
    with open(output, "wb") as out:
        for p in parts:
            with open(p, "rb") as fh:
                shutil.copyfileobj(fh, out, 1024 * 256)
    return output

def parity_create(parts, parity_path=None) -> Path:
    """簡單 XOR parity：可復原其中一個遺失／損壞部分。"""
    parts = [Path(p) for p in parts]
    if len(parts) < 2:
        raise ArchiveError("parity 需要至少 2 個分割部分")
    sizes = [p.stat().st_size for p in parts]
    maxlen = max(sizes)
    xored = bytearray(maxlen)
    for p in parts:
        data = p.read_bytes()
        for i, b in enumerate(data):
            xored[i] ^= b
    parity_path = Path(parity_path) if parity_path else parts[0].with_suffix(parts[0].suffix + ".par")
    header = json.dumps({"magic": "AFPAR1", "parts": [p.name for p in parts], "sizes": sizes,
                         "sha256": [sha256_file(p) for p in parts]}).encode()
    parity_path.write_bytes(b"AFPAR1\n" + str(len(header)).encode() + b"\n" + header + bytes(xored))
    return parity_path

def parity_recover(parity_path, parts_dir=None) -> dict:
    parity_path = Path(parity_path)
    raw = parity_path.read_bytes()
    magic, rest = raw.split(b"\n", 1)
    if magic != b"AFPAR1":
        raise ArchiveError("不是 ArchiveForge parity 檔")
    hlen_s, rest = rest.split(b"\n", 1)
    hlen = int(hlen_s); header = json.loads(rest[:hlen]); xored = bytearray(rest[hlen:])
    folder = Path(parts_dir) if parts_dir else parity_path.parent
    missing = []
    for name, size, digest in zip(header["parts"], header["sizes"], header["sha256"]):
        p = folder / name
        if not p.exists() or p.stat().st_size != size or sha256_file(p) != digest:
            missing.append((name, size, digest))
    if not missing:
        return {"recovered": None, "note": "全部部分完整，唔使復原"}
    if len(missing) > 1:
        raise ArchiveError(f"有 {len(missing)} 個部分遺失／損壞，XOR parity 只可復原其中一個。")
    name, size, digest = missing[0]
    result = bytearray(xored)
    for other in header["parts"]:
        if other == name: continue
        data = (folder / other).read_bytes()
        for i, b in enumerate(data):
            result[i] ^= b
    out = folder / name
    out.write_bytes(bytes(result[:size]))
    if sha256_file(out) != digest:
        raise ArchiveError("復原後校驗失敗，parity 或其他部分可能已損壞。")
    return {"recovered": str(out), "sha256_ok": True}

# ---------- 校驗／重複／效能／密碼 ----------
def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(1024 * 256), b""):
            h.update(c)
    return h.hexdigest()

def checksum_create(files, out_path) -> Path:
    lines = [f"{sha256_file(f)}  {Path(f).name}" for f in files]
    Path(out_path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return Path(out_path)

def checksum_verify(checksum_path, base_dir=None) -> list[dict]:
    base = Path(base_dir) if base_dir else Path(checksum_path).parent
    results = []
    for line in Path(checksum_path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line: continue
        digest, _, name = line.partition("  ")
        if not name:
            digest, _, name = line.partition(" ")
        p = base / name.strip().lstrip("*")
        if not p.exists():
            results.append({"file": name, "ok": False, "error": "檔案不存在"})
        else:
            results.append({"file": name, "ok": sha256_file(p) == digest.strip().lower()})
    return results

def duplicate_report(inputs) -> list[dict]:
    """重複檔報告（只報告，永不自動刪除）。
    先按大小分組，只 hash 同大小檔案（快好多，唔使讀晒成個資料夾）；
    零位元組檔唔列（冇可回收空間，免噪音）；同一 inode（硬連結）只計一份可回收。"""
    by_size = {}
    seen_paths = set()
    for src, arc, is_dir in collect_files(inputs):
        if is_dir: continue
        key = str(src.resolve()) if src.exists() else str(src)
        if key in seen_paths: continue
        seen_paths.add(key)
        size = src.stat().st_size
        if size == 0: continue
        by_size.setdefault(size, []).append(src)
    by_hash = {}
    for size, paths in by_size.items():
        if len(paths) < 2: continue
        for src in paths:
            by_hash.setdefault((size, sha256_file(src)), []).append(src)
    groups = []
    for (size, digest), paths in by_hash.items():
        if len(paths) < 2: continue
        inodes = set()
        for p in paths:
            try: inodes.add((p.stat().st_dev, p.stat().st_ino))
            except OSError: inodes.add((None, str(p)))
        wasted = size * max(0, len(inodes) - 1)
        groups.append({"size": size, "sha256": digest,
                       "files": sorted(str(p) for p in paths),
                       "count": len(paths), "wasted": wasted,
                       "hardlinks_only": wasted == 0})
    return sorted(groups, key=lambda g: (-g["wasted"], -g["size"]))

def duplicate_summary(inputs) -> dict:
    groups = duplicate_report(inputs)
    return {"groups": len(groups),
            "files": sum(g["count"] for g in groups),
            "wasted_bytes": sum(g["wasted"] for g in groups),
            "report": groups}

def benchmark(size_mb=8) -> list[dict]:
    import zlib
    rng = secrets.token_bytes(1024 * 64)
    text = ("ArchiveForge 壓縮效能小測 benchmark 0123456789 " * 2000).encode()
    data = (text * ((size_mb * 1024 * 1024) // max(1, len(text)) + 1))[:size_mb * 1024 * 1024]
    rows = []
    def run(name, fn):
        t0 = time.time(); out = fn(data); dt = time.time() - t0
        rows.append({"method": name, "seconds": round(dt, 3), "size": len(out),
                     "ratio": round(len(out) / len(data), 4),
                     "mb_per_s": round(len(data) / 1024 / 1024 / dt, 1) if dt else None})
    run("Deflate-1（快）", lambda d: zlib.compress(d, 1))
    run("Deflate-6（平衡）", lambda d: zlib.compress(d, 6))
    run("Deflate-9（細）", lambda d: zlib.compress(d, 9))
    run("LZMA-6", lambda d: lzma.compress(d, preset=6))
    run("BZip2-9", lambda d: bz2.compress(d, 9))
    if _opt("zstandard"):
        import zstandard
        run("Zstd-3（快）", lambda d: zstandard.ZstdCompressor(level=3).compress(d))
        run("Zstd-19（細）", lambda d: zstandard.ZstdCompressor(level=19).compress(d))
    if _opt("brotli"):
        import brotli
        run("Brotli-6", lambda d: brotli.compress(d, quality=6))
    if _opt("lz4"):
        import lz4.frame
        run("LZ4（最快）", lambda d: lz4.frame.compress(d))
    return rows

def password_strength(pw: str) -> dict:
    # label/tips 保留中文（向後相容）；label_code/tip_codes 俾 GUI 三語顯示
    if not pw:
        return {"score": 0, "label": "未輸入", "label_code": "pw_none",
                "tips": ["請輸入密碼"], "tip_codes": ["pw_tip_enter"]}
    score, tips, codes = 0, [], []
    if len(pw) >= 8: score += 1
    else: tips.append("至少 8 個字"); codes.append("pw_tip_len8")
    if len(pw) >= 14: score += 1
    else: tips.append("14 個字以上更安全"); codes.append("pw_tip_len14")
    classes = sum(bool(re.search(p, pw)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))
    score += max(0, classes - 1)
    if classes < 3: tips.append("混合大小寫、數字同符號"); codes.append("pw_tip_mix")
    if re.search(r"(.)\1\1", pw): score -= 1; tips.append("避免重複字元"); codes.append("pw_tip_repeat")
    score = max(0, min(5, score))
    label = ["好弱", "弱", "一般", "良好", "強", "好強"][score]
    return {"score": score, "label": label, "label_code": f"pw_label_{score}",
            "tips": tips, "tip_codes": codes}

def generate_password(length=18) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_=+"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(max(12, length)))
        if password_strength(pw)["score"] >= 4:
            return pw

# ---------- 轉換／加入移除改名 ----------
def convert_archive(src, dest, fmt=None, password=None, new_password=None, level=6, method=None,
                    header_encryption=False, progress=None, cancel=None):
    with tempfile.TemporaryDirectory() as td:
        extract(src, td, password=password, overwrite_policy="overwrite", progress=progress, cancel=cancel)
        items = [str(p) for p in sorted(Path(td).iterdir())]
        if not items:
            raise ArchiveError("原壓縮檔係空嘅，冇嘢可轉換")
        return compress(items, dest, fmt=fmt, level=level, method=method,
                        password=new_password, header_encryption=header_encryption,
                        progress=progress, cancel=cancel)

def modify_archive(path, add=None, remove=None, rename=None, password=None, level=6):
    """ZIP/7z 以安全重寫方式加入／移除／改名。rename: {舊名: 新名}"""
    path = Path(path); kind = archive_kind(path)
    if kind not in ("zip", "7z"):
        raise ArchiveError("加入／移除／改名只支援 ZIP 同 7z（以重寫方式）")
    rename = rename or {}; remove = set(remove or [])
    with tempfile.TemporaryDirectory() as td:
        extract(path, td, password=password, overwrite_policy="overwrite")
        for name in remove:
            p = _safe_member_path(Path(td), name)
            if p.is_dir(): shutil.rmtree(p, ignore_errors=True)
            elif p.exists(): p.unlink()
        for old, new in rename.items():
            src = _safe_member_path(Path(td), old); dst = _safe_member_path(Path(td), new)
            if not src.exists(): raise ArchiveError(f"找不到要改名嘅檔案：{old}")
            dst.parent.mkdir(parents=True, exist_ok=True); src.rename(dst)
        for item in (add or []):
            src = Path(item)
            if not src.exists(): raise ArchiveError(f"找不到要加入嘅檔案：{item}")
            dst = Path(td) / src.name
            if src.is_dir(): shutil.copytree(src, dst, dirs_exist_ok=True)
            else: shutil.copyfile(src, dst)
        items = [str(p) for p in sorted(Path(td).iterdir())]
        tmp = path.with_name(path.name + ".new")
        compress(items, tmp, fmt=kind, level=level, password=password,
                 header_encryption=bool(password and kind == "7z"))
        os.replace(tmp, path)
    return {"output": str(path), "files": len(list_archive(path, password=password))}

def secure_delete(path, confirm=False):
    """安全刪除（覆寫後刪除）。預設關閉，必須二次確認（confirm=True）。SSD 上效果有限，如實標示。"""
    if not confirm:
        raise ArchiveError("安全刪除需要二次確認")
    p = Path(path)
    if p.is_dir():
        for f in sorted(p.rglob("*"), reverse=True):
            if f.is_file(): secure_delete(f, confirm=True)
            elif f.is_dir():
                try: f.rmdir()
                except Exception: pass
        p.rmdir(); return True
    size = p.stat().st_size
    with open(p, "r+b") as fh:
        fh.write(secrets.token_bytes(min(size, 1024 * 1024)) * max(1, size // (1024 * 1024) + 1))
        fh.truncate(size); fh.flush(); os.fsync(fh.fileno())
    p.unlink()
    return True

def diagnostics() -> dict:
    import platform, sys
    return {"app": "壓縮鍛造坊 ArchiveForge Pro by LightSalt", "version": VERSION, "python": sys.version,
            "platform": platform.platform(), "engines": detect_engines(),
            "formats": format_support()}
