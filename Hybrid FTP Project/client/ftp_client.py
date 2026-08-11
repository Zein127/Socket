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

    def start_cli(self):
        """Vòng lặp giao diện gõ lệnh (Command Line Interface)"""
        print("\n=== HYBRID FTP CLIENT (TCP CONTROL) ===")
        print("Hãy nhập câu lệnh FTP (VD: USER admin, PASS 123456, NOOP, QUIT)\n")
        
        while True:
            # Bọc trong try...except để nếu Server đột ngột tắt, Client không bị crash
            try:
                # Nhập lệnh từ bàn phím
                user_input = input("FTP> ").strip()
                if not user_input:
                    continue

                parts = user_input.split(" ", 1)
                cmd = parts[0].upper()
                arg = parts[1] if len(parts) > 1 else ""
                
                # --- XỬ LÝ LỆNH ĐẶC BIỆT (Download/Upload truyền file dữ liệu qua UDP RDT) ---
                if cmd == "RETR":
                    """
                    CƠ CHẾ CLIENT DOWNLOAD (RETR):
                    1. Mở 1 Thread chạy ngầm `receive_file_udp_rdt()` để lắng nghe sẵn sàng nhận file qua UDP.
                    2. Gửi lệnh TCP "RETR <filename>" sang Server.
                    3. Đợi nhận phản hồi TCP 150 từ Server ("Opening Data Connection").
                    4. Chờ Thread nhận UDP RDT chạy xong (join).
                    5. Nhận phản hồi TCP 226 cuối cùng từ Server ("Transfer complete").
                    """
                    if not arg:
                        print("[LỖI] Cần chỉ định tên file cần tải: RETR <filename>")
                        continue

                    # 1. Mở Thread nhận UDP ở Client trước khi gửi lệnh sang Server
                    listen_port = self.data_port if self.data_port else UDP_DATA_PORT
                    recv_thread = threading.Thread(target=self.receive_file_udp_rdt, args=(arg, listen_port))
                    recv_thread.start()

                    # 2. Gửi lệnh RETR qua TCP cho Server
                    formatted_cmd = user_input + "\r\n"
                    self.tcp_sock.sendall(formatted_cmd.encode('utf-8'))

                    # 3. Nhận phản hồi TCP mã 150 "Opening Data Connection"
                    resp1 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                    print(f"[SERVER]: {resp1}")

                    if resp1.startswith("150"):
                        # 4. Chờ thread nhận UDP chạy hoàn tất
                        recv_thread.join()
                        # 5. Nhận phản hồi TCP mã 226 "Transfer complete"
                        resp2 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                        print(f"[SERVER]: {resp2}")
                    else:
                        recv_thread.join()

                    local_hash = calculate_file_md5(arg)
                    print(f"[*] Mã MD5 Local : {local_hash}")

                    # 3. Gửi lệnh yêu cầu Server cung cấp mã Hash gốc
                    self.tcp_sock.sendall(f"HASH {arg}\r\n".encode('utf-8'))

                    response = self.tcp_sock.recv(4096).decode('utf-8').strip()

                    if response.startswith("213"):
                        server_hash = response.split(" ")[1]
                        print(f"[*] Mã MD5 Server: {server_hash}")
                        if local_hash == server_hash:
                            print("[*] File đã được xác minh thành công (MD5 khớp).")
                        else:
                            print("[!] Cảnh báo: MD5 không khớp - file có thể bị sửa đổi.")
                    continue

                elif cmd in ["STOR", "APPE"]:
                    """
                    CƠ CHẾ CLIENT UPLOAD / APPEND (STOR / APPE):
                    1. Kiểm tra file local tồn tại.
                    2. Gửi lệnh TCP "STOR <filename>" hoặc "APPE <filename>" sang Server.
                    3. Nhận phản hồi TCP mã 150 từ Server báo sẵn sàng nhận.
                    4. Client gọi `send_file_udp_rdt()` để đẩy các khối dữ liệu qua UDP RDT Stop-and-Wait sang Server.
                    5. Nhận phản hồi TCP mã 226 xác nhận hoàn tất từ Server.
                    """
                    if not arg:
                        print(f"[LỖI] Cần chỉ định tên file: {cmd} <filename>")
                        continue
                    if not os.path.exists(arg):
                        print(f"[LỖI] File '{arg}' không tồn tại ở thư mục client.")
                        continue

                    # 1. Gửi lệnh TCP
                    formatted_cmd = user_input + "\r\n"
                    self.tcp_sock.sendall(formatted_cmd.encode('utf-8'))

                    # 2. Nhận TCP 150
                    resp1 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                    print(f"[SERVER]: {resp1}")

                    if resp1.startswith("150"):
                        # 3. Đẩy dữ liệu qua UDP RDT
                        # Active Mode: PORT chỉ định IP:Port CLIENT lắng nghe (dùng cho RETR)
                        #   → STOR phải gửi tới SERVER IP ở port mặc định
                        # Passive Mode: PASV chỉ định IP:Port SERVER lắng nghe
                        #   → STOR gửi tới data_ip:data_port (IP:Port server)
                        if self.data_connection_mode == "ACTIVE":
                            target_host = self.host
                            target_p = UDP_DATA_PORT
                        else:
                            target_host = self.data_ip if self.data_ip else self.host
                            target_p = self.data_port if self.data_port else UDP_DATA_PORT
                        print(f"[CLIENT UDP] Đang đẩy file '{arg}' tới Server {target_host}:{target_p}...")
                        self.send_file_udp_rdt(arg, target_host, target_p)

                        # 4. Nhận TCP 226
                        resp2 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                        print(f"[SERVER]: {resp2}")

                        # 5. Kiểm tra toàn vẹn file bằng MD5
                        local_hash = calculate_file_md5(arg)
                        print(f"[*] Mã MD5 Local : {local_hash}")

                        # Gửi lệnh HASH qua TCP yêu cầu Server trả về hash file vừa nhận
                        self.tcp_sock.sendall(f"HASH {arg}\r\n".encode('utf-8'))
                        hash_response = self.tcp_sock.recv(4096).decode('utf-8').strip()

                        if hash_response.startswith("213"):
                            server_hash = hash_response.split(" ")[1]
                            print(f"[*] Mã MD5 Server: {server_hash}")
                            if local_hash == server_hash:
                                print("[*] File đã được xác minh thành công (MD5 khớp).")
                            else:
                                print("[!] Cảnh báo: MD5 không khớp - file có thể bị sửa đổi.")
                        else:
                            print(f"[SERVER]: {hash_response}")
                    continue

                elif cmd == "STOU":
                    """
                    CƠ CHẾ CLIENT STORE UNIQUE (STOU):
                    - Gửi lệnh STOU qua TCP sang Server.
                    - Server phản hồi mã 150 kèm theo tên file độc nhất tự sinh.
                    - Client đẩy nội dung file local qua UDP RDT sang Server.
                    """
                    filename = arg if arg else "sample.txt"
                    if not os.path.exists(filename):
                        print(f"[LỖI] File '{filename}' không tồn tại ở local để tải lên bằng STOU.")
                        continue

                    # 1. Gửi lệnh STOU qua TCP
                    formatted_cmd = user_input + "\r\n"
                    self.tcp_sock.sendall(formatted_cmd.encode('utf-8'))

                    # 2. Nhận TCP 150 (chứa tên file ngẫu nhiên Server báo về)
                    resp1 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                    print(f"[SERVER]: {resp1}")

                    if resp1.startswith("150"):
                        # 3. Đẩy dữ liệu file qua UDP RDT
                        target_host = self.data_ip if self.data_ip else self.host
                        target_p = self.data_port if self.data_port else UDP_DATA_PORT
                        print(f"[CLIENT UDP] Đang đẩy file '{filename}' tới Server {target_host}:{target_p}...")
                        self.send_file_udp_rdt(filename, target_host, target_p)

                        # 4. Nhận TCP 226
                        resp2 = self.tcp_sock.recv(4096).decode('utf-8').strip()
                        print(f"[SERVER]: {resp2}")
                    continue
                
                # --- CÁC LỆNH BÌNH THƯỜNG KHÁC (USER, PASS, PASV, PORT, NOOP, QUIT, PWD,...) ---
                formatted_cmd = user_input + "\r\n"
                self.tcp_sock.sendall(formatted_cmd.encode('utf-8'))
                
                response = self.tcp_sock.recv(4096).decode('utf-8').strip()
                if not response:
                    print("[LỖI] Server đã ngắt kết nối đột ngột.")
                    break
                    
                print(f"[SERVER]: {response}")

                # --- BÓC TÁCH IP & CỔNG DỮ LIỆU TỰ ĐỘNG KHI GÕ PASV HOẶC PORT ---
                if cmd == "PASV" and response.startswith("227"):
                    """
                    TỰ ĐỘNG BÓC TÁCH PORT DỮ LIỆU TỪ PASV:
                    Khi Server trả về: 227 Entering Passive Mode (127,0,0,1,39,16)
                    Client tự bóc 127.0.0.1 và tính Port = 39*256 + 16 = 10000 để gửi file UDP sau đó.
                    """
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

                elif cmd == "PORT" and response.startswith("200"):
                    """
                    TỰ ĐỘNG BÓC TÁCH PORT DỮ LIỆU TỪ PORT:
                    Lưu thông tin cổng dữ liệu Active Mode khi người dùng gõ lệnh PORT.
                    """
                    try:
                        port_parts = arg.split(",")
                        if len(port_parts) == 6:
                            self.data_ip = f"{port_parts[0]}.{port_parts[1]}.{port_parts[2]}.{port_parts[3]}"
                            self.data_port = int(port_parts[4]) * 256 + int(port_parts[5])
                            self.data_connection_mode = "ACTIVE"
                            print(f"[CLIENT LOG] Đã lưu thông tin Kênh Active Data Target: {self.data_ip}:{self.data_port}")
                    except Exception as e:
                        print(f"[CLIENT LOG LỖI PARSE PORT] {e}")

                # BƯỚC 5: Nếu người dùng gõ QUIT và Server đã chào tạm biệt (Mã 221), ta thoát vòng lặp
                if cmd == "QUIT":
                    print("Đã ngắt kết nối khỏi Server an toàn.")
                    break

            except Exception as e:
                print(f"[LỖI] Mất kết nối tới Server: {e}")
                break
                
        # BƯỚC 6: Đóng Socket an toàn khi thoát khỏi vòng lặp
        if self.tcp_sock:
            self.tcp_sock.close()

    # ==========================================================
    # KHUNG RDT UDP DÀNH CHO THÀNH VIÊN B (Giống hệt bên Server)
    # ==========================================================
    def receive_file_udp_rdt(self, save_filename, listen_port=UDP_DATA_PORT):
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            udp_sock.bind(("", listen_port))
            rdt_receive(udp_sock, save_filename, role="CLIENT")
        except Exception as e:
            print(f"[LỖI CLIENT UDP RECEIVE] {e}")
        finally:
            udp_sock.close()

    def send_file_udp_rdt(self, filename, target_ip, target_port):
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            rdt_send(udp_sock, filename, (target_ip, target_port), role="CLIENT")
        except Exception as e:
            print(f"[LỖI CLIENT UDP SEND] {e}")
        finally:
            udp_sock.close()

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