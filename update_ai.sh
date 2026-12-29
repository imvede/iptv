#!/bin/sh
AI_U="https://chat""gpt.com"

HTML=$(curl -sL -A "Mozilla/5.0" -m 5 -x socks5h://127.0.0.1:8091 "$AI_U" 2>/dev/null)
CW=$(echo "$HTML" | grep -icE "chatgpt|openai")
BW=$(echo "$HTML" | grep -icE "just a moment|access denied|unable to load")

if [ "$CW" -gt 0 ] && [ "$BW" -eq 0 ]; then
    echo "ChatGPT proxy is OK (words=$CW)"
    exit 0
fi

H1="raw."
H2="githubusercontent.com"
wget -qO /tmp/ai_rad.json "https://${H1}${H2}/0xRadikal/Free-v2ray-Configs/main/verified/singbox.json" || exit 1

i=2
while [ $i -le 80 ]; do
    NODE=$(jsonfilter -i /tmp/ai_rad.json -e "@.outbounds[$i]" 2>/dev/null | sed 's/"tag": *"[^"]*"/"tag": "ai-out"/; s/^{/{"detour":"warp","routing_mark":2097152,/')
    i=$((i + 1))
    echo "$NODE" | grep -q '"reality"' || continue
    SRV=$(echo "$NODE" | jsonfilter -e "@.server")
    echo "Testing AI chain via 8086 -> $SRV..."

    cat << JSON > /tmp/test_ai.json
{
  "log": {"level": "fatal"},
  "inbounds": [{"type": "socks", "listen": "127.0.0.1", "listen_port": 8092}],
  "outbounds": [
    ${NODE},
    {"type": "socks", "tag": "warp", "server": "127.0.0.1", "server_port": 8086, "routing_mark": 2097152}
  ],
  "route": {"default_mark": 2097152, "final": "ai-out"}
}
JSON
    sing-box-full check -c /tmp/test_ai.json >/dev/null 2>&1 || continue
    sing-box-full run -c /tmp/test_ai.json >/dev/null 2>&1 &
    PID_T=$!
    sleep 1

    HTML=$(curl -sL -A "Mozilla/5.0" -m 5 -x socks5h://127.0.0.1:8092 "$AI_U" 2>/dev/null)
    CW=$(echo "$HTML" | grep -icE "chatgpt|openai")
    BW=$(echo "$HTML" | grep -icE "just a moment|access denied|unable to load")

    if [ "$CW" -gt 0 ] && [ "$BW" -eq 0 ]; then
        kill $PID_T 2>/dev/null
        sed 's/"listen_port": 8092/"listen_port": 8091/' /tmp/test_ai.json > /etc/ai.json
        /etc/init.d/ai-proxy restart
        rm -f /tmp/test_ai.json /tmp/ai_rad.json
        echo "SUCCESS AI chain via 8086 -> $SRV (words=$CW)"
        exit 0
    fi
    kill $PID_T 2>/dev/null
done

rm -f /tmp/test_ai.json /tmp/ai_rad.json
echo "No active AI chain node found"
exit 1
