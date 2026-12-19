#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""壓縮鍛造坊 ArchiveForge Pro by LightSalt v1.2.0 — 圖形介面（普通／進階模式、三語）+ 指令版 CLI。
用法：python archiveforge.py            開啟圖形介面
      python archiveforge.py compress|extract|list|test|convert|split|join|checksum ...  CLI
密碼只存工作階段，永不寫入設定檔或日誌。
"""
from __future__ import annotations
import argparse, json, os, queue, subprocess, sys, threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import archiveforge_core as core

# ---- 溫和新版本提示（update_check.py；失敗靜默、唔阻啟動/主要功能）----
try:
    import update_check as _uc
except Exception:  # 單檔運行搵唔到模組時靜默停用提示
    _uc = None
def _update_state_path():
    return Path.home() / ".archiveforge" / "update_check.json"
def _check_update_cli(lang="zh-Hant"):
    if _uc is None:
        print("暫時未能檢查新版本，唔影響使用。"); return 0
    return _uc.cli_check(core.VERSION, lang, _update_state_path())
def _schedule_update_gui(root, lang_getter):
    if _uc is not None:
        try: _uc.schedule_gui_check(root, core.VERSION, lang_getter, _update_state_path())
        except Exception: pass
def _cli_update_notice_start():
    try: return _uc.start_cli_notice(core.VERSION, _update_state_path()) if _uc else None
    except Exception: return None
def _cli_update_notice_finish(q, lang="zh-Hant"):
    if q is not None and _uc is not None:
        try: _uc.print_cli_notice_if_ready(q, lang)
        except Exception: pass

# 顯示名（中文主名＋英文名）；倉庫名、識別碼、設定路徑等不隨改名變更
APP_NAMES = {
    "zh_Hant": "壓縮鍛造坊 ArchiveForge Pro by LightSalt",
    "zh_Hans": "压缩锻造坊 ArchiveForge Pro by LightSalt",
    "en": "ArchiveForge Pro by LightSalt",
}
APP = APP_NAMES["zh_Hant"]
SETTINGS_PATH = Path.home() / ".archiveforge" / "settings.json"
PROFILES_PATH = Path.home() / ".archiveforge" / "profiles.json"

I18N = {
 "zh_Hant": {"app_name": APP_NAMES["zh_Hant"], "normal": "普通模式", "advanced": "進階模式", "step1": "1. 揀檔案或資料夾", "step2": "2. 揀用途",
   "step3": "3. 一鍵開始", "add_files": "加入檔案", "add_folder": "加入資料夾", "clear": "清除",
   "start": "開始", "cancel": "取消", "ready": "準備好", "done": "完成！", "failed": "失敗",
   "share": "分享畀人\nZIP，邊度都開到", "smallest": "最細檔案\n7z 高壓縮", "fast": "快速備份\n快速度",
   "encrypt": "加密分享\n7z AES-256＋檔名加密", "email": "電郵附件\n自動分割 20MB",
   "extract_preset": "解壓檔案\n智能揀資料夾",
   "password": "密碼", "password_hint": "請記住密碼，唔見咗就開唔返。密碼唔會儲存。",
   "output": "輸出位置", "browse": "瀏覽", "language": "語言", "font": "字體大小",
   "queue": "批量佇列", "add_queue": "加入佇列", "run_queue": "執行佇列",
   "open_folder": "完成後開啟資料夾", "about": "關於", "tools": "工具", "settings_tab": "壓縮設定",
   "browse_tab": "瀏覽／解壓", "format": "格式", "method": "編碼方式", "level": "壓縮等級 (0-9)",
   "split": "分割大小 (MB，0=不分割)", "dict": "字典大小 (MB，7z)", "header_enc": "檔名加密（標頭加密）",
   "exclude": "排除規則 (glob，逗號分隔)", "include": "只包含 (glob，逗號分隔)",
   "hidden": "包含隱藏檔", "follow": "跟隨連結", "path_mode": "路徑模式",
   "overwrite": "覆寫政策", "cmd_preview": "指令預覽", "copy_cmd": "複製指令",
   "gen_pw": "產生密碼", "strength": "強度", "profile": "預設組合", "save_profile": "儲存組合",
   "load_profile": "載入組合", "list_btn": "列出內容", "test_btn": "完整性測試",
   "extract_btn": "解壓", "extract_sel": "解壓已選", "convert_btn": "格式轉換",
   "add_to": "加入檔案到壓縮檔", "remove_sel": "移除已選", "rename_sel": "改名已選",
   "checksum_btn": "產生 SHA-256 校驗檔", "verify_btn": "驗證校驗檔",
   "split_btn": "分割檔案", "join_btn": "合併分割檔", "parity_btn": "產生復原檔 (parity)",
   "parity_fix": "用復原檔修復", "bench_btn": "壓縮效能小測", "dup_btn": "重複檔案報告",
   "diag_btn": "匯出診斷報告", "secure_del": "安全刪除（需二次確認）",
   "drag_hint": "拖放：需 tkinterdnd2（未安裝時請用按鈕加入）",
   "no_files": "請先加入檔案或資料夾。", "need_pw": "加密分享需要輸入密碼。",
   "rar_note": "RAR 建立屬專有格式，不支援；RAR 解壓需外部 7z/bsdtar/unrar 引擎。",
   "smart_extract": "智能解壓（防散落，唔多包一層）",
   "plan_title": "解壓預覽", "plan_dest": "將會解壓到", "plan_files": "檔案數目",
   "plan_single_root": "單一根資料夾：直接用原資料夾名，唔多包一層",
   "plan_wrap": "多個散檔：自動入同名資料夾，防散落",
   "plan_single_file": "單一檔案：直接放目的地",
   "plan_empty": "壓縮檔入面冇檔案",
   "warn_head": "⚠ 警告（只標示，唔會自動執行或刪除）",
   "warn_dangerous_ext": "可執行／安裝檔，開啟前請確認來源",
   "warn_double_ext": "雙副檔名偽裝（扮文件／圖片）",
   "warn_traversal": "路徑穿越，將會被攔截",
   "warn_absolute_path": "絕對路徑，將會被攔截",
   "warn_bidi_spoof": "隱藏方向控制字元，可能偽裝檔名",
   "warn_reserved_name": "Windows 保留名稱",
   "warn_trailing_dot_space": "檔名尾有點或空格（Windows 可能出問題）",
   "warn_link": "連結檔（解壓時預設唔建立）",
   "warn_link_escape": "出界連結，將會被攔截",
   "mojibake_head": "疑似亂碼檔名，修復候選預覽（唔會自動改名）",
   "confirm_extract": "確認照以上預覽解壓？", "high_contrast": "高對比", "pw_none": "未輸入", "pw_label_0": "好弱", "pw_label_1": "弱", "pw_label_2": "一般", "pw_label_3": "良好", "pw_label_4": "強", "pw_label_5": "好強", "pw_tip_enter": "請輸入密碼", "pw_tip_len8": "至少 8 個字", "pw_tip_len14": "14 個字以上更安全", "pw_tip_mix": "混合大小寫、數字同符號", "pw_tip_repeat": "避免重複字元", "shortcuts": "鍵盤快捷鍵",
   "shortcuts_body": "Ctrl+O 加入檔案\nCtrl+Shift+O 加入資料夾\nCtrl+Enter 開始\nCtrl+M 切換普通／進階模式\nCtrl+H 高對比開／關\nF1 顯示快捷鍵說明\nTab／Shift+Tab 逐個控制項移動",
},
 "zh_Hans": {"app_name": APP_NAMES["zh_Hans"], "normal": "普通模式", "advanced": "进阶模式", "step1": "1. 选择文件或文件夹", "step2": "2. 选择用途",
   "step3": "3. 一键开始", "add_files": "加入文件", "add_folder": "加入文件夹", "clear": "清除",
   "start": "开始", "cancel": "取消", "ready": "准备好", "done": "完成！", "failed": "失败",
   "share": "分享给人\nZIP，哪里都能开", "smallest": "最小文件\n7z 高压缩", "fast": "快速备份\n快速度",
   "encrypt": "加密分享\n7z AES-256＋文件名加密", "email": "电邮附件\n自动分割 20MB",
   "extract_preset": "解压文件\n智能选文件夹",
   "password": "密码", "password_hint": "请记住密码，丢了就打不开。密码不会储存。",
   "output": "输出位置", "browse": "浏览", "language": "语言", "font": "字体大小",
   "queue": "批量队列", "add_queue": "加入队列", "run_queue": "执行队列",
   "open_folder": "完成后打开文件夹", "about": "关于", "tools": "工具", "settings_tab": "压缩设置",
   "browse_tab": "浏览／解压", "format": "格式", "method": "编码方式", "level": "压缩等级 (0-9)",
   "split": "分割大小 (MB，0=不分割)", "dict": "字典大小 (MB，7z)", "header_enc": "文件名加密（标头加密）",
   "exclude": "排除规则 (glob，逗号分隔)", "include": "只包含 (glob，逗号分隔)",
   "hidden": "包含隐藏文件", "follow": "跟随链接", "path_mode": "路径模式",
   "overwrite": "覆盖政策", "cmd_preview": "指令预览", "copy_cmd": "复制指令",
   "gen_pw": "产生密码", "strength": "强度", "profile": "预设组合", "save_profile": "储存组合",
   "load_profile": "载入组合", "list_btn": "列出内容", "test_btn": "完整性测试",
   "extract_btn": "解压", "extract_sel": "解压已选", "convert_btn": "格式转换",
   "add_to": "加入文件到压缩档", "remove_sel": "移除已选", "rename_sel": "改名已选",
   "checksum_btn": "产生 SHA-256 校验档", "verify_btn": "验证校验档",
   "split_btn": "分割文件", "join_btn": "合并分割档", "parity_btn": "产生复原档 (parity)",
   "parity_fix": "用复原档修复", "bench_btn": "压缩效能小测", "dup_btn": "重复文件报告",
   "diag_btn": "导出诊断报告", "secure_del": "安全删除（需二次确认）",
   "drag_hint": "拖放：需 tkinterdnd2（未安装时请用按钮加入）",
   "no_files": "请先加入文件或文件夹。", "need_pw": "加密分享需要输入密码。",
   "rar_note": "RAR 建立属专有格式，不支援；RAR 解压需外部 7z/bsdtar/unrar 引擎。",
   "smart_extract": "智能解压（防散落，不多包一层）",
   "plan_title": "解压预览", "plan_dest": "将会解压到", "plan_files": "文件数目",
   "plan_single_root": "单一根文件夹：直接用原文件夹名，不多包一层",
   "plan_wrap": "多个散文件：自动入同名文件夹，防散落",
   "plan_single_file": "单一文件：直接放目的地",
   "plan_empty": "压缩档里面没有文件",
   "warn_head": "⚠ 警告（只标示，不会自动执行或删除）",
   "warn_dangerous_ext": "可执行／安装档，开启前请确认来源",
   "warn_double_ext": "双扩展名伪装（扮文件／图片）",
   "warn_traversal": "路径穿越，将会被拦截",
   "warn_absolute_path": "绝对路径，将会被拦截",
   "warn_bidi_spoof": "隐藏方向控制字符，可能伪装文件名",
   "warn_reserved_name": "Windows 保留名称",
   "warn_trailing_dot_space": "文件名尾有点或空格（Windows 可能出问题）",
   "warn_link": "链接档（解压时默认不建立）",
   "warn_link_escape": "出界链接，将会被拦截",
   "mojibake_head": "疑似乱码文件名，修复候选预览（不会自动改名）",
   "confirm_extract": "确认按以上预览解压？", "high_contrast": "高对比", "pw_none": "未输入", "pw_label_0": "很弱", "pw_label_1": "弱", "pw_label_2": "一般", "pw_label_3": "良好", "pw_label_4": "强", "pw_label_5": "很强", "pw_tip_enter": "请输入密码", "pw_tip_len8": "至少 8 个字", "pw_tip_len14": "14 个字以上更安全", "pw_tip_mix": "混合大小写、数字和符号", "pw_tip_repeat": "避免重复字符", "shortcuts": "键盘快捷键",
   "shortcuts_body": "Ctrl+O 加入文件\nCtrl+Shift+O 加入文件夹\nCtrl+Enter 开始\nCtrl+M 切换普通／进阶模式\nCtrl+H 高对比开／关\nF1 显示快捷键说明\nTab／Shift+Tab 逐个控件移动",
},
 "en": {"app_name": APP_NAMES["en"], "normal": "Normal mode", "advanced": "Advanced mode", "step1": "1. Choose files or folders", "step2": "2. Choose purpose",
   "step3": "3. One click to start", "add_files": "Add files", "add_folder": "Add folder", "clear": "Clear",
   "start": "Start", "cancel": "Cancel", "ready": "Ready", "done": "Done!", "failed": "Failed",
   "share": "Share with others\nZIP, opens anywhere", "smallest": "Smallest file\n7z high compression",
   "fast": "Fast backup\nSpeed first", "encrypt": "Encrypted share\n7z AES-256 + filename encryption",
   "email": "Email attachment\nAuto-split 20MB", "extract_preset": "Extract archive\nSmart folder choice",
   "password": "Password", "password_hint": "Remember it — lost password means no access. It is never stored.",
   "output": "Output", "browse": "Browse", "language": "Language", "font": "Font size",
   "queue": "Batch queue", "add_queue": "Add to queue", "run_queue": "Run queue",
   "open_folder": "Open folder when done", "about": "About", "tools": "Tools", "settings_tab": "Compression",
   "browse_tab": "Browse / Extract", "format": "Format", "method": "Method", "level": "Level (0-9)",
   "split": "Split size (MB, 0=off)", "dict": "Dictionary (MB, 7z)", "header_enc": "Encrypt filenames (header)",
   "exclude": "Exclude (glob, comma separated)", "include": "Include only (glob, comma separated)",
   "hidden": "Include hidden files", "follow": "Follow links", "path_mode": "Path mode",
   "overwrite": "Overwrite policy", "cmd_preview": "Command preview", "copy_cmd": "Copy command",
   "gen_pw": "Generate password", "strength": "Strength", "profile": "Profiles", "save_profile": "Save profile",
   "load_profile": "Load profile", "list_btn": "List contents", "test_btn": "Test integrity",
   "extract_btn": "Extract", "extract_sel": "Extract selected", "convert_btn": "Convert format",
   "add_to": "Add files to archive", "remove_sel": "Remove selected", "rename_sel": "Rename selected",
   "checksum_btn": "Create SHA-256 checksum", "verify_btn": "Verify checksum",
   "split_btn": "Split file", "join_btn": "Join parts", "parity_btn": "Create parity file",
   "parity_fix": "Repair with parity", "bench_btn": "Compression benchmark", "dup_btn": "Duplicate report",
   "diag_btn": "Export diagnostics", "secure_del": "Secure delete (confirm twice)",
   "drag_hint": "Drag & drop needs tkinterdnd2 (use buttons if unavailable)",
   "no_files": "Please add files or a folder first.", "need_pw": "Encrypted share needs a password.",
   "rar_note": "Creating RAR is proprietary and unsupported; extracting RAR needs external 7z/bsdtar/unrar.",
   "smart_extract": "Smart extract (no scatter, no extra folder)",
   "plan_title": "Extract preview", "plan_dest": "Will extract to", "plan_files": "Files",
   "plan_single_root": "Single root folder: kept as-is, no extra layer",
   "plan_wrap": "Loose files: grouped into a same-name folder",
   "plan_single_file": "Single file: placed directly in destination",
   "plan_empty": "Archive contains no files",
   "warn_head": "⚠ Warnings (flagged only — never auto-run or deleted)",
   "warn_dangerous_ext": "Executable/installer — verify the source before opening",
   "warn_double_ext": "Double-extension disguise (pretends to be a document/image)",
   "warn_traversal": "Path traversal — will be blocked",
   "warn_absolute_path": "Absolute path — will be blocked",
   "warn_bidi_spoof": "Hidden direction-control character, may disguise the name",
   "warn_reserved_name": "Windows reserved name",
   "warn_trailing_dot_space": "Trailing dot/space in name (may break on Windows)",
   "warn_link": "Link entry (not created on extract by default)",
   "warn_link_escape": "Link escaping destination — will be blocked",
   "mojibake_head": "Possible garbled filenames — repair candidates (not auto-renamed)",
   "confirm_extract": "Extract as previewed above?", "high_contrast": "High contrast", "pw_none": "Not entered", "pw_label_0": "Very weak", "pw_label_1": "Weak", "pw_label_2": "Fair", "pw_label_3": "Good", "pw_label_4": "Strong", "pw_label_5": "Very strong", "pw_tip_enter": "Enter a password", "pw_tip_len8": "At least 8 characters", "pw_tip_len14": "14+ characters is safer", "pw_tip_mix": "Mix upper/lower case, digits and symbols", "pw_tip_repeat": "Avoid repeated characters", "shortcuts": "Keyboard shortcuts",
   "shortcuts_body": "Ctrl+O Add files\nCtrl+Shift+O Add folder\nCtrl+Enter Start\nCtrl+M Toggle normal/advanced mode\nCtrl+H Toggle high contrast\nF1 Show shortcuts\nTab/Shift+Tab Move between controls",
},
}
PRESETS = {  # key: (fmt, level, method, split_mb, encrypt)
    "share": ("zip", 6, "deflate", 0, False), "smallest": ("7z", 9, "lzma2", 0, False),
    "fast": ("zip", 1, "deflate", 0, False), "encrypt": ("7z", 6, "lzma2", 0, True),
    "email": ("zip", 6, "deflate", 20, False), "extract_preset": (None, 6, None, 0, False),
}

def load_settings():
    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}

def save_settings(data):
    data = {k: v for k, v in data.items() if "password" not in k.lower()}
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

# ================= CLI =================
def _parse_size(s):
    if s is None: return None
    m = str(s).strip().upper()
    mult = 1
    for suf, mul in (("GB", 1024**3), ("MB", 1024**2), ("KB", 1024), ("G", 1024**3), ("M", 1024**2), ("K", 1024)):
        if m.endswith(suf):
            mult, m = mul, m[:-len(suf)]; break
    return int(float(m) * mult)

def cli(argv):
    p = argparse.ArgumentParser(prog="archiveforge", description=f"{APP} {core.VERSION} 指令版")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compress", help="壓縮"); c.add_argument("inputs", nargs="+")
    c.add_argument("-o", "--output", required=True); c.add_argument("-f", "--format")
    c.add_argument("-l", "--level", type=int, default=6); c.add_argument("-m", "--method")
    c.add_argument("--password"); c.add_argument("--header-encryption", action="store_true")
    c.add_argument("--split", help="分割大小，如 20MB"); c.add_argument("--dict-size", help="7z 字典，如 64MB")
    c.add_argument("--exclude", action="append", default=[]); c.add_argument("--include", action="append", default=[])
    c.add_argument("--no-hidden", action="store_true"); c.add_argument("--follow-links", action="store_true")
    c.add_argument("--path-mode", choices=["relative", "full", "flat"], default="relative")
    e = sub.add_parser("extract", help="解壓"); e.add_argument("archive"); e.add_argument("-d", "--dest", default=".")
    e.add_argument("--password"); e.add_argument("--smart", action="store_true")
    e.add_argument("--overwrite", choices=["ask", "skip", "overwrite", "rename"], default="rename")
    e.add_argument("--allow-bomb", action="store_true")
    li = sub.add_parser("list", help="列出內容（附危險檔／亂碼警告）"); li.add_argument("archive"); li.add_argument("--password")
    ins = sub.add_parser("inspect", help="解壓前檢查：智能解壓預覽＋危險檔＋亂碼檔名候選（唔解壓）")
    ins.add_argument("archive"); ins.add_argument("-d", "--dest", default="."); ins.add_argument("--password")
    t = sub.add_parser("test", help="完整性測試"); t.add_argument("archive"); t.add_argument("--password")
    cv = sub.add_parser("convert", help="格式轉換"); cv.add_argument("archive"); cv.add_argument("-o", "--output", required=True)
    cv.add_argument("-f", "--format"); cv.add_argument("--password"); cv.add_argument("--new-password")
    cv.add_argument("-l", "--level", type=int, default=6); cv.add_argument("-m", "--method")
    cv.add_argument("--header-encryption", action="store_true")
    sp = sub.add_parser("split", help="分割檔案"); sp.add_argument("file"); sp.add_argument("--size", required=True)
    sp.add_argument("--parity", action="store_true", help="同時產生 parity 復原檔")
    j = sub.add_parser("join", help="合併分割檔（揀 .001）"); j.add_argument("first"); j.add_argument("-o", "--output")
    cs = sub.add_parser("checksum", help="SHA-256 校驗"); cs.add_argument("files", nargs="*")
    cs.add_argument("-o", "--output"); cs.add_argument("--verify", help="驗證校驗檔")
    pa = sub.add_parser("parity", help="parity 復原"); pa.add_argument("parity_file")
    b = sub.add_parser("benchmark", help="壓縮效能小測")
    d = sub.add_parser("dupes", help="重複檔案報告（只報告，唔自動刪除）"); d.add_argument("inputs", nargs="+"); d.add_argument("--summary", action="store_true", help="連同組數／可回收空間摘要")
    sub.add_parser("engines", help="顯示可用引擎同格式支援")
    a = p.parse_args(argv)
    try:
        if a.cmd == "compress":
            r = core.compress(a.inputs, a.output, fmt=a.format, level=a.level, method=a.method,
                              password=a.password, header_encryption=a.header_encryption,
                              split_size=_parse_size(a.split), dict_size=_parse_size(a.dict_size),
                              include=a.include, exclude=a.exclude, hidden=not a.no_hidden,
                              follow_links=a.follow_links, path_mode=a.path_mode)
            print(json.dumps(r, ensure_ascii=False))
        elif a.cmd == "extract":
            r = core.extract(a.archive, a.dest, password=a.password, overwrite_policy=a.overwrite,
                             smart=a.smart, allow_bomb=a.allow_bomb)
            print(json.dumps(r, ensure_ascii=False))
        elif a.cmd == "list":
            for i in core.list_archive(a.archive, password=a.password):
                flags = "".join(f"  ⚠{w['code']}" for w in i.get("warnings", []))
                if i.get("mojibake"):
                    cand = i["mojibake"]["candidates"][0]["text"] if i["mojibake"]["candidates"] else "?"
                    flags += f"  ⚠mojibake→{cand}"
                print(f"{i['size'] if i['size'] is not None else '-':>12}  {i['compressed'] if i.get('compressed') is not None else '-':>12}  {i['name']}{flags}")
        elif a.cmd == "inspect":
            plan = core.smart_extract_plan(a.archive, a.dest, password=a.password)
            print(json.dumps(plan, ensure_ascii=False, indent=2))
        elif a.cmd == "test":
            print(json.dumps(core.test_archive(a.archive, password=a.password), ensure_ascii=False))
        elif a.cmd == "convert":
            print(json.dumps(core.convert_archive(a.archive, a.output, fmt=a.format, password=a.password,
                             new_password=a.new_password, level=a.level, method=a.method,
                             header_encryption=a.header_encryption), ensure_ascii=False))
        elif a.cmd == "split":
            parts = core.split_file(a.file, _parse_size(a.size))
            print("\n".join(str(x) for x in parts))
            if a.parity:
                print(core.parity_create(parts))
        elif a.cmd == "join":
            print(core.join_files(a.first, a.output))
        elif a.cmd == "checksum":
            if a.verify:
                res = core.checksum_verify(a.verify)
                for r in res: print(("OK  " if r["ok"] else "FAIL"), r["file"])
                return 0 if all(r["ok"] for r in res) else 1
            out = a.output or "checksums.sha256"
            print(core.checksum_create(a.files, out))
        elif a.cmd == "parity":
            print(json.dumps(core.parity_recover(a.parity_file), ensure_ascii=False))
        elif a.cmd == "benchmark":
            for r in core.benchmark():
                print(f"{r['method']:<18} {r['seconds']}s  ratio={r['ratio']}  {r['mb_per_s']} MB/s")
        elif a.cmd == "dupes":
            print(json.dumps(core.duplicate_summary(a.inputs) if a.summary else core.duplicate_report(a.inputs), ensure_ascii=False, indent=2))
        elif a.cmd == "engines":
            print(json.dumps(core.diagnostics(), ensure_ascii=False, indent=2))
    except core.ArchiveError as ex:
        print(f"錯誤：{ex}", file=sys.stderr); return 1
    return 0

# ================= GUI =================
def gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk
    settings = load_settings()
    root = tk.Tk(); root.geometry("980x820")
    lang = tk.StringVar(value=settings.get("language", "zh_Hant"))
    if lang.get() not in I18N: lang.set("zh_Hant")
    mode = tk.StringVar(value=settings.get("mode", "normal"))
    font_size = tk.IntVar(value=int(settings.get("font_size", 12)))
    high_contrast = tk.BooleanVar(value=bool(settings.get("high_contrast", False)))
    def T(k): return I18N[lang.get()].get(k, I18N["zh_Hant"].get(k, k))
    root.title(f"{T('app_name')} {core.VERSION}")
    _schedule_update_gui(root, lambda: lang.get())
    style = ttk.Style()
    def apply_font():
        f = ("TkDefaultFont", font_size.get()); big = ("TkDefaultFont", font_size.get() + 4, "bold")
        style.configure(".", font=f); style.configure("Big.TButton", font=big, padding=(14, 7))
        style.configure("Card.TRadiobutton", font=f, padding=(14, 10))
    _default_theme = style.theme_use()
    _hc_applied = [False]
    def apply_contrast():
        if not high_contrast.get() and not _hc_applied[0]:
            return  # 未開過高對比唔好掂預設主題
        # 高對比：黑底白字＋黃色重點（對比遠超 4.5:1），唔只靠顏色傳意，文字標籤照舊
        if high_contrast.get():
            try: style.theme_use("clam")
            except Exception: pass
            bg, fg, acc = "#000000", "#ffffff", "#ffff00"
            style.configure(".", background=bg, foreground=fg, fieldbackground=bg,
                            insertcolor=acc, bordercolor=acc, lightcolor=bg, darkcolor=bg)
            style.configure("TButton", background=bg, foreground=acc, bordercolor=acc)
            style.map("TButton", background=[("active", "#222222")], foreground=[("active", acc)])
            style.configure("TCheckbutton", background=bg, foreground=fg)
            style.map("TCheckbutton", background=[("active", "#222222"), ("selected", "#222222")],
                      foreground=[("active", acc), ("selected", acc)])
            style.configure("TRadiobutton", background=bg, foreground=fg)
            style.map("TRadiobutton", background=[("active", "#222222"), ("selected", "#222222")],
                      foreground=[("active", acc), ("selected", acc)])
            style.configure("TNotebook", background=bg, bordercolor=acc)
            style.configure("TNotebook.Tab", background=bg, foreground=fg)
            style.map("TNotebook.Tab", background=[("selected", "#222222")], foreground=[("selected", acc)])
            style.configure("Treeview", background=bg, foreground=fg, fieldbackground=bg)
            style.configure("Treeview.Heading", background="#222222", foreground=acc)
            root.configure(background=bg); _hc_applied[0] = True
        else:
            try: style.theme_use(_default_theme)
            except Exception: pass
            style.configure(".", background="", foreground="", fieldbackground="")
            root.configure(background=""); _hc_applied[0] = False
        apply_font()
        try:
            pw_hint.configure(foreground="#ffff00" if high_contrast.get() else "#666")
            drag_lbl.configure(foreground="#ffffff" if high_contrast.get() else "#888")
        except Exception:
            pass
        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, (tk.Listbox, tk.Text)):
                    if high_contrast.get():
                        c.configure(background="#000000", foreground="#ffffff",
                                    selectbackground="#ffff00", selectforeground="#000000")
                    else:
                        c.configure(background="white", foreground="black",
                                    selectbackground="#cce8ff", selectforeground="black")
                    if isinstance(c, tk.Text):
                        c.configure(insertbackground="#ffff00" if high_contrast.get() else "black")
                walk(c)
        walk(root)
    files = []          # 已揀檔案（切換模式保留）
    jobs = []           # 批量佇列
    cancel_event = threading.Event()
    ui_q = queue.Queue()

    # 頂欄
    top = ttk.Frame(root, padding=(16, 10)); top.pack(fill="x")
    app_lbl = ttk.Label(top, text=T("app_name"), font=("TkDefaultFont", 15, "bold"))
    app_lbl.pack(side="left")
    mode_btn = ttk.Button(top, command=lambda: set_mode("advanced" if mode.get() == "normal" else "normal"))
    mode_btn.pack(side="right", padx=6)
    lang_box = ttk.Combobox(top, values=["zh_Hant", "zh_Hans", "en"], textvariable=lang, width=9, state="readonly")
    lang_box.pack(side="right", padx=6); lang_box.bind("<<ComboboxSelected>>", lambda e: refresh_texts())
    ttk.Spinbox(top, from_=10, to=22, textvariable=font_size, width=4,
                command=lambda: (apply_font(), persist())).pack(side="right", padx=6)
    hc_btn = ttk.Checkbutton(top, variable=high_contrast, command=lambda: (apply_contrast(), persist()))
    hc_btn.pack(side="right", padx=6)
    sc_btn = ttk.Button(top, width=4, command=lambda: messagebox.showinfo(T("shortcuts"), T("shortcuts_body")))
    sc_btn.pack(side="right", padx=6)

    preset = tk.StringVar(value="share")
    password_var = tk.StringVar()   # 只存工作階段
    output_var = tk.StringVar()
    open_after = tk.BooleanVar(value=True)
    status = tk.StringVar(value=""); progress_var = tk.DoubleVar(value=0)

    # 普通模式
    normal_frame = ttk.Frame(root, padding=(20, 14))
    step1_lbl = ttk.Label(normal_frame); step1_lbl.pack(anchor="w")
    list_row = ttk.Frame(normal_frame); list_row.pack(fill="x", pady=(6, 10))
    file_list = tk.Listbox(list_row, height=4); file_list.pack(side="left", fill="x", expand=True)
    list_scroll = ttk.Scrollbar(list_row, orient="vertical", command=file_list.yview)
    list_scroll.pack(side="right", fill="y", padx=(6, 0))
    file_list.config(yscrollcommand=list_scroll.set)
    btn_row = ttk.Frame(normal_frame); btn_row.pack(fill="x", pady=(0, 2))
    b_add_files = ttk.Button(btn_row, style="Big.TButton", command=lambda: add_files()); b_add_files.pack(side="left", padx=6)
    b_add_folder = ttk.Button(btn_row, style="Big.TButton", command=lambda: add_folder()); b_add_folder.pack(side="left", padx=6)
    b_clear = ttk.Button(btn_row, command=lambda: clear_files()); b_clear.pack(side="left", padx=6)
    step2_lbl = ttk.Label(normal_frame); step2_lbl.pack(anchor="w", pady=(12, 4))
    cards = ttk.Frame(normal_frame); cards.pack(fill="x")
    card_btns = {}
    for i, key in enumerate(PRESETS):
        rb = ttk.Radiobutton(cards, value=key, variable=preset, style="Card.TRadiobutton",
                             command=lambda: sync_preset())
        rb.grid(row=i // 3, column=i % 3, sticky="nsew", padx=8, pady=6)
        card_btns[key] = rb
    for c in range(3): cards.columnconfigure(c, weight=1)
    pw_row = ttk.Frame(normal_frame); pw_row.pack(fill="x", pady=8)
    pw_lbl = ttk.Label(pw_row); pw_lbl.pack(side="left")
    ttk.Entry(pw_row, textvariable=password_var, show="•", width=28).pack(side="left", padx=8)
    pw_hint = ttk.Label(pw_row, foreground="#666"); pw_hint.pack(side="left", padx=(4, 0))
    out_row = ttk.Frame(normal_frame); out_row.pack(fill="x", pady=6)
    out_lbl = ttk.Label(out_row); out_lbl.pack(side="left")
    ttk.Entry(out_row, textvariable=output_var).pack(side="left", fill="x", expand=True, padx=8)
    b_browse = ttk.Button(out_row, command=lambda: browse_output()); b_browse.pack(side="left")
    step3_lbl = ttk.Label(normal_frame); step3_lbl.pack(anchor="w", pady=(12, 4))
    start_btn = ttk.Button(normal_frame, style="Big.TButton", command=lambda: start_job()); start_btn.pack(fill="x", pady=6)
    q_row = ttk.Frame(normal_frame); q_row.pack(fill="x", pady=(2, 0))
    b_add_q = ttk.Button(q_row, command=lambda: add_to_queue()); b_add_q.pack(side="left", padx=6)
    b_run_q = ttk.Button(q_row, command=lambda: run_queue()); b_run_q.pack(side="left", padx=6)
    q_lbl = ttk.Label(q_row); q_lbl.pack(side="left", padx=10)
    drag_lbl = ttk.Label(normal_frame, foreground="#888"); drag_lbl.pack(anchor="w", pady=(6, 0))
    # 拖放（tkinterdnd2 可用先啟用）
    try:
        from tkinterdnd2 import DND_FILES, TkinterDnD
        file_list.drop_target_register(DND_FILES)
        file_list.dnd_bind("<<Drop>>", lambda e: add_paths(root.tk.splitlist(e.data)))
        drag_ok = True
    except Exception:
        drag_ok = False

    # 進階模式
    adv_frame = ttk.Frame(root, padding=(16, 10))
    nb = ttk.Notebook(adv_frame); nb.pack(fill="both", expand=True)
    tab_set, tab_browse, tab_tools, tab_about = (ttk.Frame(nb, padding=(16, 12)) for _ in range(4))
    for tab in (tab_set, tab_browse, tab_tools, tab_about): nb.add(tab)
    fmt_var = tk.StringVar(value="zip"); method_var = tk.StringVar(value="deflate")
    level_var = tk.IntVar(value=6); split_var = tk.DoubleVar(value=0); dict_var = tk.DoubleVar(value=0)
    header_var = tk.BooleanVar(value=False); hidden_var = tk.BooleanVar(value=True)
    follow_var = tk.BooleanVar(value=False); path_var = tk.StringVar(value="relative")
    overwrite_var = tk.StringVar(value="rename"); include_var = tk.StringVar(); exclude_var = tk.StringVar()
    adv_labels = {}
    def adv_row(parent, row, key, widget):
        lbl = ttk.Label(parent); lbl.grid(row=row, column=0, sticky="w", padx=(0, 12), pady=4)
        adv_labels[key] = lbl; widget.grid(row=row, column=1, sticky="ew", pady=4)
        parent.columnconfigure(0, minsize=300); parent.columnconfigure(1, weight=1); return widget
    adv_row(tab_set, 0, "format", ttk.Combobox(tab_set, textvariable=fmt_var, values=core.CREATE_FORMATS, state="readonly"))
    adv_row(tab_set, 1, "method", ttk.Combobox(tab_set, textvariable=method_var,
            # PPMd 建立需外部 7-Zip（內置引擎不穩定已停用），GUI 唔提供以免誤選；CLI -m ppmd 有外部引擎時可用
            values=["deflate", "store", "bzip2", "lzma", "lzma2", "zstd", "brotli"], state="readonly"))
    adv_row(tab_set, 2, "level", ttk.Spinbox(tab_set, from_=0, to=9, textvariable=level_var))
    adv_row(tab_set, 3, "split", ttk.Entry(tab_set, textvariable=split_var))
    adv_row(tab_set, 4, "dict", ttk.Entry(tab_set, textvariable=dict_var))
    adv_row(tab_set, 5, "password", ttk.Entry(tab_set, textvariable=password_var, show="•"))
    pw_tools = ttk.Frame(tab_set); pw_tools.grid(row=6, column=1, sticky="w", pady=4)
    b_gen = ttk.Button(pw_tools, command=lambda: gen_password()); b_gen.pack(side="left")
    strength_lbl = ttk.Label(pw_tools); strength_lbl.pack(side="left", padx=10)
    password_var.trace_add("write", lambda *a: update_strength())
    chk_row = ttk.Frame(tab_set); chk_row.grid(row=7, column=1, sticky="w", pady=4)
    chk_header = ttk.Checkbutton(chk_row, variable=header_var); chk_header.pack(side="left", padx=(0, 18))
    chk_hidden = ttk.Checkbutton(chk_row, variable=hidden_var); chk_hidden.pack(side="left", padx=(0, 18))
    chk_follow = ttk.Checkbutton(chk_row, variable=follow_var); chk_follow.pack(side="left")
    adv_row(tab_set, 8, "path_mode", ttk.Combobox(tab_set, textvariable=path_var,
            values=["relative", "full", "flat"], state="readonly"))
    adv_row(tab_set, 9, "overwrite", ttk.Combobox(tab_set, textvariable=overwrite_var,
            values=["ask", "skip", "overwrite", "rename"], state="readonly"))
    adv_row(tab_set, 10, "include", ttk.Entry(tab_set, textvariable=include_var))
    adv_row(tab_set, 11, "exclude", ttk.Entry(tab_set, textvariable=exclude_var))
    profile_var = tk.StringVar()
    prof_lbl = ttk.Label(tab_set); prof_lbl.grid(row=12, column=0, sticky="w", padx=(0, 12), pady=4)
    adv_labels["profile"] = prof_lbl
    prof_row = ttk.Frame(tab_set); prof_row.grid(row=12, column=1, sticky="ew", pady=4)
    ttk.Entry(prof_row, textvariable=profile_var, width=18).pack(side="left")
    b_save_prof = ttk.Button(prof_row, command=lambda: save_profile()); b_save_prof.pack(side="left", padx=6)
    b_load_prof = ttk.Button(prof_row, command=lambda: load_profile()); b_load_prof.pack(side="left")
    cmd_lbl = ttk.Label(tab_set); cmd_lbl.grid(row=13, column=0, sticky="w", padx=(0, 12), pady=4)
    cmd_text = tk.Text(tab_set, height=2, width=40); cmd_text.grid(row=13, column=1, sticky="ew", pady=4)
    b_copy = ttk.Button(tab_set, command=lambda: copy_cmd()); b_copy.grid(row=14, column=1, sticky="w", pady=4)
    adv_start = ttk.Button(tab_set, style="Big.TButton", command=lambda: start_job(advanced=True))
    adv_start.grid(row=15, column=0, columnspan=2, sticky="ew", pady=(8, 2))
    # 瀏覽／解壓分頁
    arch_var = tk.StringVar()
    arch_row = ttk.Frame(tab_browse); arch_row.pack(fill="x", pady=(0, 6))
    ttk.Entry(arch_row, textvariable=arch_var).pack(side="left", fill="x", expand=True, padx=(0, 6))
    ttk.Button(arch_row, text="…", command=lambda: pick_archive()).pack(side="left")
    tree_row = ttk.Frame(tab_browse); tree_row.pack(fill="both", expand=True, pady=(4, 10))
    tree = ttk.Treeview(tree_row, columns=("size", "comp", "ratio", "warn"), show="tree headings", height=12)
    tree.heading("#0", text="Name"); tree.heading("size", text="Size")
    tree.heading("comp", text="Compressed"); tree.heading("ratio", text="Ratio")
    tree.heading("warn", text="⚠"); tree.column("warn", width=110, stretch=False)
    tree.pack(side="left", fill="both", expand=True)
    tree_scroll = ttk.Scrollbar(tree_row, orient="vertical", command=tree.yview)
    tree_scroll.pack(side="right", fill="y", padx=(6, 0))
    tree.config(yscrollcommand=tree_scroll.set)
    smart_var = tk.BooleanVar(value=True)
    chk_smart = ttk.Checkbutton(tab_browse, variable=smart_var); chk_smart.pack(anchor="w", pady=(0, 6))
    browse_btns = {}
    brow = ttk.Frame(tab_browse); brow.pack(fill="x")
    for i, (key, fn) in enumerate([("list_btn", lambda: do_list()), ("test_btn", lambda: do_test()),
                    ("extract_btn", lambda: do_extract(False)), ("extract_sel", lambda: do_extract(True)),
                    ("convert_btn", lambda: do_convert()), ("add_to", lambda: do_add_to()),
                    ("remove_sel", lambda: do_remove()), ("rename_sel", lambda: do_rename())]):
        b = ttk.Button(brow, command=fn)
        b.grid(row=i // 4, column=i % 4, sticky="ew", padx=4, pady=4); browse_btns[key] = b
    for c in range(4): brow.columnconfigure(c, weight=1)
    # 工具分頁
    tool_btns = {}
    for key, fn in [("checksum_btn", lambda: do_checksum()), ("verify_btn", lambda: do_verify()),
                    ("split_btn", lambda: do_split()), ("join_btn", lambda: do_join()),
                    ("parity_btn", lambda: do_parity()), ("parity_fix", lambda: do_parity_fix()),
                    ("bench_btn", lambda: do_bench()), ("dup_btn", lambda: do_dupes()),
                    ("diag_btn", lambda: do_diag()), ("secure_del", lambda: do_secure_delete())]:
        b = ttk.Button(tab_tools, command=fn); b.pack(fill="x", pady=4); tool_btns[key] = b
    tool_out = tk.Text(tab_tools, height=8, width=40); tool_out.pack(fill="both", expand=True, pady=(8, 0))
    about_text = tk.Text(tab_about, height=24, width=40); about_text.pack(fill="both", expand=True)

    # 底部進度
    bottom = ttk.Frame(root, padding=(16, 10)); bottom.pack(fill="x", side="bottom")
    ttk.Progressbar(bottom, variable=progress_var, maximum=1).pack(fill="x", pady=(0, 4))
    brow2 = ttk.Frame(bottom); brow2.pack(fill="x")
    ttk.Label(brow2, textvariable=status).pack(side="left")
    chk_open = ttk.Checkbutton(brow2, variable=open_after); chk_open.pack(side="right")
    cancel_btn = ttk.Button(brow2, command=lambda: cancel_event.set()); cancel_btn.pack(side="right", padx=6)

    def persist():
        save_settings({"language": lang.get(), "mode": mode.get(), "font_size": font_size.get(), "high_contrast": high_contrast.get()})
    def set_mode(m):
        mode.set(m)
        normal_frame.pack_forget(); adv_frame.pack_forget()
        (normal_frame if m == "normal" else adv_frame).pack(fill="both", expand=True)
        refresh_texts(); persist()
    def refresh_texts():
        root.title(f"{T('app_name')} {core.VERSION}"); app_lbl.config(text=T("app_name"))
        mode_btn.config(text=T("advanced") if mode.get() == "normal" else T("normal"))
        hc_btn.config(text=T("high_contrast")); sc_btn.config(text="F1")  # 頂欄唔逼，完整說明喺彈窗標題
        step1_lbl.config(text=T("step1"))
        step2_lbl.config(text=T("step2")); step3_lbl.config(text=T("step3"))
        b_add_files.config(text=T("add_files")); b_add_folder.config(text=T("add_folder"))
        b_clear.config(text=T("clear")); start_btn.config(text=T("start")); adv_start.config(text=T("start"))
        cancel_btn.config(text=T("cancel")); pw_lbl.config(text=T("password"))
        pw_hint.config(text=T("password_hint")); out_lbl.config(text=T("output"))
        b_browse.config(text=T("browse")); b_add_q.config(text=T("add_queue")); b_run_q.config(text=T("run_queue"))
        q_lbl.config(text=f"{T('queue')}: {len(jobs)}")
        drag_lbl.config(text=T("drag_hint") + (" ✓" if drag_ok else ""))
        for k, rb in card_btns.items(): rb.config(text=T(k))
        for k, lbl in adv_labels.items(): lbl.config(text=T(k))
        chk_header.config(text=T("header_enc")); chk_hidden.config(text=T("hidden"))
        chk_follow.config(text=T("follow")); b_gen.config(text=T("gen_pw"))
        b_save_prof.config(text=T("save_profile")); b_load_prof.config(text=T("load_profile"))
        cmd_lbl.config(text=T("cmd_preview")); b_copy.config(text=T("copy_cmd"))
        for k, b in browse_btns.items(): b.config(text=T(k))
        for k, b in tool_btns.items(): b.config(text=T(k))
        chk_open.config(text=T("open_folder")); chk_smart.config(text=T("smart_extract"))
        nb.tab(0, text=T("settings_tab")); nb.tab(1, text=T("browse_tab"))
        nb.tab(2, text=T("tools")); nb.tab(3, text=T("about"))
        status.set(T("ready")); update_strength(); update_cmd(); fill_about()
    def fill_about():
        lines = [f"{T('app_name')} {core.VERSION}", "", T("rar_note"), ""]
        for r in core.format_support():
            lines.append(f"{r['format']}: 建立={'✓' if r['create'] else '✗'} 解壓={'✓' if r['extract'] else '✗'} — {r['note']}")
        lines += ["", "引擎：" + json.dumps(core.detect_engines(), ensure_ascii=False)]
        about_text.delete("1.0", "end"); about_text.insert("1.0", "\n".join(lines))
    def update_strength():
        s = core.password_strength(password_var.get())
        strength_lbl.config(text=f"{T('strength')}: {T(s.get('label_code', '')) or s['label']} ({s['score']}/5) "
                            + "；".join(T(c) for c in s.get("tip_codes", [])))
    def gen_password():
        password_var.set(core.generate_password())
        messagebox.showinfo(T("app_name"), T("password_hint") + "\n" + password_var.get())
    def add_paths(paths):
        for p in paths:
            if p not in files:
                files.append(p); file_list.insert("end", p)
        suggest_output(); update_cmd()
    def add_files():
        add_paths(list(filedialog.askopenfilenames()))
    def add_folder():
        d = filedialog.askdirectory()
        if d: add_paths([d])
    def clear_files():
        files.clear(); file_list.delete(0, "end")
    def suggest_output():
        if not files: return
        fmt = PRESETS[preset.get()][0] or "zip"
        base = Path(files[0])
        ext = {"zip": ".zip", "7z": ".7z"}.get(fmt, "." + fmt)
        output_var.set(str(base.parent / (base.stem + ext)))
    def browse_output():
        p = filedialog.asksaveasfilename()
        if p: output_var.set(p)
    def sync_preset():
        fmt, lvl, method, split_mb, enc = PRESETS[preset.get()]
        if fmt: fmt_var.set(fmt)
        level_var.set(lvl)
        if method: method_var.set(method)
        split_var.set(split_mb); header_var.set(enc)
        suggest_output(); update_cmd()
    def current_job(advanced=False):
        if not advanced and preset.get() == "extract_preset":
            return {"kind": "extract", "inputs": list(files)}
        return {"kind": "compress", "inputs": list(files), "output": output_var.get(),
                "fmt": fmt_var.get(), "level": level_var.get(), "method": method_var.get(),
                "split_mb": split_var.get(), "dict_mb": dict_var.get(),
                "header": header_var.get(), "hidden": hidden_var.get(), "follow": follow_var.get(),
                "path_mode": path_var.get(), "overwrite": overwrite_var.get(),
                "include": [s.strip() for s in include_var.get().split(",") if s.strip()],
                "exclude": [s.strip() for s in exclude_var.get().split(",") if s.strip()],
                "password": password_var.get() or None}
    def update_cmd():
        j = current_job()
        if j["kind"] == "extract":
            cmd = f"python archiveforge.py extract \"{files[0] if files else '<archive>'}\" --smart"
        else:
            cmd = (f"python archiveforge.py compress {' '.join(repr(f) for f in files) or '<files>'} "
                   f"-o \"{output_var.get()}\" -f {fmt_var.get()} -l {level_var.get()} -m {method_var.get()}")
            if split_var.get(): cmd += f" --split {split_var.get():g}MB"
            if header_var.get(): cmd += " --header-encryption"
            # 密碼唔入指令預覽（避免外洩）
        cmd_text.delete("1.0", "end"); cmd_text.insert("1.0", cmd)
    def copy_cmd():
        root.clipboard_clear(); root.clipboard_append(cmd_text.get("1.0", "end").strip())
    def run_job(j):
        if j["kind"] == "extract":
            if not j["inputs"]: raise core.ArchiveError(T("no_files"))
            dest = Path(j["inputs"][0]).parent
            return core.extract(j["inputs"][0], dest, password=password_var.get() or None,
                                overwrite_policy=overwrite_var.get(), smart=True,
                                progress=lambda f, m: ui_q.put(("progress", f, m)), cancel=cancel_event)
        if not j["inputs"]: raise core.ArchiveError(T("no_files"))
        if PRESETS[preset.get()][4] and not j["password"] and mode.get() == "normal":
            raise core.ArchiveError(T("need_pw"))
        if not j["output"]: raise core.ArchiveError(T("output"))
        return core.compress(j["inputs"], j["output"], fmt=j["fmt"], level=j["level"], method=j["method"],
                             password=j["password"], header_encryption=j["header"],
                             split_size=int(j["split_mb"] * 1024 * 1024) or None,
                             dict_size=int(j["dict_mb"] * 1024 * 1024) or None,
                             include=j["include"], exclude=j["exclude"], hidden=j["hidden"],
                             follow_links=j["follow"], path_mode=j["path_mode"],
                             progress=lambda f, m: ui_q.put(("progress", f, m)), cancel=cancel_event)
    def worker(jobs_to_run):
        cancel_event.clear()
        for j in jobs_to_run:
            try:
                r = run_job(j)
                ui_q.put(("done", r, None))
            except Exception as ex:   # 失敗跳過，繼續下一個
                ui_q.put(("error", str(ex), None))
                if cancel_event.is_set(): break
        ui_q.put(("all_done", None, None))
    def start_job(advanced=False):
        j = current_job(advanced)
        if j["kind"] == "extract":
            if not j["inputs"]:
                messagebox.showerror(T("app_name"), T("no_files")); return
            if not confirm_plan(j["inputs"][0], Path(j["inputs"][0]).parent):
                return
        threading.Thread(target=worker, args=([j],), daemon=True).start()
    def add_to_queue():
        jobs.append(current_job(mode.get() == "advanced")); refresh_texts()
    def run_queue():
        todo, jobs_copy = list(jobs), None
        jobs.clear(); refresh_texts()
        threading.Thread(target=worker, args=(todo,), daemon=True).start()
    def poll_ui():
        try:
            while True:
                kind, a, b = ui_q.get_nowait()
                if kind == "progress":
                    progress_var.set(a); status.set(str(b))
                elif kind == "done":
                    progress_var.set(1); status.set(T("done") + " " + json.dumps(a, ensure_ascii=False)[:160])
                    if open_after.get() and isinstance(a, dict):
                        target = a.get("dest") or str(Path(a.get("output", ".")).parent)
                        open_folder(target)
                elif kind == "error":
                    status.set(T("failed") + "：" + str(a))
                    messagebox.showerror(T("app_name"), str(a))
                elif kind == "tool":
                    tool_out.delete("1.0", "end"); tool_out.insert("1.0", str(a))
        except queue.Empty:
            pass
        root.after(150, poll_ui)
    def open_folder(p):
        try:
            if sys.platform.startswith("win"): os.startfile(p)  # noqa
            elif sys.platform == "darwin": subprocess.Popen(["open", p])
            else: subprocess.Popen(["xdg-open", p])
        except Exception:
            pass
    def plan_text(plan):
        lines = [f"{T('plan_title')}", f"{T('plan_dest')}: {plan['dest']}",
                 T("plan_" + plan["mode"]) if ("plan_" + plan["mode"]) in I18N[lang.get()] else plan["mode"],
                 f"{T('plan_files')}: {plan['files']}"]
        if plan.get("warnings"):
            lines += ["", T("warn_head")]
            for w in plan["warnings"][:8]:
                lines.append(f"⚠ {w['name']} — {T('warn_' + w['code'])}")
            if len(plan["warnings"]) > 8:
                lines.append(f"… +{len(plan['warnings']) - 8}")
        if plan.get("mojibake"):
            lines += ["", T("mojibake_head")]
            for m in plan["mojibake"][:5]:
                cand = m["candidates"][0] if m["candidates"] else None
                lines.append(f"{m['name']} → {cand['text']} ({cand['encoding']})" if cand else m["name"])
        lines += ["", T("confirm_extract")]
        return "\n".join(lines)
    def confirm_plan(archive, dest, members=None):
        """解壓前預覽確認；回傳 True 先繼續。檢查失敗（如密碼錯）顯示錯誤並取消。"""
        try:
            plan = core.smart_extract_plan(archive, dest, password=password_var.get() or None, members=members)
        except Exception as ex:
            messagebox.showerror(T("app_name"), str(ex)); return False
        return messagebox.askyesno(T("plan_title"), plan_text(plan))
    # 瀏覽工具
    def pick_archive():
        p = filedialog.askopenfilename()
        if p: arch_var.set(p); do_list()
    def do_list():
        try:
            items = core.list_archive(arch_var.get(), password=password_var.get() or None)
            tree.delete(*tree.get_children())
            n_warn = 0
            for i in items:
                flags = [w["code"] for w in i.get("warnings", [])]
                if i.get("mojibake"): flags.append("mojibake")
                n_warn += len(flags)
                tree.insert("", "end", text=i["name"],
                            values=(i["size"], i.get("compressed"), i.get("ratio"),
                                    ("⚠ " + ",".join(flags)) if flags else ""))
            status.set(f"{len(items)}" + (f"  ⚠{n_warn}" if n_warn else ""))
        except Exception as ex: messagebox.showerror(T("app_name"), str(ex))
    def do_test():
        try:
            r = core.test_archive(arch_var.get(), password=password_var.get() or None)
            messagebox.showinfo(T("app_name"), T("done") + " " + json.dumps(r, ensure_ascii=False))
        except Exception as ex: messagebox.showerror(T("app_name"), str(ex))
    def selected_names():
        return [tree.item(i, "text") for i in tree.selection()]
    def do_extract(selected_only):
        dest = filedialog.askdirectory()
        if not dest: return
        members = selected_names() if selected_only else None
        if smart_var.get():
            if not confirm_plan(arch_var.get(), dest, members=members): return
        else:
            try:
                rep = core.analyze_archive(arch_var.get(), password=password_var.get() or None, members=members)
            except Exception as ex:
                messagebox.showerror(T("app_name"), str(ex)); return
            if rep["warnings"] or rep["mojibake"]:
                fake = {"dest": dest, "mode": "wrap", "files": rep["files"],
                        "warnings": rep["warnings"], "mojibake": rep["mojibake"]}
                if not messagebox.askyesno(T("plan_title"), plan_text(fake)): return
        def task():
            try:
                r = core.extract(arch_var.get(), dest, password=password_var.get() or None,
                                 members=members, smart=smart_var.get(),
                                 overwrite_policy=overwrite_var.get(),
                                 progress=lambda f, m: ui_q.put(("progress", f, m)), cancel=cancel_event)
                ui_q.put(("done", r, None))
            except Exception as ex: ui_q.put(("error", str(ex), None))
        cancel_event.clear(); threading.Thread(target=task, daemon=True).start()
    def do_convert():
        out = filedialog.asksaveasfilename()
        if not out: return
        def task():
            try:
                r = core.convert_archive(arch_var.get(), out, password=password_var.get() or None,
                                         level=level_var.get(), method=method_var.get())
                ui_q.put(("done", r, None))
            except Exception as ex: ui_q.put(("error", str(ex), None))
        threading.Thread(target=task, daemon=True).start()
    def do_add_to():
        add = list(filedialog.askopenfilenames())
        if not add: return
        try:
            core.modify_archive(arch_var.get(), add=add, password=password_var.get() or None); do_list()
        except Exception as ex: messagebox.showerror(T("app_name"), str(ex))
    def do_remove():
        try:
            core.modify_archive(arch_var.get(), remove=selected_names(), password=password_var.get() or None); do_list()
        except Exception as ex: messagebox.showerror(T("app_name"), str(ex))
    def do_rename():
        sel = selected_names()
        if not sel: return
        new = simpledialog.askstring(T("app_name"), sel[0])
        if not new: return
        try:
            core.modify_archive(arch_var.get(), rename={sel[0]: new}, password=password_var.get() or None); do_list()
        except Exception as ex: messagebox.showerror(T("app_name"), str(ex))
    # 工具
    def tool_async(fn):
        def task():
            try: ui_q.put(("tool", fn(), None))
            except Exception as ex: ui_q.put(("error", str(ex), None))
        threading.Thread(target=task, daemon=True).start()
    def do_checksum():
        fs = list(filedialog.askopenfilenames())
        if fs: tool_async(lambda: str(core.checksum_create(fs, str(Path(fs[0]).parent / "checksums.sha256"))))
    def do_verify():
        p = filedialog.askopenfilename()
        if p: tool_async(lambda: json.dumps(core.checksum_verify(p), ensure_ascii=False, indent=2))
    def do_split():
        p = filedialog.askopenfilename()
        if not p: return
        mb = simpledialog.askfloat(T("app_name"), "MB", initialvalue=20)
        if mb: tool_async(lambda: "\n".join(str(x) for x in core.split_file(p, int(mb * 1024 * 1024))))
    def do_join():
        p = filedialog.askopenfilename()
        if p: tool_async(lambda: str(core.join_files(p)))
    def do_parity():
        p = filedialog.askopenfilename(title=".001")
        if p: tool_async(lambda: str(core.parity_create(core.find_parts(p))))
    def do_parity_fix():
        p = filedialog.askopenfilename()
        if p: tool_async(lambda: json.dumps(core.parity_recover(p), ensure_ascii=False))
    def do_bench():
        tool_async(lambda: "\n".join(f"{r['method']}: {r['seconds']}s ratio={r['ratio']} {r['mb_per_s']}MB/s"
                                     for r in core.benchmark()))
    def do_dupes():
        d = filedialog.askdirectory()
        if d: tool_async(lambda: json.dumps(core.duplicate_report([d]), ensure_ascii=False, indent=2))
    def do_diag():
        p = filedialog.asksaveasfilename(defaultextension=".json")
        if p:
            Path(p).write_text(json.dumps(core.diagnostics(), ensure_ascii=False, indent=2), encoding="utf-8")
            status.set(T("done") + " " + p)
    def do_secure_delete():
        p = filedialog.askopenfilename()
        if not p: return
        if messagebox.askyesno(T("app_name"), p) and messagebox.askyesno(T("app_name"), T("secure_del") + "?"):
            tool_async(lambda: str(core.secure_delete(p, confirm=True)))
    def save_profile():
        name = profile_var.get().strip()
        if not name: return
        profiles = {}
        try: profiles = json.loads(PROFILES_PATH.read_text(encoding="utf-8"))
        except Exception: pass
        j = current_job(advanced=True); j.pop("password", None); j.pop("inputs", None)
        profiles[name] = j
        PROFILES_PATH.parent.mkdir(parents=True, exist_ok=True)
        PROFILES_PATH.write_text(json.dumps(profiles, ensure_ascii=False, indent=2), encoding="utf-8")
        status.set(T("done"))
    def load_profile():
        try: profiles = json.loads(PROFILES_PATH.read_text(encoding="utf-8"))
        except Exception: profiles = {}
        j = profiles.get(profile_var.get().strip())
        if not j:
            messagebox.showerror(T("app_name"), " / ".join(profiles) or "-"); return
        fmt_var.set(j.get("fmt", "zip")); method_var.set(j.get("method", "deflate"))
        level_var.set(j.get("level", 6)); split_var.set(j.get("split_mb", 0))
        output_var.set(j.get("output", "")); update_cmd(); status.set(T("done"))
    # 快捷鍵
    root.bind("<Control-o>", lambda e: add_files())
    root.bind("<Control-Return>", lambda e: start_job(mode.get() == "advanced"))
    root.bind("<Control-m>", lambda e: set_mode("advanced" if mode.get() == "normal" else "normal"))
    root.bind("<Control-Shift-O>", lambda e: add_folder())
    root.bind("<Control-h>", lambda e: (high_contrast.set(not high_contrast.get()), apply_contrast(), persist()))
    root.bind("<F1>", lambda e: messagebox.showinfo(T("shortcuts"), T("shortcuts_body")))
    root.protocol("WM_DELETE_WINDOW", lambda: (persist(), root.destroy()))
    apply_font(); sync_preset(); set_mode(mode.get()); apply_contrast(); poll_ui()
    if "--smoke-test" in sys.argv:
        root.update_idletasks(); root.update()
        print(f"GUI smoke OK mode={mode.get()} lang={lang.get()}")
        root.destroy(); return 0
    root.mainloop()
    return 0

def main():
    if "--check-update" in sys.argv[1:]:
        _a = sys.argv[1:]
        _lang = next((_a[i + 1] for i, x in enumerate(_a)
                      if x == "--lang" and i + 1 < len(_a)), "zh-Hant")
        return _check_update_cli(_lang)
    if len(sys.argv) > 1 and sys.argv[1] not in ("--smoke-test",):
        _q = _cli_update_notice_start()
        _rc = cli(sys.argv[1:])
        _cli_update_notice_finish(_q)
        return _rc
    return gui()

if __name__ == "__main__":
    sys.exit(main())
