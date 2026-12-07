# Chrome DevTools Protocol (CDP) Tanpa MCP

Tutorial lengkap cara mengimplementasikan Chrome DevTools Protocol langsung di
agent sendiri — tanpa MCP server — supaya agent bisa membaca dan mengendalikan
Chrome (navigasi, evaluasi JavaScript, console, network, screenshot).

Semua langkah di sini sudah dites langsung di VM ini (8 Des 2026):
Chrome 159.0.8154.6, Protocol-Version 1.3. Versi Chrome di tempat lain boleh
beda, tapi protokolnya sama.

## 1. Apa itu CDP (dan bedanya dengan MCP)

- **CDP** adalah protokol resmi Chrome: agent berbicara ke Chrome lewat
  WebSocket, mengirim perintah JSON dan menerima hasil + event.
- **MCP** (mis. `chrome-devtools-mcp`) adalah *server perantara*: agent
  memanggil tool MCP, server itu yang menerjemahkan tool menjadi perintah
  CDP lalu meneruskannya ke Chrome.
- **Tanpa MCP** berarti agent kirim perintah CDP langsung ke Chrome.
  Lebih ringan (tanpa proses server tambahan), kontrol penuh atas sesi,
  tapi koneksi, pencocokan id perintah, dan event loop ditulis sendiri.

```
Agent  --WebSocket-->  Chrome (DevTools Protocol)
Agent  --MCP-->  chrome-devtools-mcp server  --CDP-->  Chrome
```

## 2. Menjalankan Chrome dengan port debugging

Chrome harus dijalankan dengan flag debugging agar membuka endpoint CDP:

```bash
chrome --headless=new --remote-debugging-port=9222 \
  --no-sandbox --disable-dev-shm-usage --disable-gpu \
  --user-data-dir=/tmp/cdp-profile about:blank
```

Penjelasan flag:

- `--headless=new` — mode headless baru (tanpa jendela).
- `--remote-debugging-port=9222` — buka endpoint CDP di port 9222.
- `--no-sandbox --disable-dev-shm-usage --disable-gpu` — wajib di
  server/VM tanpa tampilan (menghindari crash karena sandbox/GPU/shm).
- `--user-data-dir=...` — profil terpisah; tanpa ini, Chrome kedua bisa
  gagal start karena profil sedang dikunci Chrome lain.

Di VM ini, Chromium bawaan Playwright terverifikasi jalan dengan perintah
di atas:

```bash
~/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome \
  --headless=new --remote-debugging-port=9222 \
  --no-sandbox --disable-dev-shm-usage --disable-gpu \
  --user-data-dir=/tmp/cdp-profile about:blank
```

Sesuaikan path `chrome`-nya dengan Chrome/Chromium yang ada di mesinmu.

## 3. Menemukan target lewat HTTP (discovery)

Selama Chrome jalan, endpoint HTTP ini aktif di `http://127.0.0.1:9222`:

| Endpoint | Fungsi |
| --- | --- |
| `GET /json/version` | Info browser + `webSocketDebuggerUrl` level browser |
| `GET /json/list` | Daftar target (tab/halaman) + WebSocket tiap target |
| `PUT /json/new?url=...` | Buka tab baru (atau pakai `Target.createTarget` lewat WebSocket) |

Contoh (terverifikasi):

```bash
curl http://127.0.0.1:9222/json/version
```

```json
{
   "Browser": "Chrome/159.0.8154.6",
   "Protocol-Version": "1.3",
   "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) ... HeadlessChrome/159.0.0.0 ...",
   "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/browser/..."
}
```

```bash
curl http://127.0.0.1:9222/json/list
```

Dari daftar itu, ambil target dengan `"type": "page"` dan pakai
`webSocketDebuggerUrl`-nya. Satu WebSocket = satu target (satu tab).

## 4. Sesi WebSocket: format pesan

Semua perintah berbentuk JSON:

```json
{"id": 1, "method": "Page.enable", "params": {}}
```

- `id` — nomor urut perintah, supaya balasan bisa dicocokkan.
- `method` — `Domain.perintah`, mis. `Runtime.evaluate`.
- `params` — argumen perintah (boleh kosong).

Balasan perintah:

```json
{"id": 1, "result": {"result": {"type": "number", "value": 2}}}
```

