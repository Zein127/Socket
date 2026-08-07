import socket
import threading
import os
import time
import hashlib
import sys
import UDPHeader.rdt_protocol
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from common.protocol_common import *

class HybridFTPServer:
    def __init__(self, host=DEFAULT_HOST, port=TCP_CONTROL_PORT):
        self.host = host
        self.port = port
        self.rename_temp = None  # Biến tạm để lưu tên file khi dùng lệnh RNFR và RNTO

    def start(self):
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_socket.bind((self.host, self.port))
        server_socket.listen(5)
        print(f"[SERVER] TCP Control Channel is listening on Port {self.port}...")

        while True:
            client_sock, client_addr = server_socket.accept()
            thread = threading.Thread(target=self.handle_client, args=(client_sock, client_addr))
            thread.start()

    def handle_client(self, client_sock, client_addr):
        client_sock.sendall(b"220 Hybrid FTP Server Ready.\r\n")
        logged_in = False
        username = ""

        while True:
            try:
                data = client_sock.recv(1024).decode('utf-8').strip()
                if not data: break

                parts = data.split(" ", 1)
                cmd = parts[0].upper()
                arg = parts[1] if len(parts) > 1 else ""
                print(f"[LOG] Received command from {client_addr}: {cmd} {arg}")

                # ==========================================================
                # KHUNG 28 LỆNH FTP DÀNH CHO THÀNH VIÊN A (IMPLEMENT VÀO TODO)
                # ==========================================================

                # --- NHÓM 1: ACCESS CONTROL ---
                if cmd == "USER":
                    # TODO: Lưu 'arg' vào biến username. Trả về cho client: "331 Password required.\r\n"
                    pass

                elif cmd == "PASS":
                    # TODO: Kiểm tra 'arg' có phải mật khẩu đúng không (ví dụ admin/123456). 
                    # Nếu đúng: logged_in = True, gửi "230 User logged in.\r\n"
                    # Nếu sai: gửi "530 Login incorrect.\r\n"
                    pass

                elif cmd == "QUIT":
                    # TODO: Gửi "221 Goodbye.\r\n" rồi dùng lệnh break để thoát vòng lặp while.
                    pass

                elif cmd == "NOOP":
                    # TODO: Lệnh ping giữ kết nối. Chỉ cần gửi "200 OK.\r\n"
                    pass

                elif cmd == "PWD":
                    # TODO: Dùng hàm os.getcwd() để lấy đường dẫn hiện tại. Gửi "257 \"<đường_dẫn>\" is current dir.\r\n"
                    pass

                elif cmd == "CWD":
                    # TODO: Dùng try...except với os.chdir(arg). Thành công gửi "250 OK", lỗi gửi "550 Failed"
                    pass

                elif cmd == "CDUP":
                    # TODO: Giống CWD nhưng chuyển về thư mục cha: os.chdir(".."). Trả về "200 OK"
                    pass

                elif cmd == "MKD":
                    # TODO: Dùng try...except với os.mkdir(arg) để tạo thư mục. Thành công gửi "257 Created", lỗi "550 Failed"
                    pass

                elif cmd == "RMD":
                    # TODO: Dùng os.rmdir(arg) để xóa thư mục rỗng. Thành công "250 OK", lỗi "550 Failed"
                    pass

                elif cmd == "LIST":
                    # TODO: Dùng os.listdir(".") lấy danh sách file. 
                    # Gửi "150 Here comes the directory listing.\r\n"
                    # Gửi các dòng text danh sách file.
                    # Gửi "226 Directory send OK.\r\n"
                    pass

                elif cmd == "NLST":
                    # TODO: Giống LIST nhưng format ngắn gọn hơn (chỉ tên file).
                    pass

                elif cmd == "STAT":
                    # TODO: Nếu có 'arg', dùng os.path.getsize(arg) trả về thông tin file đó. Không có 'arg' trả về trạng thái server.
                    pass

                elif cmd == "SIZE":
                    # TODO: Dùng os.path.getsize(arg). Nếu có file trả về "213 <kích_thước>\r\n". Nếu không có trả "550 File not found"
                    pass

                elif cmd == "MDTM":
                    # TODO: Dùng os.path.getmtime(arg) để lấy thời gian sửa file. Trả về "213 <thời_gian_format>\r\n"
                    pass

                # --- NHÓM 2: TRANSFER PARAMETERS ---
                elif cmd == "TYPE":
                    # TODO: Lệnh này thường chỉ cần báo OK. Gửi "200 Type set to I.\r\n" (hoặc A tùy arg)
                    pass

                elif cmd == "MODE":
                    # TODO: Gửi "200 Mode set to S.\r\n" (Stream mode)
                    pass

                elif cmd == "PORT":
                    # TODO: Gửi "200 PORT command successful.\r\n"
                    pass

                elif cmd == "PASV":
                    # TODO: Tính toán Port thụ động. Ví dụ UDP_DATA_PORT = 9000.
                    # p1 = 9000 // 256, p2 = 9000 % 256. 
                    # Gửi "227 Entering Passive Mode (127,0,0,1,p1,p2).\r\n"
                    pass

                # --- NHÓM 3: FTP SERVICE (DÙNG UDP) ---
                elif cmd == "RETR":
                    # TODO (Bên nhận UDP): 
                    # 1. Gửi TCP: "150 Opening Data Connection.\r\n"
                    # 2. Gọi hàm self.send_file_udp_rdt(arg, client_addr[0], UDP_DATA_PORT) để đẩy file đi
                    # 3. Đẩy xong gửi TCP: "226 Transfer complete.\r\n"
                    pass

                elif cmd == "STOR":
                    # TODO (Bên gửi UDP):
                    # 1. Gửi TCP: "150 Opening Data Connection.\r\n"
                    # 2. Gọi hàm self.receive_file_udp_rdt(arg) để chờ nhận file
                    # 3. Nhận xong gửi TCP: "226 Transfer complete.\r\n"
                    pass

                elif cmd == "STOU":
                    # TODO: Giống STOR nhưng tên file tự sinh ngẫu nhiên (dùng time.time()). Báo tên file mới cho Client.
                    pass

                elif cmd == "APPE":
                    # TODO: Giống STOR nhưng khi mở file dùng chế độ "ab" (append binary) thay vì "wb" (write binary)
                    pass

                elif cmd == "DELE":
                    # TODO: Dùng os.remove(arg). Thành công "250 File deleted", lỗi "550 Not found"
                    pass

                elif cmd == "RNFR":
                    # TODO: Lưu 'arg' vào self.rename_temp. Trả về "350 File action pending."
                    pass

                elif cmd == "RNTO":
                    # TODO: Dùng os.rename(self.rename_temp, arg). Thành công trả "250 File renamed."
                    pass

                elif cmd == "HASH":
                    # TODO: Mở file (đọc nhị phân "rb"). Tính băm: hashlib.md5(f.read()).hexdigest(). 
                    # Trả về: "213 <chuỗi_hash>\r\n"
                    pass

                elif cmd == "ABOR":
                    # TODO: Trả về "226 ABOR successful."
                    pass

                elif cmd == "HELP":
                    # TODO: Trả về "214 Các lệnh hỗ trợ: USER, PASS, QUIT..."
                    pass

                else:
                    client_sock.sendall(b"502 Command not implemented.\r\n")

            except Exception as e:
                break
        client_sock.close()

    # ==========================================================
    # KHUNG RDT UDP DÀNH CHO THÀNH VIÊN B (CẦN IMPLEMENT STOP-AND-WAIT)
    # ==========================================================
    def send_file_udp_rdt(self, filename, target_ip, target_port):
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        #udp_sock.settimeout(TIMEOUT_SEC) Trong hàm rdt_send() đã set timeout
        
        # TODO: Cài đặt thuật toán Stop-and-Wait RDT (Người gửi)
        # 1. Mở file filename để đọc ("rb"). Đọc từng đoạn BUFFER_SIZE bytes.
        # 2. Duy trì một biến seq_num = 0.
        # 3. Vòng lặp gửi: Gọi hàm pack_udp_packet() để đóng gói chunk + seq_num.
        # 4. Dùng udp_sock.sendto() gửi qua (target_ip, target_port).
        # 5. Dùng udp_sock.recvfrom() chờ nhận ACK. 
        # 6. Nếu Timeout (except socket.timeout), gửi lại (Retransmit) gói cũ.
        # 7. Nhận đúng ACK thì seq_num += 1, đọc chunk tiếp theo.
        # 8. Hết file thì gửi 1 gói rỗng có cờ FLAG_FIN để báo kết thúc.
        UDPHeader.rdt_protocol.rdt_send(udp_sock, filename, (target_ip, target_port))
        udp_sock.close()

    def receive_file_udp_rdt(self, save_filename):
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp_sock.bind((self.host, UDP_DATA_PORT))
        
        # TODO: Cài đặt thuật toán Stop-and-Wait RDT (Người nhận)
        # 1. Mở file save_filename để ghi ("wb").
        # 2. Duy trì biến expected_seq = 0.
        # 3. Vòng lặp nhận: udp_sock.recvfrom().
        # 4. Gọi unpack_udp_packet() tháo gói. Tính lại checksum, nếu sai => bỏ qua.
        # 5. Kiểm tra cờ FLAG_FIN, nếu có thì kết thúc, đóng file.
        # 6. Nếu seq_num == expected_seq: Ghi payload vào file, expected_seq += 1.
        # 7. Gửi trả ACK = seq_num về cho Client (dùng pack_udp_packet có FLAG_ACK).
        UDPHeader.rdt_protocol.rdt_receive(udp_sock, save_filename)
        udp_sock.close()

if __name__ == "__main__":
    server = HybridFTPServer()
    server.start()