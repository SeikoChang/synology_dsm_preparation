*** How to fix ready-only USB device ***

mount | grep usb
cd /
umount -l /volumeUSB2/usbshare
ntfsfix -d /dev/sdq2
synousbdisk -mount sdq2
