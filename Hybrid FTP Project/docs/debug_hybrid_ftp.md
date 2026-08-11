# Debug & Fix — Hybrid FTP Project (TCP Control + UDP Data)

> **Ngày:** 10/08/2026  
> **Dự án:** Hybrid FTP Project  
> **Đường dẫn:** `C:\Users\tatth\Network\SocketProject\Socket\Hybrid FTP Project\`

---

## Mục lục

1. [Tổng quan các lỗi](#1-tổng-quan-các-lỗi)
2. [Lỗi 1 — Client bind sai IP khi RETR (PASV Mode)](#2-lỗi-1--client-bind-sai-ip-khi-retr-pasv-mode)
3. [Lỗi 2 — Server crash sau STOR do code MD5 sai](#3-lỗi-2--server-crash-sau-stor-do-code-md5-sai)
4. [Lỗi 3 — Client gửi lệnh MD5 nhưng Server chỉ xử lý HASH](#4-lỗi-3--client-gửi-lệnh-md5-nhưng-server-chỉ-xử-lý-hash)
5. [Lỗi 4 — STOR thiếu MD5 verification](#5-lỗi-4--stor-thiếu-md5-verification)
6. [Lỗi 5 — Active Mode + STOR gửi sai địa chỉ](#6-lỗi-5--active-mode--stor-gửi-sai-địa-chỉ)
7. [Giải thích cơ chế PASV vs PORT](#7-giải-thích-cơ-chế-pasv-vs-port)

---

## 1. Tổng quan các lỗi

| # | File | Lỗi | Mã lỗi Windows |
|---|------|------|-----------------|
| 1 | `client/ftp_client.py` dòng 230 | Client bind UDP vào IP Server thay vì IP local | `WinError 10049` |
| 2 | `server/ftp_server.py` dòng 467-479 | Code MD5 gọi `self.tcp_socket` không tồn tại → crash → mất kết nối | Exception → disconnect |
| 3 | `client/ftp_client.py` dòng 87 | Client gửi lệnh `MD5` nhưng Server chỉ handle `HASH` | Không nhận response đúng |
| 4 | `client/ftp_client.py` dòng 134 | STOR/APPE không có bước kiểm tra MD5 sau upload | Thiếu tính năng |
| 5 | `client/ftp_client.py` + `server/ftp_server.py` | Active Mode (PORT) + STOR: Client gửi UDP tới chính mình | `WinError 10054` |

---

## 2. Lỗi 1 — Client bind sai IP khi RETR (PASV Mode)

### Hiện tượng

```
FTP> PASV
[SERVER]: 227 Entering Passive Mode (10,120,5,145,190,174).
[CLIENT LOG] Đã lưu thông tin Kênh Passive Data Target: 10.120.5.145:48814
FTP> RETR test_upload.txt
[LỖI CLIENT UDP RECEIVE] [WinError 10049] The requested address is not valid in its context
```

### Nguyên nhân

Trong hàm `receive_file_udp_rdt()` (file `client/ftp_client.py`):

```python
# Code cũ (SAI):
udp_sock.bind((self.host, listen_port))
#              ↑ self.host = "10.120.5.145" (IP của SERVER)
```

`self.host` là IP Server (do client khởi tạo khi connect). Client cố bind UDP socket vào IP không thuộc máy mình → Windows trả `WinError 10049`.

### Cách fix

```diff
# client/ftp_client.py — hàm receive_file_udp_rdt(), dòng 230
- udp_sock.bind((self.host, listen_port))
+ udp_sock.bind(("", listen_port))
```

`""` tương đương `0.0.0.0` — bind trên tất cả network interface của chính máy Client.

---

## 3. Lỗi 2 — Server crash sau STOR do code MD5 sai

### Hiện tượng

```
[RDT SENDER] Hoàn tất truyền file tin cậy qua UDP!
[SERVER]: 226 Transfer complete.
FTP> HASH test_Client.jpg
[LỖI] Server đã ngắt kết nối đột ngột.
```

Server mất kết nối ngay sau khi STOR hoàn tất, mọi lệnh sau đều thất bại.

### Nguyên nhân

Sau khối `if/else` của STOR trong `server/ftp_server.py`, có đoạn code MD5 **nằm ngoài khối `else`** → luôn chạy bất kể điều kiện:

```python
# Code cũ (SAI) — server/ftp_server.py dòng 467-479:
                    else:
                        client_sock.sendall(b"226 Transfer complete.\r\n")

                    # ⚠️ Đoạn này nằm NGOÀI if/else → luôn chạy
                    local_hash = calculate_file_md5(arg)
                    self.tcp_socket.sendto(local_hash.encode(), (self.udp_ip, self.udp_port))  # CRASH!
                    response = self.tcp_socket.recv(1024).decode()
                    # ...
