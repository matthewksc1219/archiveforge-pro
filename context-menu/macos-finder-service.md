# macOS Finder 快速操作（手動設定，未真機驗證）
1. 開「捷徑」App → 新捷徑 → 加入「執行 Shell 工序指令」。
2. 壓縮版指令：`/path/to/archiveforge compress "$@" -o "$1.zip"`（輸入選「Finder 檔案」）。
3. 解壓版指令：`/path/to/archiveforge extract "$1" -d "$(dirname "$1")" --smart`。
4. 喺捷徑設定勾選「在 Finder 中顯示為快速操作」，命名「壓縮鍛造坊 ArchiveForge Pro by LightSalt 壓縮／解壓」。
