import base64
import json
import subprocess
import time
import urllib.parse
import urllib.request

H_RAW = "https://" + "raw." + "githubusercontent.com"
SOURCES = [
    H_RAW + "/0xRadikal/Free-v2ray-Configs/main/verified/singbox.json",
    H_RAW + "/zieng2/wl/main/vless.txt",
    H_RAW + "/igareck/vpn-configs-for-russia/main/BLACK_VLESS_RUS.txt",
    H_RAW + "/igareck/vpn-configs-for-russia/main/WHITE-CIDR-RU-checked.txt",
]

TEST_URL = "https://" + "open." + "spotify.com"
GOOD_PORTS = {443, 8443, 2053, 2083, 2087, 2096}
BAD_SNI_SUFFIXES = (".ir", ".cn", ".ru")


def parse_vless_uri(uri):
    try:
        if not uri.startswith("vless://"):
            return None
        parsed = urllib.parse.urlparse(uri)
        uuid = parsed.username
        server = parsed.hostname
        port = parsed.port or 443
        if not uuid or not server or port not in GOOD_PORTS:
            return None
        qs = urllib.parse.parse_qs(parsed.query)
        if qs.get("security", [""])[0] != "reality":
            return None
        sni = qs.get("sni", [""])[0]
        pbk = qs.get("pbk", [""])[0]
        sid = qs.get("sid", [""])[0]
        fp = qs.get("fp", ["chrome"])[0]
        flow = qs.get("flow", [""])[0]
        if not sni or not pbk or sni.lower().endswith(BAD_SNI_SUFFIXES):
            return None
        node = {
            "type": "vless",
            "tag": "spotify-out",
            "server": server,
            "server_port": port,
            "uuid": uuid,
            "tls": {
                "enabled": True,
                "server_name": sni,
                "utls": {"enabled": True, "fingerprint": fp},
                "reality": {"enabled": True, "public_key": pbk, "short_id": sid},
            },
        }
        if flow:
            node["flow"] = flow
        return node
    except Exception:
        return None


def is_ru_friendly(out):
    if out.get("type") != "vless":
        return False
    tls = out.get("tls", {})
    if not tls.get("reality", {}).get("enabled"):
        return False
    if out.get("server_port") not in GOOD_PORTS:
        return False
    sni = (tls.get("server_name") or "").lower()
    if not sni or sni.endswith(BAD_SNI_SUFFIXES):
        return False
    return True


def fetch_reality_nodes():
    nodes = []
    seen = set()
    for url in SOURCES:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw_text = resp.read().decode("utf-8", errors="ignore").strip()

            if url.endswith(".json"):
                data = json.loads(raw_text)
                for out in data.get("outbounds", []):
                    if is_ru_friendly(out):
                        key = (out.get("server"), out.get("server_port"), out.get("uuid"))
                        if key not in seen:
                            seen.add(key)
                            out["tag"] = "spotify-out"
                            nodes.append(out)
            else:
                if "://" not in raw_text:
                    try:
                        raw_text = base64.b64decode(raw_text).decode("utf-8", errors="ignore")
                    except Exception:
                        pass
                for line in raw_text.splitlines():
                    node = parse_vless_uri(line.strip())
                    if node:
                        key = (node["server"], node["server_port"], node["uuid"])
                        if key not in seen:
                            seen.add(key)
                            nodes.append(node)
        except Exception as e:
            print(f"Skip source {url}: {e}")
    return nodes


def test_node(node, port):
    cfg = {
        "log": {"level": "fatal"},
        "inbounds": [{"type": "socks", "listen": "127.0.0.1", "listen_port": port}],
        "outbounds": [node, {"type": "direct", "tag": "direct"}],
        "route": {"final": "spotify-out"},
    }
    cfg_path = f"/tmp/test_{port}.json"
    with open(cfg_path, "w") as f:
        json.dump(cfg, f)

    proc = subprocess.Popen(["sing-box", "run", "-c", cfg_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.2)
    try:
        cmd = [
            "curl", "-s", "-o", "/tmp/page.html",
            "-w", "%{http_code}:%{speed_download}:%{time_starttransfer}",
            "-m", "5", "-x", f"socks5h://127.0.0.1:{port}", TEST_URL
        ]
        res = subprocess.check_output(cmd, text=True).strip()
        code, spd, ttfb = res.split(":")
        spd_val = float(spd)
        ttfb_val = float(ttfb)
        if code == "200" and spd_val >= 80000 and ttfb_val <= 2.5:
            with open("/tmp/page.html", "r", errors="ignore") as pf:
                html = pf.read()
            if "Spotify" in html and "not available in your country" not in html.lower():
                return spd_val, ttfb_val
    except Exception:
        pass
    finally:
        proc.terminate()
        proc.wait()
    return None


def main():
    nodes = fetch_reality_nodes()
    print(f"Collected {len(nodes)} RU-friendly Reality nodes")
    good = []
    for idx, node in enumerate(nodes[:250]):
        res = test_node(node, 18080)
        if res:
            spd, ttfb = res
            print(f"OK #{idx}: {node.get('server')}:{node.get('server_port')} | speed={int(spd)} B/s")
            good.append((spd, ttfb, node))
            if len(good) >= 15:
                break

    good.sort(key=lambda x: (-x[0], x[1]))
    out_data = {
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "nodes": [item[2] for item in good]
    }
    with open("spotify_nodes.json", "w") as f:
        json.dump(out_data, f, indent=2)
    print(f"Saved {len(good)} top nodes to spotify_nodes.json")


if __name__ == "__main__":
    main()
