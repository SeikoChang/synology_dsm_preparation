#!/bin/bash

# ================= 設定區 =================
# 若外接硬碟在新系統掛載為 volumeUSB2，請修改下方路徑
SOURCE_DIR="/volumeUSB1/usbshare/NAS_Backup/docker"
DEST_DIR="/volume1/docker"
LOG_FILE="/tmp/restore_docker_$(date +%Y%m%d_%H%M%S).log"
# ==========================================

echo "=== 開始還原 Docker: $(date) ===" | tee -a "$LOG_FILE"

# 1. 檢查來源備份是否存在
if [ ! -d "$SOURCE_DIR" ]; then
    echo "[錯誤] 找不到備份來源 $SOURCE_DIR，請確認外接硬碟掛載路徑！" | tee -a "$LOG_FILE"
    exit 1
fi

# 2. 確保目標資料夾存在
mkdir -p "$DEST_DIR"

# 3. 執行 rsync 還原 (從 exFAT 拉回 Btrfs，使用 --modify-window=2 避免時間戳記誤差)
echo "開始將資料還原至 $DEST_DIR ..." | tee -a "$LOG_FILE"
rsync -avh \
    --no-perms \
    --no-owner \
    --no-group \
    --modify-window=2 \
    --progress \
    "$SOURCE_DIR/" "$DEST_DIR/" | tee -a "$LOG_FILE"

# 4. 檢查執行結果
if [ ${PIPESTATUS[0]} -eq 0 ]; then
    echo "=== Docker 還原成功完成: $(date) ===" | tee -a "$LOG_FILE"
    echo "提示：狀態參考檔位於 /volumeUSB1/usbshare/NAS_Backup/docker_containers_list.txt" | tee -a "$LOG_FILE"
else
    echo "=== [警告] Docker 還原過程中發生部分錯誤，請檢查 Log: $LOG_FILE ===" | tee -a "$LOG_FILE"
fi
