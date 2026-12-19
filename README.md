# 壓縮鍛造坊 ArchiveForge Pro by LightSalt v1.2.0

專業壓縮檔案程式（類似 WinZip／7-Zip 嘅用途，設計借鑑 7-Zip、PeaZip、Bandizip、NanaZip、Keka 嘅公開設計模式；程式碼、品牌、圖示、文案全部原創，冇抄任何產品）。

## 特色
- **普通模式（預設）**：大字大掣三步——揀檔案 → 揀用途大卡（分享畀人／最細檔案／快速備份／加密分享／電郵附件自動分割／智能解壓）→ 一鍵開始。
- **進階模式**：右上角一鍵切換，全部專業設定；切換保留已揀檔案，記住模式同語言。
- **三語介面**：繁體中文／簡體中文／英文即時切換；字體大小可調；鍵盤快捷鍵（Ctrl+O 加入檔案、Ctrl+Enter 開始、Ctrl+M 切換模式）。
- **加密**：7z AES-256＋檔名（標頭）加密；ZIP AES。密碼只存工作階段，唔寫入設定檔、唔入日誌；附強度提示同密碼產生器。
- **專業功能**：壓縮等級、7z 字典大小、固實壓縮（py7zr 預設）、分割（電郵 20MB／FAT32 4GB 等預設）同合併、XOR parity 復原檔（可復原一個遺失分割部分）、完整性測試、SHA-256 校驗檔、內容瀏覽逐檔解壓、格式轉換、加入／移除／改名（ZIP/7z 重寫）、排除／包含 glob、隱藏檔／跟隨連結開關、路徑模式、覆寫政策、批量佇列（失敗跳過、可取消）、預設組合、指令預覽匯出、壓縮效能小測、重複檔案報告、診斷報告、安全刪除（二次確認、預設關閉）。
- **智能解壓**：單一根資料夾唔多包一層（重名自動 (2)）、多個散檔自動入同名資料夾防散落、單一檔案直接放目的地；解壓前預覽目的地同警告，先確認後解壓。
- **安全**：解壓防路徑穿越（Zip Slip）、絕對路徑、連結出界、解壓炸彈上限、覆寫政策；危險副檔名／雙副檔名偽裝（報告.pdf.exe）／Bidi 偽裝字元清單標示警告（永不自動執行）；亂碼檔名（cp437 誤讀 Big5／GB18030）俾修復候選預覽，唔自動改名。

## 格式（詳見 格式支援表.md）
建立：ZIP（Store/Deflate/BZIP2/LZMA＋AES）、7z（LZMA/LZMA2/BZip2/Deflate/Zstd/Brotli＋AES-256 檔名加密；PPMd 建立需外部 7-Zip，內置引擎實測不穩定已停用，解壓既有 PPMd 照常）、TAR、TAR.GZ/BZ2/XZ/ZST、單檔 GZ/BZ2/XZ/LZMA/ZST/BR/LZ4。
開啟／解壓：以上全部＋JAR/APK/EPUB/DOCX/XLSX/PPTX 等 ZIP 容器。
RAR/ISO/CAB/WIM/DMG：需外部 7z／bsdtar／unrar 引擎（偵測到先啟用，冇就如實標示）。
**RAR 建立屬專有格式，明確不支援**——請用 7z 或 ZIP 代替。

## 安裝同執行（源碼版）
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python archiveforge.py            # 圖形介面
.venv/bin/python archiveforge.py compress 資料夾 -o out.7z --password '...' --header-encryption
.venv/bin/python archiveforge.py extract out.7z -d 目的地 --smart
.venv/bin/python archiveforge.py inspect out.zip -d 目的地   # 解壓前預覽＋危險/亂碼警告（唔解壓）
.venv/bin/python archiveforge.py list|test|convert|split|join|checksum|parity|benchmark|dupes|engines ...
.venv/bin/python test_archiveforge.py       # 自動測試
```
拖放需 tkinterdnd2（可選，未安裝時用按鈕加入，介面會如實標示）。
右鍵選單整合腳本喺 `context-menu/`，唔會自動安裝，請自行檢視後安裝。

## 自動化（唔使手動處理）
一個指令完成環境偵測、全部測試、雙版同步、交付 zip＋SHA-256、上載清單同合併報告：
```bash
python3 scripts/automate.py
python3 scripts/automate.py release --bump patch --dry-run   # 版本遞增預覽
```
push 到 main 自動測試；打 `v*` tag 自動四平台打包＋Release。詳見 [AUTOMATION.md](AUTOMATION.md)。

## 授權
見 授權與私隱.md（草稿）同 第三方授權清單.md。正式發佈前請做名稱商標查核。

- v1.2.0：高對比模式（Ctrl+H）、F1 快捷鍵說明、重複檔案報告（只報告唔自動刪除，CLI `dupes --summary`）。建議平台：GitHub 倉庫／Releases（只上 GitHub，唔放 Cloudflare）。

## 授權

MIT License 開源，冇廣告版、免費、任何人都可以用。見 [LICENSE](LICENSE)。
