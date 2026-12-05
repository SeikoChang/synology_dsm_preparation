
Synology DSM Package Manager & Snapshot CLI

一套專為 Synology DSM 7.x 設計的命令列套件管理工具。解決官方 synopkg 指令無法列出遠端套件、下載與安裝綁死、缺乏相依性自動補裝，以及測試環境難以快速回滾的痛點。

核心功能

• 官方與社群來源整合：同步讀取 Synology 官方伺服器與 /usr/syno/etc/packages/feeds 設定的第三方社群來源（如 SynoCommunity），並自動過濾本機已安裝套件。
• 下載與安裝解耦 (./spk_cache)：
	• 支援 HTTP Range 斷點續傳、即時百分比進度條與下載速度顯示，以及 MD5 完整性校驗。
	• 已驗證的 .spk 安裝包會快取於本機，重裝、安裝失敗重試或跨機部署無需重複下載。
• 雙層相依性自動解析與恢復：
	• 安裝前自動解析套件清單與 .spk 壓縮包內部的權威 INFO 設定檔，遞迴安裝前置套件。
	• 若安裝期間觸發 DSM Error 268（缺少或未啟動前置服務），自動反查並補裝／啟動相依套件後重試。
• 即時診斷與操作指引 ([ACTION REQUIRED])：遇到需要網頁端初始精靈設定的套件（如 Mail Server、資料庫）或系統衝突時，即時印出錯誤原因與下一步操作建議。
• 環境快照備份與一鍵還原：支援將目前 NAS 已安裝的套件匯出成 JSON 快照，測試完畢後可一鍵比對差異並自動回滾至初始狀態。
• 完整除錯日誌：所有指令執行摘要與 synopkg 原始輸出皆自動記錄於 /var/log/pkg_manager.log。

檔案架構

請確保以下 4 個 Python 檔案位於同一個目錄中（無需安裝任何第三方 Python 套件，完全使用 DSM 內建 Python 3 標準函式庫）：
顯示安全碼
下載 SVG 格式的圖表

安裝與前置準備

1. 透過 SSH 連線登入 Synology NAS，並切換至 root 權限：bash
sudo -i
請謹慎使用程式碼。
2. 進入專案目錄並賦予主程式執行權限：bash
cd /var/services/homes/superseiko/pkg_management
chmod +x pkg_cli.py
請謹慎使用程式碼。
3. 查看說明選單：bash
./pkg_cli.py -h
請謹慎使用程式碼。

命令列參數說明

text
Usage: ./pkg_cli.py [KEYWORD] [OPTIONS]

Arguments:
  [KEYWORD]                 依分類標籤、套件代號或名稱過濾（多關鍵字以逗號分隔，如 "productivity,business"）

Options:
  -h, --help                顯示參數說明選單
  -y, --install-all         跳過互動詢問，直接全自動批次執行（安裝／移除／還原）
  -d, --download-only       僅下載 .spk 安裝包與相依套件至快取目錄，不執行安裝
  -u, --uninstall           切換至「解除安裝模式」（列出目前已安裝的套件）
  -e, --exclude <KEYWORDS>  排除特定套件代號或名稱（多關鍵字以逗號分隔，如 "MailPlus,Chat"）
  --snapshot [FILE]         將目前 NAS 已安裝的套件清單匯出為 JSON 快照檔
  --restore <FILE>          比對目前狀態與指定快照檔的差異，自動移除多餘套件並補回缺少套件
請謹慎使用程式碼。

常用操作範例


1. 查詢與互動式安裝

bash
# 列出所有官方與社群「尚未安裝」的套件，並進入互動選單（可輸入 'all' 或指定 ID）
./pkg_cli.py

# 只列出 productivity 分類的未安裝套件
./pkg_cli.py productivity
請謹慎使用程式碼。

2. 預先批次下載（離線快取）

bash
# 下載所有未安裝套件（含相依套件）至 ./spk_cache，支援斷點續傳
./pkg_cli.py -d

# 只下載 productivity 分類套件（排除 MailPlus）
./pkg_cli.py productivity -e "MailPlus" -d
請謹慎使用程式碼。

3. 全自動批次安裝

bash
# 自動安裝所有 productivity 套件，但排除 MailPlus 與 Chat
./pkg_cli.py productivity -e "MailPlus,Chat" -y
請謹慎使用程式碼。

4. 測試環境快照與一鍵回滾（推薦工作流）

bash
# 【步驟 1】測試前：先建立目前環境的基準快照
./pkg_cli.py --snapshot baseline.json

# 【步驟 2】測試中：隨意批次安裝各類套件進行測試
./pkg_cli.py "productivity,utilities" -y

# 【步驟 3】測試後：一鍵還原回基準快照（自動移除多裝的測試套件、補回誤刪套件）
./pkg_cli.py --restore baseline.json -y
請謹慎使用程式碼。

5. 手動解除安裝特定套件

bash
# 列出目前已安裝的 productivity 相關套件並互動移除
./pkg_cli.py productivity -u
請謹慎使用程式碼。
(註：批次執行 all 移除或快照還原時，內建核心套件如 FileStation、StorageManager、Python3.9、MariaDB10 等會受到保護自動跳過；若需強制移除，請在互動模式中手動輸入精準的 PACKAGE ID。)

除錯與日誌查閱

所有的批次操作報告與底層 synopkg 指令原始輸出皆會完整寫入 /var/log/pkg_manager.log：
bash
# 即時監看安裝與除錯紀錄
tail -f /var/log/pkg_manager.log
請謹慎使用程式碼。
如果你想進一步將這個工具整合進 DSM 系統（例如建立全域指令別名 pkgmgr 讓你從任何路徑都能直接呼叫，或設定每週自動快照排程），隨時告訴我！
