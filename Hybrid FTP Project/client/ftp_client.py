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

    def connect(self):
        self.tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_sock.connect((self.host, self.port))
        print(self.tcp_sock.recv(1024).decode().strip())

    def send_command(self, cmd_str):
        self.tcp_sock.sendall((cmd_str + "\r\n").encode())
        response = self.tcp_sock.recv(1024).decode().strip()
        print(f"[SERVER]: {response}")
        return response

    # ==========================================================
    # TODO [THÀNH VIÊN B]: Code Receiver (cho tải RETR) & Sender (cho up STOR)
    # ==========================================================
    def receive_file_udp_rdt(self, save_filename):
        pass # Nhận file từ Server qua UDP

    def send_file_udp_rdt(self, filename, target_ip, target_port):
        pass # Đẩy file lên Server qua UDP

if __name__ == "__main__":
    client = HybridFTPClient()
    client.connect()

    # Kịch bản Vibe code: Bạn A có thể test luồng lệnh bằng các dòng dưới đây
    client.send_command("USER admin")
    client.send_command("PASS 123456")
    client.send_command("PWD")
    client.send_command("TYPE I")
    client.send_command("PASV")
    
    # Chuẩn bị luồng nhận UDP trước khi gửi lệnh RETR
    t_recv = threading.Thread(target=client.receive_file_udp_rdt, args=("downloaded.txt",))
    t_recv.start()
    client.send_command("RETR test.txt")
    t_recv.join()
    
    client.send_command("HASH test.txt")
    client.send_command("QUIT")
