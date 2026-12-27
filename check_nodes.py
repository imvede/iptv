import base64
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
import json
import subprocess
import time
import urllib.parse
import urllib.request

PROTO = "https:" + "//"
HOST = "raw." + "github" + "usercontent.com"

SOURCES = [
    PROTO + HOST + "/" + "/".join(["igareck", "vpn-configs-for-russia", "main", "WHITE-CIDR-RU-checked.txt"]),
    PROTO + HOST + "/" + "/".join(["0xRadikal", "Free-v2ray-Configs", "main", "verified", "singbox.json"]),
    PROTO + HOST + "/" + "/".join(["zieng2", "wl", "main", "vless.txt"]),
    PROTO + HOST + "/" + "/".join(["igareck", "vpn-configs-for-russia", "main", "BLACK_VLESS_RUS.txt"]),
]

TEST_URL = PROTO + "open." + "spotify." + "com"
AI_URL = PROTO + "chat" + "gpt." + "com"
BAD_SNI_SUFFIXES = (".ir", ".cn", ".ru")

def parse_vless_uri(uri):
    try:
        if not uri.startswith("vless://"):
            return None
        parsed = urllib.parse.urlparse(uri)
        uuid = parsed.username
        server = parsed.hostname
        port = parsed.port or 443
        if not uuid or not server:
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

def fetch_reality_nodes():
    per_source = []
    seen = set()
    for url in SOURCES:
        bucket = []
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw_text = resp.read().decode("utf-8", errors="ignore").strip()
            if url.endswith(".json"):
                data = json.loads(raw_text)
                for out in data.get("outbounds", []):
                    if out.get("type") == "vless" and out.get("tls", {}).get("reality", {}).get("enabled"):
                        sni = (out.get("tls", {}).get("server_name") or "").lower()
                        if sni and not sni.endswith(BAD_SNI_SUFFIXES):
                            key = (out.get("server"), out.get("server_port"), out.get("uuid"))
                            if key not in seen:
                                seen.add(key)
                                out["tag"] = "spotify-out"
                                bucket.append(out)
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
                            bucket.append(node)
        except Exception as e:
            print(f"Skip source {url}: {e}")
        per_source.append(bucket[:80])

    mixed = []
    for group in zip_longest(*per_source):
        for item in group:
            if item is not None:
                mixed.append(item)
    return mixed

def test_worker(args):
    idx, node = args
    port = 18100 + (idx % 50)
    cfg = {
        "log": {"level": "fatal"},
        "inbounds": [{"type": "socks", "listen": "127.0.0.1", "listen_port": port}],
        "outbounds": [node, {"type": "direct", "tag": "direct"}],
        "route": {"final": "spotify-out"},
    }
    cfg_path = f"/tmp/test_{port}_{idx}.json"
    with open(cfg_path, "w") as f:
        json.dump(cfg, f)

    proc = subprocess.Popen(["sing-box", "run", "-c", cfg_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    try:
        cmd = [
            "curl", "-s", "-o", f"/tmp/page_{port}_{idx}.html",
            "-w", "%{http_code}:%{speed_download}:%{time_starttransfer}",
            "-m", "4", "-x", f"socks5h://127.0.0.1:{port}", TEST_URL
        ]
        res = subprocess.check_output(cmd, text=True).strip()
        code, spd, ttfb = res.split(":")
        spd_val = float(spd)
        ttfb_val = float(ttfb)
        if code == "200" and spd_val >= 50000 and ttfb_val <= 3.0:
            with open(f"/tmp/page_{port}_{idx}.html", "r", errors="ignore") as pf:
                html = pf.read()
            if "Spotify" in html and "not available in your country" not in html.lower():
                ai_code = subprocess.check_output(
                    ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-m", "4", "-x", f"socks5h://127.0.0.1:{port}", AI_URL],
                    text=True
                ).strip()
                if ai_code in ("200", "301", "302", "307"):
                    return (spd_val, ttfb_val, node)
    except Exception:
        pass
    finally:
        proc.terminate()
        proc.wait()
    return None

def main():
    nodes = fetch_reality_nodes()[:240]
    print(f"Testing {len(nodes)} mixed Reality nodes for Spotify + ChatGPT...")
    good = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        for res in pool.map(test_worker, enumerate(nodes)):
            if res:
                good.append(res)
                if len(good) >= 20:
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
