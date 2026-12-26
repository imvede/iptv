import json
import subprocess
import time
import urllib.request

H_RAW = "https://" + "raw." + "githubusercontent.com"
SOURCES = [
    H_RAW + "/0xRadikal/Free-v2ray-Configs/main/verified/singbox.json",
    H_RAW + "/soroushmirzaei/telegram-configs-collector/main/protocols/reality",
]

TEST_URL = "https://" + "open." + "spotify.com"

def fetch_reality_nodes():
    nodes = []
    seen = set()
    for url in SOURCES:
        if not url.endswith(".json"):
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            for out in data.get("outbounds", []):
                if out.get("type") == "vless" and out.get("tls", {}).get("reality", {}).get("enabled"):
                    key = (out.get("server"), out.get("server_port"), out.get("uuid"))
                    if key not in seen:
                        seen.add(key)
                        out["tag"] = "spotify-out"
                        nodes.append(out)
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
    print(f"Collected {len(nodes)} Reality nodes")
    good = []
    for idx, node in enumerate(nodes[:150]):
        res = test_node(node, 18080)
        if res:
            spd, ttfb = res
            print(f"OK #{idx}: {node.get('server')} | speed={int(spd)} B/s | ttfb={ttfb:.2f}s")
            good.append((spd, ttfb, node))
            if len(good) >= 5:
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
