import socket
import threading
import os
import hashlib

import sys

# Tìm thư mục cha (Root Folder) và thêm vào hệ thống tìm kiếm của Python
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from common.protocol_common import *

class HybridFTPServer:
    def __init__(self, host=DEFAULT_HOST, port=TCP_CONTROL_PORT):
        self.host = host
        self.port = port
        self.sessions = {} 

    def start(self):
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_socket.bind((self.host, self.port))
        server_socket.listen(5)
        print(f"[SERVER] TCP Control Channel (Port {self.port}) is Listening...")

        while True:
            client_sock, client_addr = server_socket.accept()
            thread = threading.Thread(target=self.handle_client, args=(client_sock, client_addr))
            thread.start()

    def handle_client(self, client_sock, client_addr):
        # 220 Service ready (Mục 2.3)
        client_sock.sendall(b"220 Welcome to Hybrid FTP Server\r\n")
        logged_in = False
        username = ""

        while True:
            try:
                data = client_sock.recv(1024).decode('utf-8').strip()
                if not data: break
                
                parts = data.split(" ", 1)
                cmd = parts[0].upper()
                arg = parts[1] if len(parts) > 1 else ""

                # ==========================================================
                # TODO [THÀNH VIÊN A]: Code logic xử lý các lệnh theo Mục 2.2
                # ==========================================================
                if cmd == "USER":
                    username = arg
                    client_sock.sendall(b"331 Password required.\r\n")
                elif cmd == "PASS":
                    if username == "admin" and arg == "123456":
                        logged_in = True
                        client_sock.sendall(b"230 Login successful.\r\n")
                    else:
                        client_sock.sendall(b"530 Not logged in.\r\n")
                
                # --- PHẦN QUẢN LÝ THƯ MỤC (Advanced Level) ---
                elif cmd == "PWD":
                    current_path = os.getcwd()
                    client_sock.sendall(f"257 \"{current_path}\" is current directory.\r\n".encode())
                elif cmd == "CWD":
                    # TODO: Xử lý os.chdir(arg)
                    client_sock.sendall(b"200 Directory changed.\r\n")
                elif cmd == "LIST":
                    files = ", ".join(os.listdir("."))
                    client_sock.sendall(f"150 File list: {files}\r\n".encode())
                
                # --- PHẦN THIẾT LẬP KIỂU & PASV (Advanced Level) ---
                elif cmd == "TYPE":
                    client_sock.sendall(b"200 Type set to I (Binary).\r\n")
                elif cmd == "PASV":
                    # Chuẩn format RFC: h1,h2,h3,h4,p1,p2 (Mục 2.2)
                    ip_parts = self.host.replace('.', ',')
                    p1 = UDP_DATA_PORT // 256
                    p2 = UDP_DATA_PORT % 256
                    client_sock.sendall(f"227 Entering Passive Mode ({ip_parts},{p1},{p2}).\r\n".encode())
                
                # --- PHẦN DOWNLOAD / UPLOAD / HASH (UDP RDT) ---
                elif cmd == "RETR":
                    client_sock.sendall(b"150 Opening data connection for RETR.\r\n")
                    self.send_file_udp_rdt(arg, client_addr[0], UDP_DATA_PORT) # Gọi UDP RDT
                    client_sock.sendall(b"226 Transfer complete.\r\n")
                elif cmd == "STOR":
                    client_sock.sendall(b"150 Opening data connection for STOR.\r\n")
                    self.receive_file_udp_rdt(arg) # Gọi UDP RDT
                    client_sock.sendall(b"226 Transfer complete.\r\n")
                elif cmd == "HASH":
                    # TODO: Mở file, tính MD5 và trả về dạng chuỗi
                    client_sock.sendall(b"213 <md5_hash_string_here>\r\n")
                
                elif cmd == "QUIT":
                    client_sock.sendall(b"221 Goodbye.\r\n")
                    break
                else:
                    client_sock.sendall(b"502 Command not implemented.\r\n")
            except Exception as e:
                break
        client_sock.close()

    # ==========================================================
    # TODO [THÀNH VIÊN B]: Code logic RDT Stop-and-Wait
    # ==========================================================
    def send_file_udp_rdt(self, filename, target_ip, target_port):
        # (Giữ nguyên cấu trúc hàm khung UDP Sender lúc nãy)
        pass

    def receive_file_udp_rdt(self, save_filename):
        # (Viết hàm UDP Receiver lắng nghe tại UDP_DATA_PORT)
        pass

if __name__ == "__main__":
    server = HybridFTPServer()
    server.start()
