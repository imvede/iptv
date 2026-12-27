#!/bin/sh
SP_URL="https://open.""spotify.com"
AI_URL="https://chat""gpt.com"

CUR_RES=$(curl -s -o /dev/null -w "%{http_code}:%{speed_download}" -m 4 -x socks5h://127.0.0.1:8090 "$SP_URL" 2>/dev/null)
CODE=$(echo "$CUR_RES" | cut -d: -f1)
SPD=$(echo "$CUR_RES" | cut -d: -f2 | cut -d. -f1)
AI_CODE=$(curl -s -o /dev/null -w "%{http_code}" -m 4 -x socks5h://127.0.0.1:8090 "$AI_URL" 2>/dev/null)

if [ "$CODE" = "200" ] && [ "${SPD:-0}" -ge 30000 ] && [ "$AI_CODE" != "000" ] && [ "$AI_CODE" != "403" ]; then
    echo "Spotify/AI proxy is OK (${SPD} B/s, AI=${AI_CODE})"
    exit 0
fi

H1="raw."
H2="githubusercontent.com"
curl -s -m 10 "https://${H1}${H2}/imvede/iptv/main/spotify_nodes.json" -o /tmp/gh_nodes.json || exit 1

i=0
while [ $i -lt 30 ]; do
    NODE=$(jsonfilter -i /tmp/gh_nodes.json -e "@.nodes[$i]" 2>/dev/null)
    [ -z "$NODE" ] && break
    i=$((i + 1))
    SRV=$(echo "$NODE" | jsonfilter -e "@.server")
    PRT=$(echo "$NODE" | jsonfilter -e "@.server_port")
    curl -s --connect-timeout 1 -m 1 "http://${SRV}:${PRT}" >/dev/null 2>&1
    [ $? -eq 28 ] && continue
    echo "Testing reachable node #$i ($SRV:$PRT)..."

    cat << JSON > /tmp/test_sp.json
{
  "log": {"level": "fatal"},
  "dns": {"servers": [{"tag": "ya", "address": "77.88.8.8", "detour": "direct"}], "strategy": "ipv4_only"},
  "inbounds": [{"type": "socks", "listen": "127.0.0.1", "listen_port": 8089}],
  "outbounds": [${NODE}, {"type": "direct", "tag": "direct", "routing_mark": 2097152}],
  "route": {"default_mark": 2097152, "final": "spotify-out"}
}
JSON
    sing-box-full check -c /tmp/test_sp.json >/dev/null 2>&1 || continue
    sing-box-full run -c /tmp/test_sp.json >/dev/null 2>&1 &
    PID_T=$!
    sleep 1

    RES=$(curl -s -o /tmp/sp_page.html -w "%{http_code}:%{speed_download}" -m 4 -x socks5h://127.0.0.1:8089 "$SP_URL" 2>/dev/null)
    RC=$(echo "$RES" | cut -d: -f1)
    RS=$(echo "$RES" | cut -d: -f2 | cut -d. -f1)
    AC=$(curl -s -o /dev/null -w "%{http_code}" -m 4 -x socks5h://127.0.0.1:8089 "$AI_URL" 2>/dev/null)

    if [ "$RC" = "200" ] && grep -q "Spotify" /tmp/sp_page.html 2>/dev/null && [ "$AC" != "000" ] && [ "$AC" != "403" ]; then
        kill $PID_T 2>/dev/null
        sed 's/"listen_port": 8089/"listen_port": 8090/' /tmp/test_sp.json > /etc/spotify.json
        /etc/init.d/spotify-proxy restart
        rm -f /tmp/test_sp.json /tmp/gh_nodes.json /tmp/sp_page.html
        echo "SUCCESS at clean node #$i (${RS} B/s, AI=${AC})"
        exit 0
    fi
    kill $PID_T 2>/dev/null
done

rm -f /tmp/test_sp.json /tmp/gh_nodes.json /tmp/sp_page.html
echo "No active node in GitHub list"
exit 1
