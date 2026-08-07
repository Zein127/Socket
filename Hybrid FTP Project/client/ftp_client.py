import socket
import os
import threading
import sys
import UDPHeader.rdt_protocol
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from common.protocol_common import *

class HybridFTPClient:
    def __init__(self, host=DEFAULT_HOST, port=TCP_CONTROL_PORT):
        self.host = host
        self.port = port
        self.tcp_sock = None

    def connect(self):
        self.tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_sock.connect((self.host, self.port))
        # In ra lời chào "220 Welcome..." từ Server
        print(self.tcp_sock.recv(1024).decode().strip())

    def start_cli(self):
        """Vòng lặp giao diện gõ lệnh (Command Line Interface)"""
        while True:
            # Nhập lệnh từ bàn phím
            user_input = input("FTP> ").strip()
            if not user_input:
                continue

            parts = user_input.split(" ", 1)
            cmd = parts[0].upper()
            
            # --- XỬ LÝ LỆNH ĐẶC BIỆT (Download/Upload cần kích hoạt UDP) ---
            if cmd == "RETR":
                filename = parts[1]
                # TODO: 
                # 1. Tạo 1 thread gọi hàm self.receive_file_udp_rdt(filename) để nó lắng nghe ngầm
                # 2. Mới bắt đầu gửi lệnh RETR filename qua TCP cho server
                # 3. Chờ thread nhận UDP chạy xong
                pass
            
            elif cmd == "STOR":
                filename = parts[1]
                # TODO:
                # 1. Gửi lệnh STOR filename qua TCP cho server
                # 2. Gọi hàm self.send_file_udp_rdt(filename, Server_IP, UDP_DATA_PORT) để đẩy file đi
                pass
            
            # --- CÁC LỆNH BÌNH THƯỜNG KHÁC ---
            # Gửi lệnh TCP tới Server
            self.tcp_sock.sendall((user_input + "\r\n").encode())
            
            # Nhận phản hồi TCP
            response = self.tcp_sock.recv(4096).decode().strip()
            print(f"{response}")

            if cmd == "QUIT":
                print("Đã ngắt kết nối.")
                break

    # ==========================================================
    # KHUNG RDT UDP DÀNH CHO THÀNH VIÊN B (Giống hệt bên Server)
    # ==========================================================
    def receive_file_udp_rdt(self, save_filename):
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # TODO: Viết thuật toán nhận file Stop-and-wait (Lắng nghe tại UDP_DATA_PORT)
        # Các bước hoàn toàn tương tự hàm receive_file_udp_rdt của Server.
        udp_sock.bind((self.host, UDP_DATA_PORT))

        UDPHeader.rdt_protocol.rdt_receive(udp_sock, save_filename)
        udp_sock.close()

    def send_file_udp_rdt(self, filename, target_ip, target_port):
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # TODO: Viết thuật toán gửi file Stop-and-wait (Gửi tới target_ip, target_port)
        # Các bước hoàn toàn tương tự hàm send_file_udp_rdt của Server.
        udp_sock.bind((self.host, UDP_DATA_PORT))

        UDPHeader.rdt_protocol.rdt_send(udp_sock, filename, (target_ip, target_port))

        udp_sock.close()

if __name__ == "__main__":
    client = HybridFTPClient()
    client.connect()
    # Bật giao diện cho phép người dùng gõ lệnh
    client.start_cli()