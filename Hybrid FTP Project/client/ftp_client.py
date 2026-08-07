import socket
import os
import threading
import sys
import common.rdt_protocol

# Tìm thư mục cha (Root Folder) và thêm vào hệ thống tìm kiếm của Python
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from common.rdt_protocol import *

class HybridFTPClient:
    def __init__(self, host=DEFAULT_HOST, port=TCP_CONTROL_PORT):
        self.host = host
        self.port = port
        self.tcp_sock = None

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
                
                # --- XỬ LÝ LỆNH ĐẶC BIỆT (Download/Upload cần kích hoạt UDP) ---
                if cmd == "RETR":
                    filename = parts[1] if len(parts) > 1 else ""
                    # TODO: 
                    # 1. Tạo 1 thread gọi hàm self.receive_file_udp_rdt(filename) để nó lắng nghe ngầm
                    # 2. Mới bắt đầu gửi lệnh RETR filename qua TCP cho server
                    # 3. Chờ thread nhận UDP chạy xong
                    pass
                
                elif cmd == "STOR":
                    filename = parts[1] if len(parts) > 1 else ""
                    # TODO:
                    # 1. Gửi lệnh STOR filename qua TCP cho server
                    # 2. Gọi hàm self.send_file_udp_rdt(filename, Server_IP, UDP_DATA_PORT) để đẩy file đi
                    pass
                
                # --- CÁC LỆNH BÌNH THƯỜNG KHÁC (USER, PASS, NOOP, QUIT, PWD,...) ---
                # BƯỚC 1: Đóng gói lệnh bằng cách cộng thêm "\r\n" theo chuẩn RFC 959 và chuyển thành Byte
                formatted_cmd = user_input + "\r\n"
                self.tcp_sock.sendall(formatted_cmd.encode('utf-8'))
                
                # BƯỚC 2: Dừng chờ nhận phản hồi từ Server (Tối đa 4096 bytes)
                response = self.tcp_sock.recv(4096).decode('utf-8').strip()
                
                # Bắt lỗi: Nếu response rỗng nghĩa là Server đã ngắt kết nối Socket
                if not response:
                    print("[LỖI] Server đã ngắt kết nối đột ngột.")
                    break
                    
                # BƯỚC 3: In phản hồi mã 3 chữ số của Server ra màn hình
                print(f"[SERVER]: {response}")

                # BƯỚC 4: Nếu người dùng gõ QUIT và Server đã chào tạm biệt (Mã 221), ta thoát vòng lặp
                if cmd == "QUIT":
                    print("Đã ngắt kết nối khỏi Server an toàn.")
                    break

            except Exception as e:
                print(f"[LỖI] Mất kết nối tới Server: {e}")
                break
                
        # BƯỚC 5: Đóng Socket an toàn khi thoát khỏi vòng lặp
        if self.tcp_sock:
            self.tcp_sock.close()

    # ==========================================================
    # KHUNG RDT UDP DÀNH CHO THÀNH VIÊN B (Giống hệt bên Server)
    # ==========================================================
    def receive_file_udp_rdt(self, save_filename):
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # TODO: Viết thuật toán nhận file Stop-and-wait (Lắng nghe tại UDP_DATA_PORT)
        # Các bước hoàn toàn tương tự hàm receive_file_udp_rdt của Server.
        udp_sock.bind((self.host, UDP_DATA_PORT))

        common.rdt_protocol.rdt_receive(udp_sock, save_filename)
        udp_sock.close()

    def send_file_udp_rdt(self, filename, target_ip, target_port):
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # TODO: Viết thuật toán gửi file Stop-and-wait (Gửi tới target_ip, target_port)
        # Các bước hoàn toàn tương tự hàm send_file_udp_rdt của Server.
        udp_sock.bind((self.host, UDP_DATA_PORT))

        common.rdt_protocol.rdt_send(udp_sock, filename, (target_ip, target_port))

        udp_sock.close()

if __name__ == "__main__":
    # Cho phép người dùng nhập IP Server, 
    # nếu ấn Enter sẽ lấy mặc định trong protocol_common
    #KHI NÀO TEST TRÊN 2 MÁY CÙNG MẠNG THÌ MỞ CÁI NÀY RA
    #server_ip = input(
    #    f"Nhập IP Server (Nhấn Enter để dùng mặc định {DEFAULT_HOST}): "
    #).strip()
    #if not server_ip:
    #    server_ip = DEFAULT_HOST
    #client = HybridFTPClient(host=server_ip)

    client = HybridFTPClient()
    client.connect()
    # Bật giao diện cho phép người dùng gõ lệnh
    client.start_cli()