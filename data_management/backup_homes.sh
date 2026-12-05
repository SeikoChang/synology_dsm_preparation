#!/bin/bash

# ================= 設定區 =================
SOURCE_DIR="/volume2/homes"
DEST_DIR="/volumeUSB1/usbshare/NAS_Backup"
LOG_FILE="/tmp/rsync_homes_$(date +%Y%m%d_%H%M%S).log"
# ==========================================

echo "=== 開始備份 Homes: $(date) ===" | tee -a "$LOG_FILE"

# 1. 檢查目標外接硬碟是否存在
if [ ! -d "/volumeUSB1/usbshare" ]; then
    echo "[錯誤] 找不到外接硬碟 /volumeUSB1/usbshare，請確認掛載狀態！" | tee -a "$LOG_FILE"
    exit 1
fi

mkdir -p "$DEST_DIR"

# 2. 執行 rsync 備份 (排除縮圖快取 @eaDir 與符號連結)
echo "開始同步檔案至 $DEST_DIR ..." | tee -a "$LOG_FILE"
rsync -avh \
    --no-perms \
    --no-owner \
    --no-group \
    --no-links \
    --modify-window=2 \
    --exclude="@eaDir" \
    --exclude="#recycle" \
    --exclude=".DS_Store" \
    --exclude="Thumbs.db" \
    --progress \
    "$SOURCE_DIR" "$DEST_DIR/" | tee -a "$LOG_FILE"

# 3. 檢查執行結果
if [ ${PIPESTATUS[0]} -eq 0 ]; then
    echo "=== Homes 備份成功完成: $(date) ===" | tee -a "$LOG_FILE"
else
    echo "=== [警告] Homes 備份過程中發生部分錯誤，請檢查 Log: $LOG_FILE ===" | tee -a "$LOG_FILE"
fi
