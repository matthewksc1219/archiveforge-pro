# 壓縮鍛造坊 ArchiveForge Pro by LightSalt 全自動化說明

目標：**唔使手動處理**——一個指令完成測試、打包、校驗、上載清單同合併報告；上載 GitHub 後，測試、四平台打包同 Release 全部自動。

## 全自動流程圖

```
本機（一個指令）
  python3 scripts/automate.py
    ├─ 1. 環境／引擎偵測（缺依賴自動建 .venv 安裝）
    ├─ 2. 全部自動測試（33 項，失敗即停、講明邊步出事）
    ├─ 3. 同步倉庫版 → 交付版
    ├─ 4. 產生交付 zip＋SHA-256 校驗檔（dist/，同時更新 your_files/ArchiveForgePro.zip）
    ├─ 5. 產生上載清單 manifest（UTF-8 檔清單＋需另行處理嘅檔同原因）
    └─ 6. 合併報告 dist/AUTOMATION-REPORT.md（一次過睇晒，唔逐次彈）

GitHub（授權後全自動）
  push 到 main ──► Actions 自動跑測試＋自動化流水線，報告做 artifact
  打 v* tag ─────► 自動四平台打包（Windows／macOS Apple Silicon／macOS Intel／Linux）
                   └─► 自動建立 Release，上載成品 zip＋SHA-256
  workflow_dispatch ──► 手動觸發備用（唔打 tag 都可打包驗證）
```

## 版本與發布自動化

```bash
python3 scripts/automate.py release --bump patch --dry-run   # 預覽遞增版本
python3 scripts/automate.py release --bump patch             # 真遞增：同步所有版本字串＋CHANGELOG 草稿
python3 scripts/automate.py release --check                  # 打 tag 前檢查（測試／工作區乾淨／CHANGELOG）
```

腳本**唔會**真打 tag、唔會發布。確認檢查清單後打一次 tag，之後打包＋Release 全自動：

```bash
git tag v1.0.1 && git push origin v1.0.1
```

## 邊啲已自動、邊啲必須帳號擁有人授權一次

### ✅ 已自動（唔使人手）
- 環境偵測、依賴安裝、全部測試、交付 zip＋校驗、雙版同步、上載 manifest、合併報告
- push main 自動測試；打 tag 自動四平台打包＋Release＋SHA-256
- 版本號遞增同步、CHANGELOG 條目草稿、打 tag 前檢查

### 🔐 必須帳號擁有人授權一次（GitHub 帳號安全設計，唔可以代辦或繞過）
1. **開私人倉庫**：連接器無權建立新倉庫（實測 403），要帳號擁有人本人喺 GitHub 開 `archiveforge-pro`（Private、唔加 README）。
2. **App 存取授權**：喺 Muse App 揀畀助手存取該倉庫——呢個係帳號安全設計，確保助手只掂到你批准嘅倉庫。
3. **workflow 檔案**：連接器無 workflow 權限，`.github/workflows/build.yml` 要經帳號擁有人放入一次（網頁上載或已授權 git push）。放好之後，之後所有打包／Release 全自動，唔使再手動。
4. **binary 檔**（`assets/icon.png`）：snapshot 上載只支援 UTF-8，要經 git push 或 GitHub 網頁上載一次；manifest 已標明。

以上四步只係**一次性授權**。完成後日常製作、測試、打包、發布全部自動，唔使再手動處理。

## 失敗點處理
流水線任何一步失敗即停低，合併報告會寫明邊步出事同原因，exit code 非零；唔會扮成功、唔會產生誤導嘅「完成」產出。
