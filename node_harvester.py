#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
节点挖掘器：从公开免费节点源抓取 → 解析 → 并发测速 → 真实代理验证 → 输出可用节点

用法：
    python node_harvester.py                # 抓取 + 测速 + 输出
    python node_harvester.py --top 30       # 只保留最快 30 个
    python node_harvester.py --verify-trojan # 额外做 Trojan 真实隧道验证
"""

import os, re, sys, ssl, json, time, socket, base64, argparse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

# ------------------------------------------------------------ 节点源

SOURCES = [
    "https://raw.githubusercontent.com/freefq/free/master/v2",
    "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/v2ray.txt",
    "https://raw.githubusercontent.com/Pawdroid/Free-servers/main/sub",
    "https://raw.githubusercontent.com/aiboboxx/v2rayfree/main/v2",
    "https://raw.githubusercontent.com/mfuu/v2ray/master/v2ray",
    "https://raw.githubusercontent.com/ripaojiedian/freenode/main/sub",
    "https://raw.githubusercontent.com/peasoft/NoMoreWalls/master/list.txt",
    "https://raw.githubusercontent.com/Barabama/FreeNodes/main/nodes/nodefree.txt",
    "https://raw.githubusercontent.com/free18/v2ray/main/v2",
    "https://raw.githubusercontent.com/vveg26/get_proxy/main/dist/v2ray.config.txt",
    "https://raw.githubusercontent.com/mahdibland/ShadowsocksAggregator/master/Eternity",
    "https://raw.githubusercontent.com/w1770946466/Auto_proxy/main/Long_term_subscription_num",
    "https://raw.githubusercontent.com/Flik6/getNode/main/v2ray.txt",
    "https://raw.githubusercontent.com/anaer/Sub/main/clash.yaml",
    "https://raw.githubusercontent.com/chengaopan/AutoMergePublicNodes/master/list.yml",
    # 国内镜像加速（同一批上游，换 CDN）
    "https://raw.gitmirror.com/ermaozi/get_subscribe/main/subscribe/v2ray.txt",
    "https://raw.gitmirror.com/peasoft/NoMoreWalls/master/list.txt",
    "https://raw.gitmirror.com/aiboboxx/v2rayfree/main/v2",
]

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122 Safari/537.36"

# ------------------------------------------------------------ 抓取


def fetch(url, timeout=15):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as r:
            raw = r.read()
        return raw.decode("utf-8", "ignore")
    except Exception:
        return ""


def fetch_all(sources):
    texts = []
    with ThreadPoolExecutor(max_workers=min(6, len(sources))) as ex:
        futs = {ex.submit(fetch, u): u for u in sources}
        for fut in as_completed(futs):
            u = futs[fut]
            try:
                t = fut.result()
            except Exception:
                t = ""
            if t:
                print(f"  [OK] {u.split('/')[-1][:40]:<42} {len(t)} 字符")
                texts.append(t)
            else:
                print(f"  [--] {u.split('/')[-1][:40]:<42} 失败")
    return texts


# ------------------------------------------------------------ 解析


def b64d(s):
    s = s.strip().replace("-", "+").replace("_", "/")
    s += "=" * (-len(s) % 4)
    try:
        return base64.b64decode(s).decode("utf-8", "ignore")
    except Exception:
        return ""


def parse_uri(uri):
    """把一条分享链接解析成统一节点字典。"""
    if uri.startswith("vmess://"):
        try:
            j = json.loads(b64d(uri[8:]))
            return {
                "type": "vmess", "name": str(j.get("ps") or ""),
                "server": str(j.get("add") or ""), "port": int(j.get("port") or 0),
                "uuid": str(j.get("id") or ""), "aid": int(j.get("aid") or 0),
                "net": str(j.get("net") or "tcp"), "tls": str(j.get("tls") or ""),
                "sni": str(j.get("sni") or j.get("host") or ""),
                "path": str(j.get("path") or "/"), "host": str(j.get("host") or ""),
            }
        except Exception:
            return None

    if uri.startswith("vless://"):
        try:
            body, _, frag = uri[8:].partition("#")
            user, _, hostport = body.partition("@")
            hostport, _, qs = hostport.partition("?")
            host, _, port = hostport.rpartition(":")
            q = dict(p.split("=", 1) for p in qs.split("&") if "=" in p)
            return {
                "type": "vless", "name": urllib.parse.unquote(frag),
                "server": host.strip("[]"), "port": int(port), "uuid": user,
                "net": q.get("type", "tcp"), "tls": q.get("security", ""),
                "sni": q.get("sni", ""), "path": q.get("path", "/"),
                "host": q.get("host", ""), "flow": q.get("flow", ""),
                "q": q,
            }
        except Exception:
            return None

    if uri.startswith("trojan://"):
        try:
            body, _, frag = uri[8:].partition("#")
            pwd, _, hostport = body.partition("@")
            hostport, _, qs = hostport.partition("?")
            host, _, port = hostport.rpartition(":")
            q = dict(p.split("=", 1) for p in qs.split("&") if "=" in p)
            return {
                "type": "trojan", "name": urllib.parse.unquote(frag),
                "server": host.strip("[]"), "port": int(port), "password": pwd,
                "sni": q.get("sni") or q.get("peer") or "", "udp": True,
            }
        except Exception:
            return None

    if uri.startswith("ss://"):
        try:
            body = uri[5:]
            frag = ""
            if "#" in body:
                body, frag = body.split("#", 1)
            qs = ""
            if "?" in body:
                body, qs = body.split("?", 1)
            if "@" in body:
                userinfo, hostport = body.rsplit("@", 1)
                dec = b64d(userinfo)
                if ":" not in dec:
                    return None
                method, _, pwd = dec.partition(":")
                host, _, port = hostport.rpartition(":")
                return {
                    "type": "ss", "name": urllib.parse.unquote(frag),
                    "server": host.strip("[]"), "port": int(port),
                    "method": method, "password": pwd,
                }
            else:
                dec = b64d(body)
                if "@" not in dec:
                    return None
                userinfo, hostport = dec.rsplit("@", 1)
                method, _, pwd = userinfo.partition(":")
                host, _, port = hostport.rpartition(":")
                return {
                    "type": "ss", "name": urllib.parse.unquote(frag),
                    "server": host.strip("[]"), "port": int(port),
                    "method": method, "password": pwd,
                }
        except Exception:
            return None

    return None


import urllib.parse  # noqa: E402

PATTERN = re.compile(r"(?:vmess|vless|trojan|ss)://[^\s\"'<>,()]+")


def extract(texts):
    seen = set()
    nodes = []
    for t in texts:
        # 有些源整个文件是 base64
        if "://" not in t:
            t = b64d(t)
        for uri in PATTERN.findall(t):
            uri = uri.strip()
            n = parse_uri(uri)
            if not n or not n.get("server") or not n.get("port"):
                continue
            key = (n["type"], n["server"].lower(), n["port"])
            if key in seen:
                continue
            seen.add(key)
            n["_uri"] = uri
            nodes.append(n)
    return nodes


# ------------------------------------------------------------ 测速


def tcp_probe(host, port, timeout=5):
    t = time.time()
    s = socket.create_connection((host, port), timeout=timeout)
    s.close()
    return int((time.time() - t) * 1000)


def tls_probe(host, port, sni, timeout=6):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    t = time.time()
    raw = socket.create_connection((host, port), timeout=timeout)
    s = ctx.wrap_socket(raw, server_hostname=sni or host)
    ver = s.version()
    s.close()
    return int((time.time() - t) * 1000), ver


def check(n):
    """返回 (节点, 延迟ms, 说明)"""
    host, port = n["server"], n["port"]
    try:
        ms = tcp_probe(host, port)
    except Exception as e:
        return n, -1, f"TCP不可达:{type(e).__name__}"
    # TLS 节点再握一次手
    need_tls = n["type"] == "trojan" or n.get("tls") in ("tls", "reality")
    if need_tls:
        try:
            ms2, ver = tls_probe(host, port, n.get("sni") or "")
            return n, ms2, f"TLS {ver}"
        except Exception as e:
            return n, -2, f"TLS失败:{type(e).__name__}"
    return n, ms, "TCP"


# ------------------------------------------------------------ Trojan 真实验证

def trojan_verify(n):
    """对 trojan 节点做真实隧道测试：CONNECT www.gstatic.com:80 并收 HTTP 响应。"""
    try:
        sys.path.insert(0, r"C:\Users\Admin\Doubao\chats\2026-12-06\new-chat-1")
        import mywhoosh_proxy as mwp

        cfg = {"server": n["server"], "port": n["port"], "password": n["password"],
               "sni": n.get("sni") or n["server"], "skip-cert-verify": "true"}
        node = mwp.TrojanNode(cfg)
        return node.probe(timeout=8)
    except Exception:
        return -1


# ------------------------------------------------------------ 输出


def to_clash_yaml(nodes):
    lines = ["proxies:"]
    for n in nodes:
        name = (n.get("name") or f"{n['type']}-{n['server'][:12]}").replace(":", " ").replace("#", " ")[:40]
        name = f"{name} [{n['_ms']}ms]"
        if n["type"] == "trojan":
            lines.append(f"  - {{name: \"{name}\", type: trojan, server: {n['server']}, port: {n['port']}, "
                         f"password: \"{n['password']}\", sni: {n.get('sni') or n['server']}, skip-cert-verify: true, udp: true}}")
        elif n["type"] == "vless":
            lines.append(f"  - {{name: \"{name}\", type: vless, server: {n['server']}, port: {n['port']}, "
                         f"uuid: \"{n['uuid']}\", tls: true, servername: {n.get('sni') or n['server']}, "
                         f"skip-cert-verify: true, network: {n.get('net','tcp')}, udp: true}}")
        elif n["type"] == "vmess":
            lines.append(f"  - {{name: \"{name}\", type: vmess, server: {n['server']}, port: {n['port']}, "
                         f"uuid: \"{n['uuid']}\", alterId: {n.get('aid',0)}, cipher: auto, "
                         f"tls: {'true' if n.get('tls') else 'false'}, network: {n.get('net','tcp')}, udp: true}}")
        elif n["type"] == "ss":
            lines.append(f"  - {{name: \"{name}\", type: ss, server: {n['server']}, port: {n['port']}, "
                         f"cipher: {n['method']}, password: \"{n['password']}\", udp: true}}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--verify-trojan", action="store_true")
    ap.add_argument("--out", type=str, default="nodes_available")
    args = ap.parse_args()

    print("=" * 70)
    print("阶段 1/3  抓取公开节点源")
    print("=" * 70)
    texts = fetch_all(SOURCES)
    if not texts:
        print("所有源都抓取失败，请检查网络")
        return 1

    print()
    print("阶段 2/3  解析分享链接")
    nodes = extract(texts)
    stat = {}
    for n in nodes:
        stat[n["type"]] = stat.get(n["type"], 0) + 1
    print(f"  解析到 {len(nodes)} 个去重节点：{stat}")

    print()
    print("阶段 3/3  并发测速")
    t0 = time.time()
    results = []
    with ThreadPoolExecutor(max_workers=64) as ex:
        futs = [ex.submit(check, n) for n in nodes]
        done = 0
        for fut in as_completed(futs):
            done += 1
            try:
                n, ms, note = fut.result()
            except Exception:
                continue
            if ms > 0:
                n["_ms"] = ms
                n["_note"] = note
                results.append(n)
            if done % 200 == 0:
                print(f"  已测 {done}/{len(nodes)}，可用 {len(results)}")

    results.sort(key=lambda x: x["_ms"])
    print(f"  测速完成，{len(results)} 个可达（{(time.time()-t0):.1f}s）")

    # Trojan 真实验证
    trojans = [n for n in results if n["type"] == "trojan"]
    if args.verify_trojan and trojans:
        print()
        print(f"阶段 4/4  Trojan 真实隧道验证（{len(trojans)} 个）")
        ok = []
        with ThreadPoolExecutor(max_workers=8) as ex:
            futs = {ex.submit(trojan_verify, n): n for n in trojans}
            for fut in as_completed(futs):
                n = futs[fut]
                try:
                    ms = fut.result()
                except Exception:
                    ms = -1
                if ms > 0:
                    n["_verify_ms"] = ms
                    ok.append(n)
                    print(f"  ✅ {n['server']}:{n['port']}  HTTP隧道 {ms}ms")
                else:
                    print(f"  ❌ {n['server']}:{n['port']}  握手失败")
        results = results + []  # 保持原列表
        verified_trojans = ok
    else:
        verified_trojans = []

    final = results[:args.top]
    out_json = os.path.join(os.getcwd(), args.out + ".json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(final, f, ensure_ascii=False, indent=2)
    out_yaml = os.path.join(os.getcwd(), args.out + ".yaml")
    with open(out_yaml, "w", encoding="utf-8") as f:
        f.write(to_clash_yaml(final))

    print()
    print("=" * 70)
    print(f"Top {len(final)} 可用节点（按延迟排序）")
    print("=" * 70)
    for i, n in enumerate(final[:30], 1):
        print(f"{i:>3}. [{n['type']:<6}] {n['server']:<28}:{n['port']:<5} {n['_ms']:>5}ms  {n['_note']:<12} {n.get('name','')[:26]}")

    if verified_trojans:
        print()
        print(f"Trojan 真实可用 {len(verified_trojans)} 个：")
        for n in verified_trojans[:15]:
            print(f"   {n['server']}:{n['port']}  {n['_verify_ms']}ms")

    print()
    print(f"已写出：{out_json}")
    print(f"        {out_yaml}")
    return 0


if __name__ == "__main__":
    sys.exit(main())