```

- `self.tcp_socket` — **không tồn tại** trong class `HybridFTPServer`
- `self.udp_ip`, `self.udp_port` — cũng **không tồn tại**
- → Gây `AttributeError` → exception handler đóng kết nối client

### Cách fix

**Xóa toàn bộ đoạn code MD5 sai (dòng 467-479)**. Việc kiểm tra MD5 phải do Client chủ động gửi lệnh `HASH` qua TCP.

```diff
# server/ftp_server.py — sau STOR handler
                        client_sock.sendall(b"226 Transfer complete.\r\n")

-                    local_hash = calculate_file_md5(arg)
-                    print(f"[*] Mã MD5 Local : {local_hash}")
-
-                    self.tcp_socket.sendto(local_hash.encode(), (self.udp_ip, self.udp_port))
-                    response = self.tcp_socket.recv(1024).decode()
-
-                    if response.startswith("213"):
-                        server_hash = response.split(" ")[1]
-                        print(f"[*] Mã MD5 Server: {server_hash}")
-                        if local_hash == server_hash:
-                            print("[*] File đã được xác minh thành công (MD5 khớp).")
-                        else:
-                            print("[!] Cảnh báo: MD5 không khớp - file có thể bị sửa đổi.")
```

---

## 4. Lỗi 3 — Client gửi lệnh MD5 nhưng Server chỉ xử lý HASH

### Nguyên nhân

Trong phần RETR của client, sau khi download xong, client gửi lệnh `MD5`:

```python
# Code cũ (SAI) — client/ftp_client.py dòng 87:
self.tcp_sock.sendall(f"MD5 {arg}\r\n".encode('utf-8'))
```

Nhưng server chỉ có handler cho lệnh `HASH` (dòng 559), không có handler cho `MD5`.

### Cách fix

```diff
# client/ftp_client.py — phần RETR, dòng 87
- self.tcp_sock.sendall(f"MD5 {arg}\r\n".encode('utf-8'))
+ self.tcp_sock.sendall(f"HASH {arg}\r\n".encode('utf-8'))
```

---

## 5. Lỗi 4 — STOR thiếu MD5 verification

### Nguyên nhân

Phần RETR đã có auto MD5 check (client tính hash local → gửi `HASH` → so sánh), nhưng phần STOR/APPE hoàn toàn **thiếu** bước này.

### Cách fix

Thêm đoạn MD5 verification vào client sau khi STOR/APPE nhận `226 Transfer complete`:

```diff
# client/ftp_client.py — sau khi STOR nhận TCP 226
                        resp2 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                        print(f"[SERVER]: {resp2}")

+                        # 5. Kiểm tra toàn vẹn file bằng MD5
+                        local_hash = calculate_file_md5(arg)
+                        print(f"[*] Mã MD5 Local : {local_hash}")
+
+                        # Gửi lệnh HASH qua TCP yêu cầu Server trả về hash file vừa nhận
+                        self.tcp_sock.sendall(f"HASH {arg}\r\n".encode('utf-8'))
+                        hash_response = self.tcp_sock.recv(4096).decode('utf-8').strip()
+
+                        if hash_response.startswith("213"):
+                            server_hash = hash_response.split(" ")[1]
+                            print(f"[*] Mã MD5 Server: {server_hash}")
+                            if local_hash == server_hash:
+                                print("[*] File đã được xác minh thành công (MD5 khớp).")
+                            else:
+                                print("[!] Cảnh báo: MD5 không khớp - file có thể bị sửa đổi.")
+                        else:
+                            print(f"[SERVER]: {hash_response}")
                    continue
```

---

## 6. Lỗi 5 — Active Mode + STOR gửi sai địa chỉ

### Hiện tượng

```
FTP> PORT 10,120,9,228,228,37
[SERVER]: 200 PORT command successful.
[CLIENT LOG] Đã lưu thông tin Kênh Active Data Target: 10.120.9.228:58405
FTP> STOR test_Client.jpg
[SERVER]: 150 Opening Data Connection for STOR.
[CLIENT UDP] Đang đẩy file 'test_Client.jpg' tới Server 10.120.9.228:58405...
[LỖI CLIENT UDP SEND] [WinError 10054] An existing connection was forcibly closed by the remote host
```

### Nguyên nhân

Lệnh `PORT` khai báo IP:Port **của Client** (cho Server biết Client lắng nghe ở đâu khi RETR). Nhưng code cũ dùng chung `data_ip` và `data_port` cho cả RETR lẫn STOR:

**Client (SAI):**
```python
# data_ip = "10.120.9.228" (IP CLIENT), data_port = 58405 (Port CLIENT)
target_host = self.data_ip   # → gửi tới IP CLIENT = chính mình!
target_p = self.data_port     # → port CLIENT
```

**Server (SAI):**
```python
listen_p = data_port  # = 58405 (port CLIENT) → Server bind port của Client
```

→ Client gửi UDP tới **chính mình**, Server bind **port của Client** → cả hai đều sai.

### Cách fix

**Thêm `data_connection_mode` vào Client** để phân biệt Active/Passive:

```diff
# client/ftp_client.py — __init__
  self.data_ip = host
  self.data_port = UDP_DATA_PORT
