import socket
import os
import threading
import sys

# Tìm thư mục cha (Root Folder) và thêm vào hệ thống tìm kiếm của Python
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from common.protocol_common import *

class HybridFTPClient:
    def __init__(self, host=DEFAULT_HOST, port=TCP_CONTROL_PORT):
        self.host = host
        self.port = port
        self.tcp_sock = None
        self.data_ip = host
        self.data_port = UDP_DATA_PORT
        self.data_connection_mode = None  # "ACTIVE" (PORT) hoặc "PASSIVE" (PASV)

        # [FIX-ISSUE-1-3] Biến trạng thái quản lý truyền file và cờ ngắt ABOR ở phái Client
        self.current_transfer_socket = None
        self.current_transfer_abort_event = None
        self.is_transferring = False

        # Socket UDP mà Client sẽ bind vào port được chỉ định bởi lệnh PORT.
        # Socket này phải giữ nguyên trong suốt phiên Active transfer.
        self.active_udp_sock = None

    def reset_data_channel(self):
         self.data_ip = ""
         self.data_port = 0
         self.data_connection_mode = None

    def connect(self):
        """
        CƠ CHẾ TCP CLIENT CONNECT:
        Tạo Socket TCP và thực hiện Bắt tay 3 bước (3-way handshake) tới Server IP:Port
        """
        self.tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_sock.connect((self.host, self.port))
        
        # Nhận câu lời chào "220 Hybrid FTP Server Ready" từ Server gửi qua ngay khi vừa connect
        welcome_msg = self.tcp_sock.recv(1024).decode('utf-8').strip()
        print(f"[SERVER]: {welcome_msg}")

    def refresh_prompt(self):
        # [FIX-CLI-PROMPT] Redraw prompt sau khi worker hoàn tất.
        print("\r\033[2KFTP> ", end="", flush=True)

    def start_cli(self):
        """Vòng lặp giao diện gõ lệnh (Command Line Interface)"""
        print("\n=== HYBRID FTP CLIENT (TCP CONTROL) ===")
        print("Hãy nhập câu lệnh FTP (VD: USER admin, PASS 123456, NOOP, QUIT)\n")
        
        while True:
            try:
                user_input = input("FTP> ").strip()
                if not user_input:
                    continue

                parts = user_input.split(" ", 1)
                cmd = parts[0].upper()
                arg = parts[1] if len(parts) > 1 else ""

                # [FIX-ISSUE-1-3] Theo chuẩn RFC 959: Nếu đang truyền file, CHỈ cho phép gõ ABOR
                if self.is_transferring and cmd != "ABOR":
                    print("[!] File transfer in progress. Please wait or type 'ABOR' to cancel first.")
                    continue

                # [FIX-ISSUE-1-3] Xử lý lệnh ABOR ngắt truyền file
                if cmd == "ABOR":
                    formatted_cmd = user_input + "\r\n"
                    self.tcp_sock.sendall(formatted_cmd.encode('utf-8'))

                    if self.is_transferring and self.current_transfer_abort_event:
                        print("[CLIENT] Đang gửi tín hiệu ngắt ABOR tới Server...")
                        self.current_transfer_abort_event.set()
                        if self.current_transfer_socket:
                            try:
                                self.current_transfer_socket.close()
                            except OSError:
                                pass

                    response = self.tcp_sock.recv(4096).decode('utf-8').strip()
                    print(f"[SERVER]: {response}")
                    continue
                
                # --- XỬ LÝ LỆNH ĐẶC BIỆT (Download/Upload truyền file dữ liệu qua UDP RDT) ---
                if cmd == "RETR":
                    """
                    CƠ CHẾ CLIENT DOWNLOAD (RETR):
                    1. Gửi lệnh RETR qua TCP.
                    2. Nhận TCP 150.
                    3. Chạy receive_file_udp_rdt hỗ trợ ABOR.
                    4. Nhận TCP 226 và đối chiếu MD5 hash.
                    """
                    if not arg:
                        print("[LỖI] Cần chỉ định tên file cần tải: RETR <filename>")
                        continue

                    if self.data_connection_mode not in ["ACTIVE", "PASSIVE"]:
                        print("[LỖI] Chưa thiết lập Data Mode. Hãy dùng PORT hoặc PASV trước RETR.")
                        continue

                    formatted_cmd = user_input + "\r\n"
                    self.tcp_sock.sendall(formatted_cmd.encode('utf-8'))

                    resp1 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                    print(f"[SERVER]: {resp1}")

                    if resp1.startswith("150"):
                        abort_evt = threading.Event()
                        self.current_transfer_abort_event = abort_evt
                        self.is_transferring = True

                        success = [False]
                        def worker():
                            success[0] = self.receive_file_udp_rdt(arg, self.data_ip, self.data_port, abort_event=abort_evt)
                            self.is_transferring = False
                                                   
                            if not abort_evt.is_set():
                                resp2 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                                print(f"[SERVER]: {resp2}")

                                if success[0] and os.path.exists(arg):
                                    local_hash = calculate_file_md5(arg)
                                    print(f"[*] Mã MD5 Local : {local_hash}")

                                    if resp2.startswith("226") and "MD5 " in resp2:
                                        server_hash = resp2.split("MD5 ", 1)[1].strip()
                                        print(f"[*] Mã MD5 Server: {server_hash}")

                                        if local_hash == server_hash:
                                            print("[*] File đã được xác minh thành công (MD5 khớp).")
                                        else:
                                            print("[!] Cảnh báo: MD5 không khớp - file có thể bị sửa đổi.")
                                    else:
                                        print("[!] Server không trả MD5 trong response 226.")
                            else:
                                print("[CLIENT] Tải file bị hủy bởi người dùng (ABORTED).")
                                if os.path.exists(arg):
                                    try:
                                        os.remove(arg)
                                        print(f"[CLIENT] Đã xóa file tải dang dở do ABOR: {arg}")
                                    except Exception:
                                        pass
                            self.refresh_prompt()
                        t = threading.Thread(target=worker, daemon=True)
                        t.start()
                    continue

                elif cmd in ["STOR", "APPE"]:
                    """
                    CƠ CHẾ CLIENT UPLOAD / APPEND (STOR / APPE):
                    1. Gửi lệnh STOR/APPE qua TCP.
                    2. Nhận TCP 150.
                    3. Đẩy file qua send_file_udp_rdt hỗ trợ ABOR.
                    4. Nhận TCP 226 và kiểm tra MD5.
                    """
                    if not arg:
                        print(f"[LỖI] Cần chỉ định tên file: {cmd} <filename>")
                        continue
                    if not os.path.exists(arg):
                        print(f"[LỖI] File '{arg}' không tồn tại ở thư mục client.")
                        continue
                    # [FIX-PHASE-5] Bắt buộc phải chọn data mode trước khi STOR/APPE.
                    # Sau mỗi transfer, _reset_data_channel() đưa mode về None.
                    if self.data_connection_mode not in ["ACTIVE", "PASSIVE"]:
                        print(f"[LỖI] Chưa thiết lập Data Mode. Hãy dùng PORT hoặc PASV trước {cmd}.")
                        continue

                    formatted_cmd = user_input + "\r\n"
                    self.tcp_sock.sendall(formatted_cmd.encode('utf-8'))

                    resp1 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                    print(f"[SERVER]: {resp1}")

                    if resp1.startswith("150"):
                        if self.data_connection_mode == "ACTIVE":
                            # ==========================================================
                            # [PHASE 5 - ACTIVE STOR]
                            # Server vừa bind một UDP port random và trả endpoint trong
                            # response 150, ví dụ:
                            # 150 Opening Data Connection for STOR; Server UDP endpoint 127.0.0.1:54321.
                            #
                            # Client phải lấy port này để gửi RDT tới Server.
                            # KHÔNG dùng UDP_DATA_PORT ở Active Mode.
                            # ==========================================================
                            try:
                                end_point = resp1.split("Server UDP endpoint ", 1)[1].rstrip(".")
                                target_host, target_p = end_point.rsplit(":", 1)
                                target_p = int(target_p)
                            except (IndexError, ValueError):
                                print("[LỖI CLIENT] Không lấy được UDP endpoint của Server từ response 150.")
                                continue
                        else:
                            target_host = self.data_ip if self.data_ip else self.host
                            target_p = self.data_port if self.data_port else UDP_DATA_PORT
                        
                        print(f"[CLIENT UDP] Đang đẩy file '{arg}' tới Server {target_host}:{target_p}...")
                        
                        abort_evt = threading.Event()
                        self.current_transfer_abort_event = abort_evt
                        self.is_transferring = True

                        success = [False]
                        def worker():
                            success[0] = self.send_file_udp_rdt(arg, target_host, target_p, abort_event=abort_evt)
                            self.is_transferring = False

                            if not abort_evt.is_set():
                                resp2 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                                print(f"[SERVER]: {resp2}")

                                if success[0]:

                                    if resp2.startswith("226") and "MD5 " in resp2:
                                        server_hash = resp2.split("MD5 ", 1)[1].strip()
                                        print(f"[*] Mã MD5 Server: {server_hash}")

                                        if cmd == "STOR":
                                            # STOR: Local và Server phải giống hoàn toàn.
                                            local_hash = calculate_file_md5(arg)
                                            print(f"[*] Mã MD5 Local : {local_hash}")

                                            if local_hash == server_hash:
                                                print("[*] File đã được xác minh thành công (MD5 khớp).")
                                            else:
                                                print("[!] Cảnh báo: MD5 không khớp - file có thể bị sửa đổi.")

                                        elif cmd == "APPE":
                                            # APPE: Server = file cũ + file local.
                                            # Không thể so MD5 local với MD5 server.
                                            print("[*] APPE hoàn tất.")
                                            print("[*] MD5 Server sau khi append:", server_hash)
                                            print("[*] Không so sánh với MD5 Local vì APPE đã nối dữ liệu.")
                                    else:
                                        print("[!] Server không trả MD5 trong response 226.")
                            else:
                                print("[CLIENT] Tải lên file bị hủy bởi người dùng (ABORTED).")
                            self.refresh_prompt()
                        t = threading.Thread(target=worker)
                        t.start()
                    continue

                elif cmd == "STOU":
                    """
                    CƠ CHẾ CLIENT STORE UNIQUE (STOU):
                    - Đẩy file local qua UDP RDT sang Server.
                    """
                    filename = arg if arg else "sample.txt"
                    if not os.path.exists(filename):
                        print(f"[LỖI] File '{filename}' không tồn tại ở local để tải lên bằng STOU.")
                        continue

                    if self.data_connection_mode not in ["ACTIVE", "PASSIVE"]:
                        print("[LỖI] Chưa thiết lập Data Mode. Hãy dùng PORT hoặc PASV trước STOU.")
                        continue

                    formatted_cmd = user_input + "\r\n"
                    self.tcp_sock.sendall(formatted_cmd.encode('utf-8'))

                    resp1 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                    print(f"[SERVER]: {resp1}")

                    if resp1.startswith("150"):
                        if self.data_connection_mode == "ACTIVE":
                            try:
                                end_point = resp1.split("Server UDP endpoint ", 1)[1].rstrip(".")
                                target_host, target_p = end_point.rsplit(":", 1)
                                target_p = int(target_p)
                            except (IndexError, ValueError):
                                print("[LỖI CLIENT] Không lấy được UDP endpoint của Server từ response 150.")
                                continue
                        else:
                            target_host = self.data_ip if self.data_ip else self.host
                            target_p = self.data_port if self.data_port else UDP_DATA_PORT
                        print(f"[CLIENT UDP] Đang đẩy file '{filename}' tới Server {target_host}:{target_p}...")
                        
                        abort_evt = threading.Event()
                        self.current_transfer_abort_event = abort_evt
                        self.is_transferring = True

                        success = [False]
                        def worker():
                            success[0] = self.send_file_udp_rdt(filename, target_host, target_p, abort_event=abort_evt)
                            self.is_transferring = False

                            if not abort_evt.is_set():
                                resp2 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                                print(f"[SERVER]: {resp2}")

                                if success[0]:
                                    # ==========================================================
                                    # [PHASE 4 - FIX HASH]
                                    # Server đã gắn MD5 vào response 226.
                                    # Không cần gửi HASH lần thứ hai.
                                    # ==========================================================
                                    if resp2.startswith("226") and "MD5 " in resp2:
                                        server_hash = resp2.split("MD5 ", 1)[1].strip()
                                        print(f"[*] Mã MD5 Server: {server_hash}")

                                        local_hash = calculate_file_md5(filename)
                                        print(f"[*] Mã MD5 Local : {local_hash}")

                                        if local_hash == server_hash:
                                            print("[*] File STOU đã được xác minh thành công (MD5 khớp).")
                                        else:
                                            print("[!] Cảnh báo: MD5 không khớp - file có thể bị sửa đổi.")

                                    else:
                                        print("[!] Server không trả MD5 trong response 226.")
                            else:
                                print("[CLIENT] Tải lên file bị hủy bởi người dùng (ABORTED).")
                            self.refresh_prompt()
                        t = threading.Thread(target=worker)
                        t.start()

                    continue

                elif cmd == "PORT":
                    # ==========================================================
                    # [PHASE 5 - ACTIVE MODE]
                    # PORT <h1,h2,h3,h4,p1,p2>
                    #
                    # Flow:
                    # 1. Parse IP + port do USER nhập.
                    # 2. Client bind UDP socket vào đúng IP:PORT đó.
                    # 3. Bind thành công mới gửi PORT qua TCP cho Server (CHỈ GỬI 1 LẦN).
                    # 4. Server trả 200 -> Active Mode sẵn sàng.
                    # ==========================================================
                    try:
                        port_parts = arg.split(",")

                        if len(port_parts) != 6:
                            print("[CLIENT LOG] Syntax: PORT <h1,h2,h3,h4,p1,p2>")
                            continue

                        # --------------------------------------------------
                        # [PHASE 5] Parse IP
                        # --------------------------------------------------
                        ip_parts = [int(x) for x in port_parts[:4]]

                        if any(x < 0 or x > 255 for x in ip_parts):
                            raise ValueError("IP không hợp lệ.")

                        client_ip = ".".join(map(str, ip_parts))

                        # --------------------------------------------------
                        # [PHASE 5] Parse p1,p2 -> UDP port
                        #
                        # port = p1 * 256 + p2
                        # --------------------------------------------------
                        p1 = int(port_parts[4])
                        p2 = int(port_parts[5])

                        if not (0 <= p1 <= 255 and 0 <= p2 <= 255):
                            raise ValueError("p1 và p2 phải nằm trong khoảng 0-255.")

                        client_port = p1 * 256 + p2

                        if client_port <= 0 or client_port > 65535:
                            raise ValueError("UDP port không hợp lệ.")

                        # --------------------------------------------------
                        # [PHASE 5] Đóng socket Active cũ nếu có
                        # --------------------------------------------------
                        if self.active_udp_sock is not None:
                            try:
                                self.active_udp_sock.close()
                            except OSError:
                                pass

                            self.active_udp_sock = None

                        # --------------------------------------------------
                        # [PHASE 5 - QUAN TRỌNG]
                        # Client bind socket TRƯỚC khi báo PORT cho Server.
                        # --------------------------------------------------
                        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                        udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                        udp_sock.bind((client_ip, client_port))

                        # Chỉ lưu socket sau khi bind thành công
                        self.active_udp_sock = udp_sock

                        print(f"[CLIENT LOG] Active UDP socket đã bind tại {client_ip}:{client_port}")

                        # --------------------------------------------------
                        # [PHASE 5]
                        # Gửi đúng PORT mà user đã nhập cho Server (DUY NHẤT 1 LẦN).
                        # --------------------------------------------------
                        formatted_cmd = user_input + "\r\n"
                        self.tcp_sock.sendall(formatted_cmd.encode("utf-8"))

                        response = self.tcp_sock.recv(4096).decode("utf-8").strip()
                        print(f"[SERVER]: {response}")

                        if response.startswith("200"):
                            # Server đã chấp nhận endpoint Active
                            self.data_ip = client_ip
                            self.data_port = client_port
                            self.data_connection_mode = "ACTIVE"

                            print(f"[CLIENT LOG] Active Mode: {client_ip}:{client_port}")

                        else:
                            # Server không chấp nhận PORT -> hủy socket vừa bind
                            try:
                                self.active_udp_sock.close()
                            except OSError:
                                pass

                            self.active_udp_sock = None
                            self.reset_data_channel()

                    except ValueError as e:
                        print(f"[CLIENT LOG LỖI PORT] {e}")

                        if self.active_udp_sock is not None:
                            try:
                                self.active_udp_sock.close()
                            except OSError:
                                pass

                        self.active_udp_sock = None
                        self.reset_data_channel()

                    except OSError as e:
                        print(f"[CLIENT LOG LỖI BIND UDP] {e}")

                        if self.active_udp_sock is not None:
                            try:
                                self.active_udp_sock.close()
                            except OSError:
                                pass

                        self.active_udp_sock = None
                        self.reset_data_channel()

                    continue

                # --- CÁC LỆNH BÌNH THƯỜNG KHÁC (USER, PASS, PASV, NOOP, QUIT, PWD,...) ---
                formatted_cmd = user_input + "\r\n"
                self.tcp_sock.sendall(formatted_cmd.encode('utf-8'))
                
                response = self.tcp_sock.recv(4096).decode('utf-8').strip()
                if not response:
                    print("[LỖI] Server đã ngắt kết nối đột ngột.")
                    break
                    
                print(f"[SERVER]: {response}")
                # --- BÓC TÁCH IP & CỔNG DỮ LIỆU TỰ ĐỘNG KHI GÕ PASV ---
                if cmd == "PASV" and response.startswith("227"):
                    try:
                        pasv_str = response[response.find("(")+1 : response.find(")")]
                        pasv_parts = pasv_str.split(",")
                        if len(pasv_parts) == 6:
                            self.data_ip = f"{pasv_parts[0]}.{pasv_parts[1]}.{pasv_parts[2]}.{pasv_parts[3]}"
                            self.data_port = int(pasv_parts[4]) * 256 + int(pasv_parts[5])
                            self.data_connection_mode = "PASSIVE"
                            print(f"[CLIENT LOG] Đã lưu thông tin Kênh Passive Data Target: {self.data_ip}:{self.data_port}")
                    except Exception as e:
                        print(f"[CLIENT LOG LỖI PARSE PASV] {e}")
                    continue

                if cmd == "QUIT":
                    print("Đã ngắt kết nối khỏi Server an toàn.")
                    break

            except Exception as e:
                print(f"[LỖI] Mất kết nối tới Server: {e}")
                break
                
        if self.tcp_sock:
            self.tcp_sock.close()

    # ==========================================================
    # KHUNG RDT UDP DÀNH CHO CLIENT (Hỗ trợ cờ ngắt abort_event)
    # ==========================================================
    def receive_file_udp_rdt(self, save_filename, server_ip, server_port, abort_event=None):
        # ==========================================================
        # [PHASE 5 - ACTIVE/PASSIVE]
        # RETR:
        # - ACTIVE: dùng chính socket đã bind bởi PORT
        # - PASSIVE: tạo socket random như cơ chế hiện tại
        # ==========================================================
        if self.data_connection_mode == "ACTIVE":
            udp_sock = self.active_udp_sock

            if udp_sock is None:
                print("[LỖI CLIENT UDP RECEIVE] Active UDP socket chưa được bind.")
                return False

            self.current_transfer_socket = udp_sock

            try:
                print(f"[CLIENT UDP] RETR Active đang nhận tại {self.host}:{self.data_port}")
                return rdt_receive(udp_sock, save_filename, role="CLIENT", abort_event=abort_event)
            except Exception as e:
                print(f"[LỖI CLIENT UDP RECEIVE - ACTIVE] {e}")
                return False
            finally:
                self.current_transfer_socket = None

        else:
            # ======================================================
            # [GIỮ NGUYÊN PASSIVE MODE]
            # Client tự bind một UDP port random để nhận RETR.
            # Không đụng vào active_udp_sock.
            # ======================================================
            udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.current_transfer_socket = udp_sock

            try:
                udp_sock.bind(("", 0))
                client_port = udp_sock.getsockname()[1]
                print(f"[CLIENT UDP] RETR Passive đang nhận tại {self.host}:{client_port}")

                udp_sock.sendto(b"RDT-RETR-HELLO", (server_ip, server_port))

                return rdt_receive(udp_sock, save_filename, role="CLIENT", abort_event=abort_event)

            except Exception as e:
                print(f"[LỖI CLIENT UDP RECEIVE - PASSIVE] {e}")
                return False

            finally:
                try:
                    udp_sock.close()
                except OSError:
                    pass

                self.current_transfer_socket = None

    def send_file_udp_rdt(self, filename, target_ip, target_port, abort_event=None):
        # ==========================================================
        # [PHASE 5 - ACTIVE/PASSIVE]
        # Upload:
        # - ACTIVE: dùng socket đã bind bởi PORT
        # - PASSIVE: tạo UDP socket riêng như trước
        # ==========================================================
        if self.data_connection_mode == "ACTIVE":
            udp_sock = self.active_udp_sock

            if udp_sock is None:
                print("[LỖI CLIENT UDP SEND] Active UDP socket chưa được bind.")
                return False

            self.current_transfer_socket = udp_sock

            try:
                print(f"[CLIENT UDP] Active đang gửi từ {self.host}:{self.data_port} tới {target_ip}:{target_port}")
                return rdt_send(udp_sock, filename, (target_ip, target_port), role="CLIENT", abort_event=abort_event)

            except Exception as e:
                print(f"[LỖI CLIENT UDP SEND - ACTIVE] {e}")
                return False

            finally:
                self.current_transfer_socket = None

        else:
            # ======================================================
            # [GIỮ NGUYÊN PASSIVE MODE]
            # Client tạo UDP socket riêng để gửi tới UDP port Server.
            # ======================================================
            udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.current_transfer_socket = udp_sock

            try:
                return rdt_send(udp_sock, filename, (target_ip, target_port), role="CLIENT", abort_event=abort_event)

            except Exception as e:
                print(f"[LỖI CLIENT UDP SEND - PASSIVE] {e}")
                return False

            finally:
                try:
                    udp_sock.close()
                except OSError:
                    pass

                self.current_transfer_socket = None

if __name__ == "__main__":
    # Tự động chuyển thư mục làm việc của Client về client_storage
    storage_dir = os.path.join(os.path.dirname(__file__), "client_storage")
    if os.path.exists(storage_dir):
        os.chdir(storage_dir)
        print(f"[CLIENT LOG] Đã thiết lập thư mục làm việc về: {os.getcwd()}")

    server_ip = input(f"Nhập IP Server (Nhấn Enter để kết nối mặc định {DEFAULT_HOST}): ").strip()
    if not server_ip:
        server_ip = DEFAULT_HOST

    client = HybridFTPClient(host=server_ip)
    client.connect()
    # Bật giao diện cho phép người dùng gõ lệnh
    client.start_cli()