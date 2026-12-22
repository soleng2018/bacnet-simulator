# HVAC lab on a new machine (macvlan + DHCP)

This lab runs each simulated device in its own container. Each container joins your LAN through a Docker macvlan network with its own MAC address, gets its IP from your **LAN's DHCP server**, and listens on the standard BACnet port, UDP 47808.

| Container | BACnet ID | MAC address | DHCP hostname |
|---|---|---|---|
| `bacnet-ahu-01` | 1001 | `00:10:8D:88:00:01` | `JCI-AHU-01` |
| `bacnet-fcu-01` | 2001 | `FC:71:FA:88:00:02` | `TRANE-FCU-01` |
| `bacnet-fcu-02` | 2002 | `00:A0:03:88:00:03` | `SIEMENS-FCU-02` |
| `bacnet-tstat-01` | 3001 | `00:22:6A:88:00:04` | `HONEYWELL-TSTAT-01` |
| `bacnet-zc-01` | 4001 | `00:40:AE:88:00:05` | `DELTA-ZC-01` |
| `bacnet-oat-01` | 5001 | `00:11:00:88:00:06` | `SCHNEIDER-OAT-01` |
| `bacnet-co2-01` | 5002 | `00:E0:C9:88:00:07` | `ALC-CO2-01` |

## Before you start

- **Linux host** with Docker Engine 25+ and the Docker Compose plugin 2.24+. Docker Desktop on macOS or Windows won't work, because its containers can't join the physical LAN this way.
- **Wired network interface.** Most Wi-Fi access points reject several MAC addresses from one client.
- **DHCP server** on that LAN with at least seven free addresses.
- **Switch port that allows at least eight MAC addresses** (the host plus seven devices). Port security, 802.1X or NAC may block them.
- **If the host is a VM,** allow promiscuous mode and forged transmits / MAC spoofing on its virtual switch.
- **Only one copy of the lab per LAN.** A second copy would reuse the same MAC addresses and BACnet IDs. [Change them](#change-the-devices) first.

> **Security:** the dashboard and API are open to everyone on the LAN, without a password, and the containers run as root with extra network privileges. Use an isolated lab network.

Check the versions:

```bash
docker version --format '{{.Server.Version}}'
docker compose version
```

If Docker reports "permission denied", put `sudo` before the `docker` commands in this guide.

## 1. Get the code

```bash
git clone git@github.com:soleng2018/bacnet-simulator.git
cd bacnet-simulator
```

This needs an SSH key on the new machine that has access to the repository. Run the remaining commands from this folder.

## 2. Build the two images

Build them in this order; the second is based on the first.

```bash
docker build -t bacnet-simulator:lab .
docker build -f Dockerfile.dhcp -t bacnet-simulator:dhcp .
```

## 3. Create the macvlan network

Find the wired interface, its subnet and the gateway:

```bash
ip -br -4 addr
ip route
```

Replace all four values with your own, then create the network:

```bash
PARENT=enp3s0
SUBNET=192.168.88.0/24
GATEWAY=192.168.88.1
IP_RANGE=192.168.88.224/28

docker network create \
  --driver macvlan \
  --subnet "$SUBNET" \
  --gateway "$GATEWAY" \
  --ip-range "$IP_RANGE" \
  -o parent="$PARENT" \
  -o macvlan_mode=bridge \
  bacnet-lan
```

- Keep the name `bacnet-lan`; the Compose file expects it.
- `IP_RANGE` must be a block of at least seven unused addresses **outside your DHCP pool**. Docker gives each container a temporary address from it, which the startup script replaces with the DHCP address.
- For a tagged VLAN, use a subinterface as the parent, such as `PARENT=enp3s0.88`.

## 4. Optional: reserve addresses

For addresses that never change, add DHCP reservations for the MAC addresses in the table above.

## 5. Start the lab

```bash
docker compose -f hvac-lab/compose.yaml up -d
```

The containers start again after a reboot unless you stopped them.

## 6. Check it

Allow about 30 seconds, then list each device's DHCP address and health:

```bash
for d in ahu-01 fcu-01 fcu-02 tstat-01 zc-01 oat-01 co2-01; do
  printf '%-10s ' "$d"
  docker exec "bacnet-$d" ip -4 -o addr show dev eth0 | awk '{printf "%s  ", $4}'
  docker exec "bacnet-$d" python -c 'import httpx; print(httpx.get("http://127.0.0.1:8080/api/health").json()["status"])'
done
```

Every line should show an address from your DHCP server and `ok`. "Up" in `docker ps` doesn't prove that the simulator is running.

`docker network inspect bacnet-lan` shows the temporary addresses, **not** the real ones.

From **another machine** on the LAN:

- Open `http://<device-ip>:8080/ui`. Each device has its own dashboard.
- Send a BACnet Who-Is broadcast on UDP 47808. All seven devices should answer. UDP can drop a reply, so repeat it if one is missing.

**Don't test from the Docker host.** Macvlan normally blocks traffic between the host and its own containers. On some networks web access works anyway, but broadcast discovery still doesn't.

## Everyday commands

| Task | Command |
|---|---|
| Follow one device's log | `docker logs -f bacnet-ahu-01` |
| Stop and remove the containers | `docker compose -f hvac-lab/compose.yaml down` |
| Apply a script or image change | Repeat step 2, then `docker compose -f hvac-lab/compose.yaml up -d --force-recreate` |
| Remove the network (after `down`) | `docker network rm bacnet-lan` |

`down` keeps the data volumes. Adding `-v` **deletes** each device's database and DHCP lease.

## Change the devices

`compose.yaml` and the device folders here are generated, so direct edits are lost the next time the generator runs. Instead:

1. Edit the points in `config/devices/`. Edit MAC addresses and hostnames in the `DEVICES` table in `generate-hvac-lab.py`.
2. To change a BACnet ID, set the same new ID in both places.
3. With the `bacnet-simulator:lab` image built, regenerate and recreate:

```bash
sudo apt install python3-yaml
python3 generate-hvac-lab.py
docker compose -f hvac-lab/compose.yaml up -d --force-recreate
```

The `apt` command is for Debian and Ubuntu. If you changed files under `src/`, rebuild both images first.

## Troubleshooting

| Problem | Likely cause and fix |
|---|---|
| `network bacnet-lan declared as external, but could not be found` | Do step 3. |
| `pull access denied for bacnet-simulator` | Build both images, in order (step 2). |
| Log repeats `DHCPDISCOVER`, then `No DHCP lease obtained` | Wrong parent interface or VLAN, full DHCP pool, or a switch or VM blocking the extra MAC addresses. |
| `Syntax error: Bad for loop variable` | `dhcp-entrypoint.sh` must have `#!/bin/bash` as its very first line. Fix it and rebuild. |
| Container restarts after an address change | Expected: it restarts so that BACnet uses the new address. |
| Web page works but BACnet discovery doesn't | Test from another machine in the same subnet. Broadcasts don't cross routers, and client isolation can block them. |
