*** How to fix ready-only USB device ***
sudo -i
mount | grep usb
cd /
umount -l /volumeUSB1/usbshare
ntfsfix -d /dev/sdr1
synousbdisk -mount sdr1
