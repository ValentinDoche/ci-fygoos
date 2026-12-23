#!/bin/bash
# Start the FygoOS test VM (disk.qcow2: system, data.qcow2: storage).
# Without data.qcow2 the VM has only the system disk: the installer lists the
# disks in a changing order, so the second one is added after the install.
# Web page on 127.0.0.1:5666, SSH on 127.0.0.1:2222, control on qmp.sock.
data=()
[ -f data.qcow2 ] && data=(-drive file=data.qcow2,if=none,id=e -device ide-hd,bus=ide.1,drive=e,serial=FYGOTEST2)
exec qemu-system-x86_64 -machine q35,accel=kvm -cpu host -smp 4 -m 6144 \
  -drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd \
  -drive if=pflash,format=raw,file=vars.fd \
  -drive file=disk.qcow2,if=none,id=d -device ide-hd,bus=ide.0,drive=d,serial=FYGOTEST1 \
  "${data[@]}" \
  -netdev user,id=n,hostfwd=tcp:127.0.0.1:5666-:5666,hostfwd=tcp:127.0.0.1:2222-:22 -device e1000e,netdev=n \
  -device qemu-xhci -device usb-tablet \
  -vga std -display none -qmp unix:qmp.sock,server,nowait "$@"
