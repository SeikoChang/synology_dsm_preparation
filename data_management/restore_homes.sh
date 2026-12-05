#!/bin/bash

# ================= 設定區 =================
# 若外接硬碟在新系統掛載為 volumeUSB2，請修改下方路徑
SOURCE_DIR="/volumeUSB1/usbshare/NAS_Backup/homes"
DEST_DIR="/volume1/homes"
LOG_FILE="/tmp/restore_homes_$(date +%Y%m%d_%H%M%S).log"
# ==========================================

echo "=== 開始還原 Homes: $(date) ===" | tee -a "$LOG_FILE"

# 1. 檢查來源備份是否存在
if [ ! -d "$SOURCE_DIR" ]; then
    echo "[錯誤] 找不到備份來源 $SOURCE_DIR，請確認外接硬碟掛載路徑！" | tee -a "$LOG_FILE"
    exit 1
fi

# 2. 執行 rsync 還原
echo "開始將資料還原至 $DEST_DIR ..." | tee -a "$LOG_FILE"
rsync -avh \
    --no-perms \
    --no-owner \
    --no-group \
    --modify-window=2 \
    --progress \
    "$SOURCE_DIR/" "$DEST_DIR/" | tee -a "$LOG_FILE"

# 3. 自動修正各使用者家目錄的擁有者權限 (關鍵步驟！)
if [ ${PIPESTATUS[0]} -eq 0 ]; then
    echo "正在自動修正各使用者家目錄的擁有者權限..." | tee -a "$LOG_FILE"
    for user_folder in "$DEST_DIR"/*; do
        if [ -d "$user_folder" ]; then
            username=$(basename "$user_folder")
            # 檢查系統內是否存在該使用者帳號 (排除 @eaDir 等系統目錄)
            if id "$username" >/dev/null 2>&1; then
                echo "修正使用者 [$username] 的資料夾權限..." | tee -a "$LOG_FILE"
                chown -R "$username":users "$user_folder"
            fi
        fi
    done
    echo "=== Homes 還原與權限修正全部完成: $(date) ===" | tee -a "$LOG_FILE"
else
    echo "=== [警告] Homes 還原過程中發生部分錯誤，請檢查 Log: $LOG_FILE ===" | tee -a "$LOG_FILE"
fi