+ self.data_connection_mode = None  # "ACTIVE" (PORT) hoặc "PASSIVE" (PASV)
```

**Client — STOR/APPE xử lý theo mode:**

```diff
# client/ftp_client.py — STOR handler
                    if resp1.startswith("150"):
-                        target_host = self.data_ip if self.data_ip else self.host
-                        target_p = self.data_port if self.data_port else UDP_DATA_PORT
+                        if self.data_connection_mode == "ACTIVE":
+                            target_host = self.host        # IP Server
+                            target_p = UDP_DATA_PORT       # Port mặc định (9000)
+                        else:
+                            target_host = self.data_ip     # IP Server (từ PASV)
+                            target_p = self.data_port      # Port Server (từ PASV)
```

**Client — Set mode khi parse PASV/PORT:**

```diff
# Khi PASV:
  self.data_ip = ...
  self.data_port = ...
+ self.data_connection_mode = "PASSIVE"

# Khi PORT:
  self.data_ip = ...
  self.data_port = ...
+ self.data_connection_mode = "ACTIVE"
```

**Server — STOR/STOU/APPE dùng port mặc định khi Active Mode:**

```diff
# server/ftp_server.py — STOR handler
-                        listen_p = data_port if data_port else UDP_DATA_PORT
+                        if data_connection_mode == "ACTIVE":
+                            listen_p = UDP_DATA_PORT
+                        else:
+                            listen_p = data_port if data_port else UDP_DATA_PORT
```

> Áp dụng tương tự cho cả **STOU** và **APPE** trên server.

---

## 7. Giải thích cơ chế PASV vs PORT

### PORT vs PASV — Chỉ định địa chỉ cho ai?

| Lệnh | Ai chỉ định? | IP:Port là **của ai**? |
|-------|---------------|------------------------|
| `PORT 10,120,9,228,228,37` | **Client** tự khai báo | IP:Port **của Client** (10.120.9.228:58405) |
| `PASV` → `227 (10,120,5,145,190,174)` | **Server** tự khai báo | IP:Port **của Server** (10.120.5.145:48814) |

### PASV (Passive Mode) — Server mở port

Khi gõ `PASV`, Server tự mở port random (VD: `48814`) và nói cho Client biết. Cả hai bên đều dùng chung port này:

```
PASV → Server mở port 48814

RETR (download):
  Server gửi UDP ──→ Client IP:48814
  Client bind("", 48814) lắng nghe nhận

STOR (upload):
  Client gửi UDP ──→ Server IP:48814
  Server bind("0.0.0.0", 48814) lắng nghe nhận
```

PASV đơn giản: **cùng 1 port**, chỉ đổi chiều gửi/nhận.

### PORT (Active Mode) — Client mở port

Khi gõ `PORT`, Client khai báo IP:Port **của chính mình** (VD: `10.120.9.228:58405`). Port này chỉ dùng để **Client lắng nghe nhận data**:

```
PORT 10,120,9,228,228,37 → Client ở 10.120.9.228:58405

RETR (download):
  Server gửi UDP ──→ Client 10.120.9.228:58405  ← dùng PORT info
  Client bind("", 58405) lắng nghe nhận           ✅

STOR (upload):
  Client gửi UDP ──→ Server 10.120.5.145:9000    ← dùng IP server + port mặc định
  Server bind("0.0.0.0", 9000) lắng nghe nhận     ✅
```

### Bảng tổng hợp

| | **RETR** (Download) | **STOR** (Upload) |
|---|---|---|
| **Active (PORT)** | Server gửi UDP → Client IP:Port (từ PORT) | Client gửi UDP → Server IP:Port mặc định (9000) |
| **Passive (PASV)** | Server gửi UDP → Client, cùng port PASV | Client gửi UDP → Server IP:Port (từ PASV) |

### Sơ đồ tổng quan

```
        PORT (Active)                    PASV (Passive)
    ┌──────────────────┐            ┌──────────────────┐
    │ PORT chỉ định     │            │ PASV chỉ định     │
    │ CLIENT IP:Port    │            │ SERVER IP:Port    │
    └──────────────────┘            └──────────────────┘

RETR:  Server ───UDP───→ Client     Server ───UDP───→ Client
       gửi tới PORT IP:Port         gửi từ PASV port

STOR:  Client ───UDP───→ Server     Client ───UDP───→ Server
       gửi tới Server:9000          gửi tới PASV IP:Port
       (port mặc định)
```

---

## Danh sách file đã sửa

| File | Thay đổi |
|------|----------|
| [`client/ftp_client.py`](file:///c:/Users/tatth/Network/SocketProject/Socket/Hybrid%20FTP%20Project/client/ftp_client.py) | Fix bind IP, thêm `data_connection_mode`, fix STOR target, đổi MD5→HASH, thêm MD5 check cho STOR |
| [`server/ftp_server.py`](file:///c:/Users/tatth/Network/SocketProject/Socket/Hybrid%20FTP%20Project/server/ftp_server.py) | Xóa code MD5 crash, fix STOR/STOU/APPE listen port cho Active Mode |
