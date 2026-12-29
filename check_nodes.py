import base64
from concurrent.futures import ThreadPoolExecutor
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request

PROTO = "https:" + "//"
HOST = "raw." + "github" + "usercontent.com"

SOURCES = [
    PROTO + HOST + "/" + "/".join(["0xRadikal", "Free-v2ray-Configs", "main", "verified", "singbox.json"]),
    PROTO + HOST + "/" + "/".join(["igareck", "vpn-configs-for-russia", "main", "BLACK_VLESS_RUS.txt"]),
]

TEST_URL = PROTO + "open." + "spotify." + "com"
AI_URL = PROTO + "chat" + "gpt." + "com"
GOOD_PORTS = {443, 8443, 2053, 2083, 2087, 2096}
BAD_SNI_SUFFIXES = (".ir", ".cn", ".ru", ".pages.dev", ".workers.dev")
IPV4_RE = re.compile(r"^\d+\.\d+\.\d+\.\d+$")

BLOCKED_PREFIXES = (
    "104.16.", "104.17.", "104.18.", "104.19.", "104.20.", "104.21.",
    "104.22.", "104.23.", "104.24.", "104.25.", "104.26.", "104.27.",
    "172.64.", "172.65.", "172.66.", "172.67.", "162.158.", "162.159.", "188.114.",
    "47.253.", "47.251.", "47.254.", "8.210.", "8.219.",
)

def is_clean_target(server, port, sni):
    if not server or not IPV4_RE.match(server):
        return False
    if server in ("0.0.0.0", "127.0.0.1") or server.startswith(BLOCKED_PREFIXES):
        return False
    if port not in GOOD_PORTS:
        return False
    sni_low = (sni or "").lower().strip()
    if "." not in sni_low or sni_low.endswith(BAD_SNI_SUFFIXES):
        return False
    return True

def parse_vless_uri(uri):
    try:
        if not uri.startswith("vless://"):
            return None
        parsed = urllib.parse.urlparse(uri)
        uuid = parsed.username
        server = parsed.hostname or ""
        port = parsed.port or 443
        qs = urllib.parse.parse_qs(parsed.query)
        sec = qs.get("security", [""])[0]
        net = qs.get("type", ["tcp"])[0]
        sni = qs.get("sni", [""])[0] or qs.get("host", [""])[0]
        fp = qs.get("fp", ["chrome"])[0]

        if not uuid or sec not in ("reality", "tls") or not is_clean_target(server, port, sni):
            return None

        tls_obj = {
            "enabled": True,
            "server_name": sni,
            "utls": {"enabled": True, "fingerprint": fp},
        }

        if sec == "reality":
            pbk = qs.get("pbk", [""])[0]
            sid = qs.get("sid", [""])[0]
            if not pbk:
                return None
            tls_obj["reality"] = {"enabled": True, "public_key": pbk, "short_id": sid}

        node = {
            "type": "vless",
            "tag": "spotify-out",
            "server": server,
            "server_port": port,
            "uuid": uuid,
            "tls": tls_obj,
        }

        flow = qs.get("flow", [""])[0]
        if flow and net == "tcp":
            node["flow"] = flow

        if net == "ws":
            path = urllib.parse.unquote(qs.get("path", ["/"])[0])
            host = qs.get("host", [sni])[0]
            node["transport"] = {"type": "ws", "path": path, "headers": {"Host": host}}
        elif net == "grpc":
            svc = urllib.parse.unquote(qs.get("serviceName", [""])[0])
            node["transport"] = {"type": "grpc", "service_name": svc}
        elif net != "tcp":
            return None

        return node
    except Exception:
        return None

def fetch_nodes():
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
                    if out.get("type") == "vless" and out.get("tls", {}).get("reality", {}).get("enabled"):
                        srv = out.get("server") or ""
                        prt = out.get("server_port") or 0
                        sni = out.get("tls", {}).get("server_name") or ""
                        if is_clean_target(srv, prt, sni):
                            key = (srv, prt, out.get("uuid"))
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
                ai_html = subprocess.check_output(
                    ["curl", "-sL", "-m", "5", "-x", f"socks5h://127.0.0.1:{port}", AI_URL],
                    text=True, errors="ignore"
                )
                if "chatgpt" in ai_html.lower() or "openai" in ai_html.lower():
                    return (spd_val, ttfb_val, node)
    except Exception:
        pass
    finally:
        proc.terminate()
        proc.wait()
    return None

def main():
    nodes = fetch_nodes()[:300]
    print(f"Testing {len(nodes)} real non-CF VPS nodes on standard ports...")
    good = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        for res in pool.map(test_worker, enumerate(nodes)):
            if res:
                good.append(res)
                if len(good) >= 25:
                    break

    good.sort(key=lambda x: (-x[0], x[1]))
    out_data = {
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "nodes": [item[2] for item in good]
    }
    with open("spotify_nodes.json", "w") as f:
        json.dump(out_data, f, indent=2)
    print(f"Saved {len(good)} top real VPS nodes to spotify_nodes.json")

if __name__ == "__main__":
    main()
