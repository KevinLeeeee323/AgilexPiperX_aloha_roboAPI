#!/usr/bin/env bash
set -euo pipefail
# Configure only the two arms; the 500 kbit/s chassis bus is left alone.
check_only=false
case "${1:-}" in
  --check) check_only=true ;;
  '') ;;
  *) echo "Usage: $0 [--check]" >&2; exit 2 ;;
esac
if ! $check_only && (( EUID != 0 )); then
  exec sudo -- bash "$0" "$@"
fi
# Resolve both USB ports before changing either interface.
declare -a interfaces=() targets=() ports=()
for entry in '1-4.1.1:1.0 can_left' '1-4.4:1.0 can_right'; do
  read -r usb target <<< "$entry"
  iface=''
  for path in /sys/class/net/*; do
    device=$(readlink -f "$path/device" || true)
    if [[ ${device##*/} == "$usb" ]]; then iface=${path##*/}; break; fi
  done
  [[ -n $iface ]] || { echo "Missing arm CAN USB port: $usb" >&2; exit 2; }
  if [[ $iface != "$target" && -e /sys/class/net/$target ]]; then
    echo "CAN name already occupied: $target" >&2; exit 2
  fi
  interfaces+=("$iface"); targets+=("$target"); ports+=("$usb")
done
needs_config=false
for index in "${!interfaces[@]}"; do
  iface=${interfaces[index]}; target=${targets[index]}; usb=${ports[index]}
  if ip -details link show "$iface" | grep -q 'bitrate 1000000 ' &&
      ip link show "$iface" | grep -q '<[^>]*UP'; then
    [[ $iface == "$target" ]] && continue
  fi
  if $check_only; then
    echo "$usb -> $target needs CAN configuration" >&2
    needs_config=true
    continue
  fi
  ip link set dev "$iface" down
  [[ $iface == "$target" ]] || ip link set dev "$iface" name "$target"
  ip link set dev "$target" type can bitrate 1000000 restart-ms 100
  ip link set dev "$target" up
  echo "$usb -> $target (1000000 bit/s)"
done
if $needs_config; then exit 1; fi
