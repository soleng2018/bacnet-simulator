#!/usr/bin/env python3

from pathlib import Path
import shutil
import yaml

import json
import subprocess

original = json.loads(
    subprocess.check_output([
        "docker",
        "image",
        "inspect",
        "bacnet-simulator:lab"
    ], text=True)
)[0]["Config"]

APP_COMMAND = (
    (original.get("Entrypoint") or []) +
    (original.get("Cmd") or [])
)

if not APP_COMMAND:
    raise SystemExit("Cannot determine simulator startup command")

print("Simulator command:", APP_COMMAND)

BASE = Path(__file__).resolve().parent
SOURCE = BASE / "config"
OUTPUT = BASE / "hvac-lab"

SUBNET_PREFIX = "192.168.88"
NETWORK = "bacnet-lan"
IMAGE = "bacnet-simulator:dhcp"
BACNET_PORT = 47808

#DEVICES = {
#    1001: ("ahu-01",   101, "00:10:8D:88:00:01"),
#    2001: ("fcu-01",   102, "FC:71:FA:88:00:02"),
#    2002: ("fcu-02",   103, "00:A0:03:88:00:03"),
#    3001: ("tstat-01", 104, "00:22:6A:88:00:04"),
#    4001: ("zc-01",    105, "00:40:AE:88:00:05"),
#    5001: ("oat-01",   106, "00:11:00:88:00:06"),
#    5002: ("co2-01",   107, "00:E0:C9:88:00:07"),
#}

DEVICES = {
    1001: (
        "ahu-01",
        "00:10:8D:88:00:01",
        "JCI-AHU-01",
        "JohnsonControls-BACnet"
    ),
    2001: (
        "fcu-01",
        "FC:71:FA:88:00:02",
        "TRANE-FCU-01",
        "Trane-BACnet"
    ),
    2002: (
        "fcu-02",
        "00:A0:03:88:00:03",
        "SIEMENS-FCU-02",
        "Siemens-BACnet"
    ),
    3001: (
        "tstat-01",
        "00:22:6A:88:00:04",
        "HONEYWELL-TSTAT-01",
        "Honeywell-BACnet"
    ),
    4001: (
        "zc-01",
        "00:40:AE:88:00:05",
        "DELTA-ZC-01",
        "DeltaControls-BACnet"
    ),
    5001: (
        "oat-01",
        "00:11:00:88:00:06",
        "SCHNEIDER-OAT-01",
        "SchneiderElectric-BACnet"
    ),
    5002: (
        "co2-01",
        "00:E0:C9:88:00:07",
        "ALC-CO2-01",
        "AutomatedLogic-BACnet"
    ),
}


compose = {
    "services": {},
    "networks": {
        NETWORK: {
            "external": True
        }
    },
    "volumes": {}
}

# Load original device definitions.
inventory = {}

for path in sorted((SOURCE / "devices").glob("*")):
    if path.suffix.lower() not in (".yaml", ".yml"):
        continue

    with path.open() as f:
        data = yaml.safe_load(f)

    if isinstance(data, dict) and "device_id" in data:
        inventory[int(data["device_id"])] = (path, data)

missing = set(DEVICES) - set(inventory)

if missing:
    raise SystemExit(
        f"Missing device definitions: {sorted(missing)}"
    )

OUTPUT.mkdir(parents=True, exist_ok=True)

for device_id, (
    name,
    mac,
    dhcp_hostname,
    vendor_class
) in DEVICES.items():

    original_path, device = inventory[device_id]

    device["address"] = {
        "ip": "0.0.0.0",
        "port": 47808
    }

    # Create an isolated configuration directory.
    config_dir = OUTPUT / name / "config"
    devices_dir = config_dir / "devices"

    devices_dir.mkdir(parents=True, exist_ok=True)

    # Copy the original global settings, if present.
    settings = SOURCE / "settings.yaml"

    if settings.exists():
        shutil.copy2(
            settings,
            config_dir / "settings.yaml"
        )

    # Ensure this container loads only one device.
    for old in devices_dir.iterdir():
        if old.is_file() and old.suffix in (".yaml", ".yml"):
            old.unlink()

    with (devices_dir / original_path.name).open("w") as f:
        yaml.safe_dump(
            device,
            f,
            sort_keys=False,
            default_flow_style=False
        )

    volume = f"{name}-data"

    compose["volumes"][volume] = {}

#    compose["services"][name] = {
#        "image": IMAGE,
#        "container_name": f"bacnet-{name}",
#        "hostname": name,
#        "restart": "unless-stopped",
#        "stop_grace_period": "30s",
#
#        "environment": {
#            "BACNET_LAB_HTTP_HOST": "0.0.0.0",
#            "BACNET_LAB_HTTP_PORT": "8080",
#            "BACNET_LAB_BACNET_IP": ip,
#            "BACNET_LAB_BACNET_PREFIX": "24",
#            "BACNET_LAB_BACNET_PORT_START": str(BACNET_PORT),
#            "BACNET_LAB_DEVICES_DIR": "/app/config/devices",
#            "BACNET_LAB_DB_PATH": "/app/data/bacnet_lab.db",
#            "BACNET_LAB_LOG_LEVEL": "INFO",
#        },
#
#        "volumes": [
#            f"./{name}/config:/app/config:ro",
#            f"{volume}:/app/data"
#        ],
#
#        "networks": {
#            NETWORK: {
#                "ipv4_address": ip,
#                "mac_address": mac
#            }
#        }
#    }
#
#    print(
#        f"{name:10} ID={device_id} "
#        f"IP={ip:16} MAC={mac}"
#    )


    compose["services"][name] = {
        "image": IMAGE,
        "container_name": f"bacnet-{name}",
        "hostname": dhcp_hostname,
        "restart": "unless-stopped",
        "stop_grace_period": "30s",
        "init": True,

        "user": "0:0",

        "cap_add": [
            "NET_ADMIN",
            "NET_RAW",
            "NET_BIND_SERVICE"
        ],

        "entrypoint": [
            "/usr/local/bin/dhcp-entrypoint.sh"
        ],

        "command": APP_COMMAND,

        "environment": {
            "DHCP_INTERFACE": "eth0",
            "DHCP_TIMEOUT": "120",
            "DHCP_HOSTNAME": dhcp_hostname,
            "DHCP_VENDOR_CLASS": vendor_class,

            "BACNET_LAB_HTTP_HOST": "0.0.0.0",
            "BACNET_LAB_HTTP_PORT": "8080",
            "BACNET_LAB_BACNET_PORT_START": "47808",
            "BACNET_LAB_DB_PATH":
                "/app/data/bacnet_lab.db",
            "BACNET_LAB_LOG_LEVEL": "INFO",
        },

        "volumes": [
            f"./{name}/config:/app/config:ro",
            f"{volume}:/app/data",
            f"{name}-dhcp:/var/lib/dhcp"
        ],

        "networks": {
            NETWORK: {
                "mac_address": mac
            }
        }
    }

    compose["volumes"][f"{name}-dhcp"] = {}

    print(
        f"{name:10} "
        f"ID={device_id} "
        f"MAC={mac} "
        f"DHCP={dhcp_hostname}"
    )



compose_file = OUTPUT / "compose.yaml"

with compose_file.open("w") as f:
    yaml.safe_dump(
        compose,
        f,
        sort_keys=False,
        default_flow_style=False
    )

print()
print(f"Generated: {compose_file}")
print()
print("To start the HVAC lab:")
print(f"  cd {OUTPUT}")
print("  sudo docker compose up -d")
