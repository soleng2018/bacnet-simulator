#!/usr/bin/env python3

import os
import ipaddress
from pathlib import Path

import yaml

ip = os.environ["BACNET_LAB_BACNET_IP"]
prefix = os.environ["BACNET_LAB_BACNET_PREFIX"]

port = int(
    os.environ.get(
        "BACNET_LAB_BACNET_PORT_START",
        "47808"
    )
)

ipaddress.IPv4Interface(f"{ip}/{prefix}")

devices_dir = Path(
    os.environ["BACNET_LAB_DEVICES_DIR"]
)

updated = 0

for path in sorted(devices_dir.iterdir()):

    if path.suffix.lower() not in (".yaml", ".yml"):
        continue

    with path.open() as f:
        device = yaml.safe_load(f)

    if not isinstance(device, dict):
        continue

    if "device_id" not in device:
        continue

    address = device.get("address") or {}

    address["ip"] = ip
    address["port"] = port

    device["address"] = address

    with path.open("w") as f:
        yaml.safe_dump(
            device,
            f,
            sort_keys=False
        )

    print(
        f"Updated {path.name}: "
        f"device={device['device_id']} "
        f"address={ip}:{port}"
    )

    updated += 1

if updated != 1:
    raise SystemExit(
        f"Expected one BACnet device per container; "
        f"found {updated}"
    )

print(f"BACnet configuration ready: {ip}/{prefix}")
