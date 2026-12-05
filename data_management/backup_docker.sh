#!/bin/bash

# ================= 設定區 =================
SOURCE_DIR="/volume2/docker"
DEST_DIR="/volumeUSB1/usbshare/NAS_Backup"
LOG_FILE="/tmp/rsync_docker_$(date +%Y%m%d_%H%M%S).log"
# ==========================================

echo "=== 開始備份 Docker: $(date) ===" | tee -a "$LOG_FILE"

# 1. 檢查目標外接硬碟是否存在
if [ ! -d "/volumeUSB1/usbshare" ]; then
    echo "[錯誤] 找不到外接硬碟 /volumeUSB1/usbshare，請確認掛載狀態！" | tee -a "$LOG_FILE"
    exit 1
fi

mkdir -p "$DEST_DIR"

# 2. 匯出目前所有 Docker 容器列表與詳細設定作為參考保險
if command -v docker >/dev/null 2>&1; then
    echo "正在匯出 Docker 容器狀態清單..." | tee -a "$LOG_FILE"
    docker ps -a > "$DEST_DIR/docker_containers_list.txt" 2>/dev/null
    docker inspect $(docker ps -aq) > "$DEST_DIR/docker_inspect_all.json" 2>/dev/null
fi

# 3. 執行 rsync 備份 (針對 exFAT 最佳化，使用 --copy-links 保留連結指向的實體檔)
echo "開始同步檔案至 $DEST_DIR ..." | tee -a "$LOG_FILE"
rsync -avh \
    --no-perms \
    --no-owner \
    --no-group \
    --copy-links \
    --modify-window=2 \
    --exclude="@eaDir" \
    --exclude="#recycle" \
    --progress \
    "$SOURCE_DIR" "$DEST_DIR/" | tee -a "$LOG_FILE"

# 4. 檢查執行結果
if [ ${PIPESTATUS[0]} -eq 0 ]; then
    echo "=== Docker 備份成功完成: $(date) ===" | tee -a "$LOG_FILE"
else
    echo "=== [警告] Docker 備份過程中發生部分錯誤，請檢查 Log: $LOG_FILE ===" | tee -a "$LOG_FILE"
fi
