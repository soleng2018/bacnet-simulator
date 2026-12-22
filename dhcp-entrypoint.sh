#!/bin/bash

set -Eeuo pipefail

IFACE="${DHCP_INTERFACE:-eth0}"
TIMEOUT="${DHCP_TIMEOUT:-120}"
HOST_NAME="${DHCP_HOSTNAME:-$(hostname)}"
VENDOR_CLASS="${DHCP_VENDOR_CLASS:-BACnet-HVAC}"

DHCP_PID=""
APP_PID=""

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') [DHCP] $*"
}

cleanup() {
    if [ -n "$APP_PID" ]; then
        kill "$APP_PID" 2>/dev/null || true
    fi

    if [ -n "$DHCP_PID" ]; then
        kill "$DHCP_PID" 2>/dev/null || true
    fi

    wait 2>/dev/null || true
}

trap cleanup EXIT
trap 'exit 0' TERM INT

if [ "$#" -eq 0 ]; then
    log "ERROR: Original simulator command missing."
    exit 1
fi

# Validate the interface.
ip link show "$IFACE" >/dev/null

MAC=$(cat "/sys/class/net/$IFACE/address")

log "Starting DHCP-enabled BACnet device"
log "Interface:    $IFACE"
log "MAC address:  $MAC"
log "Hostname:     $HOST_NAME"
log "Vendor class: $VENDOR_CLASS"

mkdir -p /run/bacnet-dhcp
mkdir -p /var/lib/dhcp

# DHCP client configuration.
cat > /run/bacnet-dhcp/dhclient.conf <<EOF
timeout 60;
retry 10;
select-timeout 3;
initial-interval 2;

send host-name "$HOST_NAME";
send vendor-class-identifier "$VENDOR_CLASS";
send dhcp-client-identifier 01:$MAC;

request subnet-mask,
        broadcast-address,
        routers,
        domain-name,
        domain-name-servers,
        domain-search,
        interface-mtu,
        ntp-servers;
EOF

# Remove Docker's bootstrap address and routes.
log "Removing Docker bootstrap IP"

ip -4 addr flush dev "$IFACE" scope global
ip -4 route flush dev "$IFACE" || true
ip link set "$IFACE" up

# Run DHCP client in foreground as a background
# child process to maintain lease renewals.
log "Requesting DHCP lease"

dhclient -4 -d -v \
    -cf /run/bacnet-dhcp/dhclient.conf \
    -pf /run/bacnet-dhcp/dhclient.pid \
    -lf /var/lib/dhcp/dhclient.leases \
    "$IFACE" &

DHCP_PID=$!

get_address() {
    ip -4 -o addr show dev "$IFACE" scope global |
        awk 'NR==1 {print $4}'
}

ADDRESS=""

for ((i=0; i<TIMEOUT; i++)); do

    if ! kill -0 "$DHCP_PID" 2>/dev/null; then
        log "ERROR: DHCP client exited."
        exit 1
    fi

    ADDRESS=$(get_address)

    if [ -n "$ADDRESS" ]; then
        break
    fi

    sleep 1
done

if [ -z "$ADDRESS" ]; then
    log "ERROR: No DHCP lease obtained."
    exit 1
fi

BACNET_IP="${ADDRESS%/*}"
BACNET_PREFIX="${ADDRESS#*/}"

export BACNET_LAB_BACNET_IP="$BACNET_IP"
export BACNET_LAB_BACNET_PREFIX="$BACNET_PREFIX"
export BACNET_LAB_BACNET_PORT_START=47808

log "DHCP lease acquired: $ADDRESS"
log "Default route: $(ip -4 route show default)"

# Copy read-only configuration into writable
# runtime storage.
mkdir -p /run/bacnet-config

cp -a /app/config/. /run/bacnet-config/

export BACNET_LAB_DEVICES_DIR=/run/bacnet-config/devices

# Update BACnet YAML definitions.
python3 /usr/local/bin/update-bacnet-ip.py

log "BACnet IP: $BACNET_IP"
log "BACnet UDP port: 47808"

# Start original application.
log "Starting BACnet simulator"

"$@" &
APP_PID=$!

# Monitor DHCP and application.
while kill -0 "$APP_PID" 2>/dev/null; do

    if ! kill -0 "$DHCP_PID" 2>/dev/null; then
        log "ERROR: DHCP client stopped."
        exit 1
    fi

    CURRENT_ADDRESS=$(get_address)

    if [ "$CURRENT_ADDRESS" != "$ADDRESS" ]; then
        log "DHCP address changed or was removed."
        log "Old address: $ADDRESS"
        log "New address: $CURRENT_ADDRESS"
        log "Restarting container to rebind BACnet."
        exit 1
    fi

    sleep 5
done

wait "$APP_PID"