Event (datang sendiri, tanpa `id`, mis. console log):

```json
{"method": "Runtime.consoleAPICalled", "params": {"type": "log", "args": [...]}}
```

Jadi client harus bisa membedakan pesan ber-`id` (balasan) dan pesan
ber-`method` (event), sambil menunggu balasan yang dicari.

## 5. Domain dan perintah yang paling kepake

| Domain / perintah | Fungsi |
| --- | --- |
| `Page.enable` | Aktifkan domain Page (wajib sebelum navigasi/screenshot) |
| `Page.navigate` + `{"url": "..."}` | Buka URL di tab itu |
| `Runtime.enable` | Aktifkan domain Runtime (wajib sebelum evaluate/console) |
| `Runtime.evaluate` + `{"expression": "...", "returnByValue": true}` | Jalankan JavaScript, ambil hasilnya |
| `Runtime.consoleAPICalled` (event) | Tangkap `console.log` / `console.error` dari halaman |
| `Log.enable` + `Log.entryAdded` (event) | Tangkap log browser (error JS, dsb.) |
| `Network.enable` + `Network.requestWillBeSent` (event) | Pantau semua request halaman |
| `Page.captureScreenshot` + `{"format": "png"}` | Screenshot tab (hasil base64 PNG) |
| `Target.createTarget` | Buka tab baru dari WebSocket |

## 6. Contoh lengkap Python (terverifikasi)

Instal dulu:

```bash
pip install websocket-client
```

Simpan sebagai `cdp_agent.py`, lalu jalankan selagi Chrome (langkah 2)
masih hidup:

```python
import json, time, urllib.request
import websocket

# 1) Discovery: ambil target page
targets = json.load(urllib.request.urlopen('http://127.0.0.1:9222/json/list', timeout=10))
page = next(t for t in targets if t['type'] == 'page')

# 2) Sambung WebSocket ke tab itu
ws = websocket.create_connection(page['webSocketDebuggerUrl'], timeout=15)
mid = [0]

def send(method, params=None):
    mid[0] += 1
    ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
    return mid[0]

def recv_until(mid_want, timeout=15):
    end = time.time() + timeout
    events = []
    while time.time() < end:
        msg = json.loads(ws.recv())
        if msg.get('id') == mid_want:
            return msg, events
        events.append(msg)
    raise TimeoutError(f'tidak ada balasan untuk id {mid_want}')

# 3) Aktifkan domain yang dipakai
for method in ('Page.enable', 'Runtime.enable', 'Log.enable', 'Network.enable'):
    send(method)
for _ in range(4):
    ws.recv()  # buang 4 balasan enable

# 4) Navigasi (data: URL supaya tidak butuh internet)
nav = send('Page.navigate', {'url': 'data:text/html,<title>CDP Test</title><h1>halo</h1>'})
recv_until(nav)
time.sleep(1)

# 5) Evaluasi JavaScript
ev = send('Runtime.evaluate', {'expression': '1+1', 'returnByValue': True})
resp, _ = recv_until(ev)
print('1+1 =', resp['result']['result']['value'])  # 2

ev = send('Runtime.evaluate', {'expression': 'document.title', 'returnByValue': True})
resp, _ = recv_until(ev)
print('title =', resp['result']['result']['value'])  # CDP Test

# 6) Tangkap console.log
send('Runtime.evaluate', {'expression': "console.log('halo cdp')"})
time.sleep(1)
ws.settimeout(2)
try:
    while True:
        msg = json.loads(ws.recv())
        if msg.get('method') == 'Runtime.consoleAPICalled':
            print('console:', msg['params']['type'],
                  [a.get('value') for a in msg['params']['args']])
            break
except Exception:
    print('tidak ada event console')

# 7) Screenshot (base64 PNG)
ws.settimeout(15)
shot = send('Page.captureScreenshot', {'format': 'png'})
resp, _ = recv_until(shot)
png = resp['result']['data']
print('screenshot base64, panjang:', len(png))
# simpan: open('shot.png', 'wb').write(__import__('base64').b64decode(png))

ws.close()
```

Hasil tes di VM ini (8 Des 2026): `1+1 = 2`, `title = CDP Test`,
event console `log ['halo cdp']` tertangkap, screenshot base64 PNG
terbentuk. Untuk melihat event Network, navigasi ke URL `https://`
asli (contoh di atas pakai `data:` URL jadi tidak ada request network).

