# -*- coding: utf-8 -*-
"""无界面验证 Engine：连一个节点，实际访问 MyWhoosh。"""
import sys, os, json, time, ssl, urllib.request
sys.path.insert(0, r"C:\Users\Admin\Doubao\chats\2026-12-06\new-chat-3")
from MyWhooshClient import Engine, NODES_FILE, LISTEN_PORT

logs = []
eng = Engine(lambda m: (logs.append(m), print("  ", m)))

nodes = json.load(open(NODES_FILE, encoding="utf-8"))
print("节点数", len(nodes))

# 用引擎测速筛一遍
print("\n== 用内核测速 ==")
t = time.time()
ok = eng.test_nodes(nodes[:20])
print(f"可用 {len(ok)}/{len(nodes[:20])}，耗时 {time.time()-t:.1f}s")
for n in ok[:8]:
    print(f"   {n['type']:<6} {n['server']:<32}:{n['port']:<6} {n['_delay']}ms")

if not ok:
    print("没有可用节点")
    sys.exit(1)

# 连最快节点
best = ok[0]
print(f"\n== 连接 {best['server']}:{best['port']} ==")
t = time.time()
assert eng.connect(best, tun=False)
print(f"内核启动 {time.time()-t:.1f}s")
d = eng.delay("MW")
print("链路延迟:", d)

# 通过本地端口访问 MyWhoosh
opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({"https": f"http://127.0.0.1:{LISTEN_PORT}"}),
    urllib.request.HTTPSHandler(context=ssl.create_default_context()),
)
for u in ["https://services.mywhoosh.com/", "https://coaching.mywhoosh.com/",
          "https://prod-client-backend.mywhoosh.com/"]:
    t = time.time()
    try:
        r = opener.open(urllib.request.Request(u, headers={"User-Agent": "MW/1"}), timeout=20)
        print(f"  {u.split('/')[2]:<38} {r.status}  {int((time.time()-t)*1000)}ms")
    except urllib.error.HTTPError as e:
        print(f"  {u.split('/')[2]:<38} {e.code}  {int((time.time()-t)*1000)}ms")
    except Exception as e:
        print(f"  {u.split('/')[2]:<38} FAIL {type(e).__name__}")

eng.disconnect()
print("\n已断开")