## 7. Contoh Node.js (terverifikasi, tanpa dependency)

Node 22+ sudah punya `WebSocket` dan `fetch` bawaan:

```js
// cdp_agent.mjs — node cdp_agent.mjs
const list = await (await fetch('http://127.0.0.1:9222/json/list')).json();
const page = list.find(t => t.type === 'page');
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise(r => ws.onopen = r);

let id = 0;
const send = (method, params = {}) => new Promise(res => {
  const mid = ++id;
  const h = e => {
    const m = JSON.parse(e.data);
    if (m.id === mid) { ws.removeEventListener('message', h); res(m); }
  };
  ws.addEventListener('message', h);
  ws.send(JSON.stringify({ id: mid, method, params }));
});

await send('Runtime.enable');
const r = await send('Runtime.evaluate', { expression: '1+1', returnByValue: true });
console.log('1+1 =', r.result.result.value); // 2
ws.close();
```

Hasil tes di VM ini (Node v24.22.1): `1+1 = 2`, title terbaca.

## 8. Pola integrasi ke agent

Jangan panggil WebSocket mentah dari tiap tool agent. Bungkus sekali
jadi client kecil, lalu tool agent memanggil method client itu:

```python
class CDPClient:
    def __init__(self, port=9222):
        # discovery + connect (seperti langkah 6) + enable domain
        ...

    def navigate(self, url): ...          # Page.navigate
    def evaluate(self, expr): ...         # Runtime.evaluate -> value
    def console_logs(self): ...           # kumpulkan Runtime.consoleAPICalled
    def network_requests(self): ...       # kumpulkan Network.requestWillBeSent
    def screenshot(self, path): ...       # Page.captureScreenshot -> file PNG
```

Tool agent-nya lalu tinggal: `navigate(url)`, `evaluate(js)`,
`console_logs()`, `network_requests()`, `screenshot(path)` — persis
kemampuan yang disediakan `chrome-devtools-mcp`, tapi tanpa server MCP
di tengah. Satu client = satu tab; buka tab baru dengan
`Target.createTarget` kalau agent perlu beberapa halaman sekaligus.

## 9. MCP vs CDP langsung — kapan pakai yang mana

| | MCP (`chrome-devtools-mcp`) | CDP langsung |
| --- | --- | --- |
| Yang ditulis | Panggil tool yang sudah jadi (33 tool) | Client WebSocket sendiri |
| Proses tambahan | Server MCP (Node) + Chrome | Hanya Chrome |
| Kontrol sesi | Lewat tool server | Penuh (id, event, target) |
| Cocok untuk | Cepat pakai, tanpa koding client | Agent custom, embedding, otomasi khusus |

Keduanya mengendalikan Chrome yang sama lewat protokol yang sama —
bedanya hanya ada tidaknya server perantara.

## 10. Troubleshooting

- **Chrome tidak mau start / langsung mati:** pastikan flag
  `--no-sandbox --disable-dev-shm-usage --disable-gpu` dipakai, dan
  `--user-data-dir` menunjuk profil kosong yang belum dipakai.
- **Port 9222 sudah dipakai:** Chrome lama masih hidup — matikan dulu,
  atau ganti port (`--remote-debugging-port=9223` + sesuaikan URL).
- **`/json/list` kosong / tidak ada target page:** Chrome belum sempat
  buka tab — tunggu sebentar, atau buka tab lewat `PUT /json/new?url=...`.
- **WebSocket langsung putus:** pastikan URL WebSocket diambil dari
  `/json/list` yang sama (bukan ditebak), dan Chrome belum dimatikan.
- **Balasan tidak kunjung datang:** cek `id` perintah dengan `id`
  balasan; event (`method` tanpa `id`) harus dilewati, bukan dianggap
  balasan — lihat fungsi `recv_until` di contoh Python.
- **`Runtime.evaluate` mengembalikan `undefined`:** tambahkan
  `"returnByValue": true` supaya nilainya ikut terkirim, bukan hanya
  referensi objek.

## Referensi

- Spesifikasi protokol: https://chromedevtools.github.io/devtools-protocol/
- Repo MCP resmi (ada di katalog bot, kategori Tool):
  https://github.com/ChromeDevTools/chrome-devtools-mcp
