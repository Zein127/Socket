import socket
import threading
import os
import time
import hashlib
import sys
import random
import stat
from urllib import response

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from common.rdt_protocol import *


#2. Lộ trình 4 Bước "Chinh phục 28 lệnh" (Mỗi chặng chỉ 5-7 lệnh)

#Chặng 2 (Quản lý Thư mục & Hệ thống - 7 lệnh): PWD, CWD, CDUP, MKD, RMD, LIST, NLST.

#Chặng 3 (Cấu hình Tham số & Thông tin File - 8 lệnh): TYPE, MODE, PORT, PASV, STAT, SIZE, MDTM, HELP.

#chặng 4 (Thao tác File Nâng cao - 9 lệnh): DELE, RNFR, RNTO, HASH, STOU, APPE, RETR, STOR, ABOR.


class HybridFTPServer:
    def __init__(self, host="0.0.0.0", port=TCP_CONTROL_PORT):
        self.host = host
        self.port = port
        self.rename_temp = None  # Biến tạm để lưu tên file khi dùng lệnh RNFR và RNTO

    def start(self):
        """
        Khởi tạo TCP Listening Socket cho Server (lắng nghe trên 0.0.0.0 để nhận cả kết nối LAN)
        """
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_socket.bind((self.host, self.port))
        server_socket.listen(5)
        print(f"[SERVER] TCP Control Channel đang lắng nghe tại Port {self.port} (IP: All Interfaces)...")

        while True:
            # Dừng chờ Client kết nối tới
            client_sock, client_addr = server_socket.accept()
            print(f"[SERVER] Client mới kết nối từ IP/Port: {client_addr}")

            # Tạo thread riêng xử lý cho Client này
            thread = threading.Thread(target=self.handle_client, args=(client_sock, client_addr))
            thread.start()

    def handle_client(self, client_sock, client_addr):
        """
        Luồng xử lý phiên làm việc riêng biệt cho từng Client kết nối vào
        """

        # Theo chuẩn RFC 959, vừa kết nối thành công Server phải chủ động gửi mã 220 chào mừng
        client_sock.sendall(b"220 Hybrid FTP Server Ready.\r\n")

        # --- QUẢN LÝ TRẠNG THÁI PHIÊN (SESSION STATE) ---
        logged_in = False   # Đánh dấu đã đăng nhập thành công hay chưa
        username = ""       # Lưu tên tài khoản do Client nhập ở lệnh USER

        # [THÊM MỚI] Các biến lưu cấu hình truyền tải dữ liệu
        transfer_type = "I"         # Mặc định là I (Binary) - TYPE
        transfer_mode = "S"         # Mặc định là S (Stream) - MODE
        data_connection_mode = None # Sẽ là "ACTIVE" (PORT) hoặc "PASSIVE" (PASV)
        data_ip = ""                # Lưu IP để truyền data (UDP)
        data_port = 0               # Lưu Port để truyền data (UDP)

        while True:
            try:
                # Nhận tối đa 1024 Bytes dữ liệu từ Client gửi sang qua TCP
                data = client_sock.recv(1024).decode('utf-8').strip()
                if not data: 
                    print(f"[SERVER] Client {client_addr} đã ngắt kết nối đột ngột.")
                    break

                # Tách câu lệnh và tham số (Ví dụ: "USER admin" -> cmd = "USER", arg = "admin")
                parts = data.split(" ", 1)
                parts = data.split(" ", 1)
                cmd = parts[0].upper() # Chuyển về chữ hoa để so sánh không phân biệt hoa/thường
                arg = parts[1] if len(parts) > 1 else ""
                #print(f"[LOG] Received command from {client_addr}: {cmd} {arg}")
                print(f"[LOG {client_addr}] Nhận lệnh: {cmd} | Tham số: '{arg}'")

                # ==========================================================
                # KHUNG 28 LỆNH FTP DÀNH CHO THÀNH VIÊN A (IMPLEMENT VÀO TODO)
                # ==========================================================

                # --- NHÓM 1: ACCESS CONTROL ---
                if cmd == "USER":
                    # TODO: Lưu 'arg' vào biến username. Trả về cho client: "331 Password required.\r\n"
                    
                    # BƯỚC 1: Lưu tham số người dùng nhập vào biến 'username'
                    username = arg.strip()
                    
                    # BƯỚC 2: Kiểm tra người dùng có nhập rỗng không
                    if not username:
                        # Mã 501: Syntax error in parameters or arguments (Lỗi cú pháp tham số)
                        client_sock.sendall(b"501 Invalid username parameter.\r\n")
                    else:
                        # BƯỚC 3: Trả về mã 331 (User name okay, need password)
                        # Báo cho Client biết đã nhận Username, yêu cầu gửi tiếp lệnh PASS
                        client_sock.sendall(b"331 Password required.\r\n")

                elif cmd == "PASS":
                    # TODO: Kiểm tra 'arg' có phải mật khẩu đúng không (ví dụ admin/123456). 

                    # BƯỚC 1: Ràng buộc quy trình - Phải gọi lệnh USER trước khi gọi PASS
                    if not username:
                        # Mã 503: Bad sequence of commands (Chạy sai thứ tự lệnh)
                        client_sock.sendall(b"503 Login with USER first.\r\n")
                    else:
                        # BƯỚC 2: Kiểm tra Mật khẩu mẫu (Ở đây tớ thiết lập mẫu: tài khoản 'admin' / pass '123456')
                        if username == "admin" and arg == "123456":#Password có thể tự thay đổi
                            logged_in = True # Đánh dấu phiên làm việc đã đăng nhập thành công
                            # Mã 230: User logged in, proceed (Đăng nhập thành công)
                            client_sock.sendall(b"230 User logged in successfully.\r\n")
                        else:
                            logged_in = False
                            # Mã 530: Not logged in (Sai tài khoản hoặc mật khẩu)
                            client_sock.sendall(b"530 Login incorrect.\r\n")

                elif cmd == "QUIT":
                    # TODO: Gửi "221 Goodbye.\r\n" rồi dùng lệnh break để thoát vòng lặp while.
                    
                    # BƯỚC 1: Gửi mã 221 (Service closing control connection) để tạm biệt Client
                    client_sock.sendall(b"221 Goodbye.\r\n")
                    
                    # BƯỚC 2: Dùng 'break' để thoát khỏi vòng lặp while True
                    # Ngay khi thoát vòng lặp, chương trình sẽ nhảy xuống lệnh client_sock.close() ở bên dưới
                    break

                elif cmd == "NOOP":
                    # TODO: Lệnh ping giữ kết nối. Chỉ cần gửi "200 OK.\r\n"

                    # Dùng để Client gửi lên giữ cho kết nối TCP không bị ngắt do Timeout.
                    # Server chỉ cần trả về mã 200 OK để xác nhận "Tôi vẫn đang sống".
                    client_sock.sendall(b"200 NOOP command successful.\r\n")

                elif cmd == "PWD": #in path thư mục hiện tại - Print working directory
                    # TODO: Dùng hàm os.getcwd() để lấy đường dẫn hiện tại. Gửi "257 \"<đường_dẫn>\" is current dir.\r\n"
                    
                    if not logged_in:
                        client_sock.sendall(b"530 Please login with USER and PASS first.\r\n")
                    else:
                        # os.getcwd() lấy đường dẫn tuyệt đối của thư mục đang làm việc
                        current_dir = os.getcwd()
                        client_sock.sendall(f'257 "{current_dir}" is current directory.\r\n'.encode('utf-8'))

                elif cmd == "CWD": #chuyển thư mục - Change Working Directory. CWD <path> 
                    # TODO: Dùng try...except với os.chdir(arg). Thành công gửi "250 OK", lỗi gửi "550 Failed"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing path.\r\n")
                    else:
                        try:
                            # os.chdir() ra lệnh cho Python nhảy sang thư mục khác
                            os.chdir(arg)
                            client_sock.sendall(b"250 Directory successfully changed.\r\n")
                        except FileNotFoundError:
                            client_sock.sendall(b"550 Failed: Path not found.\r\n")
                        except Exception:
                            client_sock.sendall(b"550 Failed to change directory.\r\n")

                elif cmd == "CDUP": #chuyển lên thư mục cha - change to parent directory
                    # TODO: Giống CWD nhưng chuyển về thư mục cha: os.chdir(".."). Trả về "200 OK"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        try:
                            # Trong HĐH, ".." luôn đại diện cho thư mục cha cấp cao hơn 1 bậc
                            os.chdir("..")
                            client_sock.sendall(b"200 Directory changed to parent.\r\n")
                        except Exception: #check thử coi làm cái quăng lỗi ko tồn tại thư mục cha cho rõ ràng đc k?
                            client_sock.sendall(b"550 Failed to change to parent directory.\r\n")

                elif cmd == "MKD": #Tạo thư mục mới - Make Directory. MKD <dirname>
                    # TODO: Dùng try...except với os.mkdir(arg) để tạo thư mục. Thành công gửi "257 Created", lỗi "550 Failed"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing directory name.\r\n")
                    else:
                        try:
                            # os.mkdir() tạo 1 folder rỗng
                            os.mkdir(arg)
                            client_sock.sendall(f'257 "{arg}" directory created.\r\n'.encode('utf-8'))
                        except FileExistsError:
                            client_sock.sendall(b"550 Directory already exists.\r\n")
                        except Exception:
                            client_sock.sendall(b"550 Failed to create directory.\r\n")

                elif cmd == "RMD": # RMD <dirname> (Xóa thư mục rỗng - Remove Directory)
                    # TODO: Dùng os.rmdir(arg) để xóa thư mục rỗng. Thành công "250 OK", lỗi "550 Failed"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing directory name.\r\n")
                    else:
                        try:
                            # Lưu ý: os.rmdir() CHỈ xóa được thư mục RỖNG. Nếu có file bên trong sẽ sinh lỗi OSError
                            os.rmdir(arg)
                            client_sock.sendall(b"250 Directory removed.\r\n")
                        except FileNotFoundError:
                            client_sock.sendall(b"550 Directory not found.\r\n")
                        except OSError:
                            client_sock.sendall(b"550 Remove failed (Directory must be empty).\r\n")
                        except Exception:
                            client_sock.sendall(b"550 Failed to remove directory.\r\n")

                elif cmd == "LIST": # LIST [path] (Liệt kê danh sách chi tiết file/folder)
                    # TODO: Dùng os.listdir(".") lấy danh sách file. 
                    # Gửi "150 Here comes the directory listing.\r\n"
                    # Gửi các dòng text danh sách file.
                    # Gửi "226 Directory send OK.\r\n"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        # Nếu người dùng gõ LIST không tham số, ta dùng "." đại diện cho thư mục hiện tại
                        target_dir = arg if arg else "."
                        try:
                            # os.listdir() lấy mảng tên tất cả file/folder
                            items = os.listdir(target_dir)
                            
                            # Gom toàn bộ phản hồi vào 1 biến chuỗi (response_str)
                            response_str = "150 Here comes the directory listing.\r\n"
                            
                            for item in items:
                                path = os.path.join(target_dir, item)

                                # 1. Lấy thông tin Permissions bằng stat.filemode() (VD: -rw-r--r-- hoặc drwxr-xr-x)
                                st_mode = os.stat(path).st_mode
                                permissions = stat.filemode(st_mode)

                                # 2. Phân loại kiểu item (<DIR> hoặc <FILE>)
                                item_type = "<DIR>" if os.path.isdir(path) else "<FILE>"
                                size = os.path.getsize(path) if os.path.isfile(path) else 0
                                # 3. Lấy dung lượng file (neu la folder thi size = 0)
                                size = os.path.getsize(path) if os.path.isfile(path) else 0
                                
                                # 4. Format chuẩn 4 thành phần: Permissions | Type | Size | Name
                                response_str += f"{permissions}\t{item_type}\t{size} Bytes\t{item}\r\n"
                                
                            response_str += "226 Directory send OK.\r\n"
                            
                            # Gửi toàn bộ 1 cục bự về cho Client
                            client_sock.sendall(response_str.encode('utf-8'))
                        except FileNotFoundError:
                            client_sock.sendall(b"550 Path not found.\r\n")
                        except Exception:
                            client_sock.sendall(b"550 Failed to list directory.\r\n")

                elif cmd == "NLST": #NLST [path] (Liệt kê danh sách tên gọn nhẹ - Name List)
                    # TODO: Giống LIST nhưng format ngắn gọn hơn (chỉ tên file).
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        target_dir = arg if arg else "."
                        try:
                            items = os.listdir(target_dir)
                            
                            response_str = "150 Here comes the name list.\r\n"
                            for item in items:
                                # Chế độ NLST chỉ in tên file, không in dung lượng hay cờ <DIR>
                                response_str += f"{item}\r\n"
                            response_str += "226 Name list send OK.\r\n"
                            
                            client_sock.sendall(response_str.encode('utf-8'))
                        except FileNotFoundError:
                            client_sock.sendall(b"550 Path not found.\r\n")
                        except Exception:
                            client_sock.sendall(b"550 Failed to get name list.\r\n")

                elif cmd == "STAT": #(Trạng thái server hoặc file)
                    # TODO: Nếu có 'arg', dùng os.path.getsize(arg) trả về thông tin file đó. Không có 'arg' trả về trạng thái server.
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        if arg:
                            # Nếu Client gõ có tham số (VD: STAT file.txt) -> Trả về thông tin file đó
                            if os.path.exists(arg):
                                size = os.path.getsize(arg) if os.path.isfile(arg) else 0
                                # Trả về text nhiều dòng, bắt đầu bằng 211- và kết thúc bằng 211
                                client_sock.sendall(f"211-Status of {arg}:\r\n Size: {size} Bytes\r\n211 End of status.\r\n".encode('utf-8'))
                            else:
                                client_sock.sendall(b"550 File or directory not found.\r\n")
                        else:
                            # Nếu chỉ gõ "STAT" -> Trả về trạng thái của Server
                            client_sock.sendall(b"211-Hybrid FTP Server Status:\r\n Version: 1.0\r\n Mode: TCP Control, UDP Data\r\n211 End of status.\r\n")

                elif cmd == "SIZE": #Lấy dung lượng chính xác của file
                    # TODO: Dùng os.path.getsize(arg). Nếu có file trả về "213 <kích_thước>\r\n". Nếu không có trả "550 File not found"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        # Kiểm tra xem tham số truyền vào có phải là 1 file hợp lệ không
                        if os.path.isfile(arg):
                            size = os.path.getsize(arg) # Lấy kích thước (Bytes)
                            # Mã 213: File status (Trả về dung lượng)
                            client_sock.sendall(f"213 {size}\r\n".encode('utf-8'))
                        else:
                            client_sock.sendall(b"550 File not found or not a regular file.\r\n")
                elif cmd == "MDTM": #Lấy tgian chỉnh sửa cuối cùng của file
                    # TODO: Dùng os.path.getmtime(arg) để lấy thời gian sửa file. Trả về "213 <thời_gian_format>\r\n"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        if os.path.isfile(arg):
                            # Lấy Timestamp (số giây từ 1970) của lần sửa cuối
                            mtime = os.path.getmtime(arg)
                            # Ép Format về chuẩn RFC 3659: YYYYMMDDHHMMSS (Ví dụ: 20260806123045)
                            #time_str = time.strftime("%Y%m%d%H%M%S", time.gmtime(mtime))

                            #time_str chạy theo giờ VN
                            time_str = time.strftime("%Y%m%d%H%M%S", time.localtime(mtime))
                            client_sock.sendall(f"213 {time_str}\r\n".encode('utf-8'))
                        else:
                            client_sock.sendall(b"550 File not found.\r\n")

                # --- NHÓM 2: TRANSFER PARAMETERS ---
                elif cmd == "TYPE": #Cấu hình kiểu truyền ASCII hay Binary
                    # TODO: Lệnh này thường chỉ cần báo OK. Gửi "200 Type set to I.\r\n" (hoặc A tùy arg)
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing type.\r\n")
                    else:
                        mode_type = arg.upper()
                        # Chỉ chấp nhận A (Text/ASCII) hoặc I (Image/Binary)
                        if mode_type in ["A", "I"]:
                            # LOGIC: Lưu lựa chọn của Client vào biến trạng thái
                            transfer_type = mode_type
                            client_sock.sendall(f"200 Type set to {transfer_type}.\r\n".encode('utf-8'))
                        else:
                            client_sock.sendall(b"504 Command not implemented for that parameter.\r\n")

                elif cmd == "MODE": #Cấu hình chế độ truyền. MODE {S | B | C}
                    # TODO: Gửi "200 Mode set to S.\r\n" (Stream mode)
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing mode.\r\n")
                    else:
                        mode_val = arg.upper()
                        # S (Stream), B (Block), C (Compressed)
                        if mode_val in ["S", "B", "C"]:
                            # LOGIC: Lưu chế độ truyền vào biến trạng thái
                            transfer_mode = mode_val
                            client_sock.sendall(f"200 Mode set to {transfer_mode}.\r\n".encode('utf-8'))
                        else:
                            client_sock.sendall(b"504 Command not implemented for that parameter.\r\n")

                elif cmd == "PORT": # PORT h1,h2,h3,h4,p1,p2 (Cấu hình Active Mode)
                    """
                    CƠ CHẾ ACTIVE MODE (CHỦ ĐỘNG):
                    - Client chủ động mở 1 port UDP ở phía Client và thông báo cho Server thông qua chuỗi: PORT h1,h2,h3,h4,p1,p2
                    - Server bóc tách:
                      + 4 số đầu: IP của Client (h1.h2.h3.h4)
                      + 2 số cuối: Cổng UDP của Client = (p1 * 256) + p2
                    - Khi nào truyền file (RETR), Server sẽ chủ động tạo Socket UDP và bắn dữ liệu về IP:Port này của Client.
                    """
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing parameters.\r\n")
                    else:
                        try:
                            parts = arg.split(',')
                            if len(parts) == 6:
                                data_ip = f"{parts[0]}.{parts[1]}.{parts[2]}.{parts[3]}"
                                data_port = (int(parts[4]) * 256) + int(parts[5])
                                data_connection_mode = "ACTIVE"
                                
                                print(f"[SERVER LOG] Active Mode được kích hoạt. Mục tiêu truyền dữ liệu UDP: {data_ip}:{data_port}")
                                client_sock.sendall(b"200 PORT command successful.\r\n")
                            else:
                                client_sock.sendall(b"501 Syntax error: Invalid PORT format.\r\n")
                        except ValueError:
                            client_sock.sendall(b"501 Syntax error: Parameters must be numbers.\r\n")

                elif cmd == "PASV": # PASV (Cấu hình Passive Mode)
                    """
                    CƠ CHẾ PASSIVE MODE (BỊ ĐỘNG):
                    - Client yêu cầu Server tự mở 1 port UDP lắng nghe dữ liệu ở phía Server.
                    - Server chọn 1 port ngẫu nhiên (ví dụ 10000-65000) và mở UDP Socket lắng nghe tại đây.
                    - Server trả về mã 227 dạng: 227 Entering Passive Mode (h1,h2,h3,h4,p1,p2)
                    - Client sẽ nhận thông số này và truyền file trực tiếp tới IP:Port thụ động của Server.
                    """
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        data_connection_mode = "PASSIVE"
                        random_port = random.randint(10000, 65000)
                        
                        # Lấy IP thực tế của giao diện mạng mà Client đang kết nối tới
                        data_ip = client_sock.getsockname()[0]
                        if data_ip == "0.0.0.0":
                            data_ip = DEFAULT_HOST
                        data_port = random_port
                        
                        # Chuyển đổi IP và Port về định dạng chuẩn FTP 6 số
                        ip_parts = data_ip.replace('.', ',')
                        p1 = data_port // 256
                        p2 = data_port % 256
                        
                        print(f"[SERVER LOG] Passive Mode được kích hoạt. Server mở cổng UDP lắng nghe tại: {data_ip}:{data_port}")
                        client_sock.sendall(f"227 Entering Passive Mode ({ip_parts},{p1},{p2}).\r\n".encode('utf-8'))

                # --- NHÓM 3: FTP SERVICE (TRUYỀN FILE HYBRID BẰNG UDP RDT) ---
                elif cmd == "RETR": # RETR <filename> (Download file từ Server về Client)
                    """
                    QUY TRÌNH HYBRID FTP DOWNLOAD (RETR):
                    1. Điều khiển over TCP: Server gửi mã 150 "Opening Data Connection for RETR" thông báo chuẩn bị truyền.
                    2. Kênh Dữ liệu over UDP: Server kích hoạt `send_file_udp_rdt()` sử dụng thuật toán Stop-and-Wait RDT.
                       - Đọc từng khối file, đóng gói Header 15 bytes, gửi gói UDP sang Client và chờ ACK.
                    3. Kết thúc over TCP: Truyền xong file qua UDP, Server gửi tiếp mã 226 "Transfer complete" qua kênh TCP control.
                    """
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    elif not os.path.isfile(arg):
                        client_sock.sendall(b"550 File unavailable: File not found.\r\n")
                    else:
                        # BƯỚC 1 (TCP): Gửi tín hiệu báo mở kênh dữ liệu
                        client_sock.sendall(b"150 Opening Data Connection for RETR.\r\n")
                        
                        # XÁC ĐỊNH MỤC TIÊU UDP: Nếu Active Mode thì gửi về data_ip/data_port của Client, ngược lại gửi về cổng mặc định
                        target_host = data_ip if (data_connection_mode == "ACTIVE" and data_ip) else client_addr[0]
                        target_p = data_port if data_port else UDP_DATA_PORT
                        print(f"[SERVER UDP] Bắt đầu đẩy file '{arg}' tới Client tại {target_host}:{target_p}...")
                        
                        # BƯỚC 2 (UDP): Gửi file tin cậy qua UDP Stop-and-Wait
                        self.send_file_udp_rdt(arg, target_host, target_p)
                        
                        # BƯỚC 3 (TCP): Xác nhận hoàn tất qua kênh TCP Control
                        client_sock.sendall(b"226 Transfer complete.\r\n")

                elif cmd == "STOR": # STOR <filename> (Upload file từ Client lên Server)
                    """
                    QUY TRÌNH HYBRID FTP UPLOAD (STOR):
                    1. Điều khiển over TCP: Server phản hồi mã 150 "Opening Data Connection for STOR".
                    2. Kênh Dữ liệu over UDP: Server mở UDP socket lắng nghe bằng `receive_file_udp_rdt()`.
                       - Nhận từng khối dữ liệu UDP RDT từ Client, kiểm tra Checksum, ghi file 'wb' và gửi ACK phản hồi.
                    3. Kết thúc over TCP: Nhận tín hiệu FIN qua UDP xong, Server gửi lại mã 226 "Transfer complete" qua TCP.
                    """
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        # BƯỚC 1 (TCP)
                        client_sock.sendall(b"150 Opening Data Connection for STOR.\r\n")
                        listen_p = data_port if data_port else UDP_DATA_PORT
                        print(f"[SERVER UDP] Đang lắng nghe nhận file '{arg}' ở cổng UDP {listen_p}...")
                        
                        # BƯỚC 2 (UDP): Nhận file tin cậy qua UDP Stop-and-Wait
                        self.receive_file_udp_rdt(arg, listen_port=listen_p, append=False)
                        
                        # BƯỚC 3 (TCP)
                        client_sock.sendall(b"226 Transfer complete.\r\n")

                    local_hash = self.caculate_file_md5(arg)
                    print(f"[*] Mã MD5 Local : {local_hash}")

                    self.tcp_socket.sendto(local_hash.encode(), (self.udp_ip, self.udp_port))
                    response = self.tcp_socket.recv(1024).decode()

                    if response.startswith("213"):
                        server_hash = response.split(" ")[1]
                        print(f"[*] Mã MD5 Server: {server_hash}")
                        if local_hash == server_hash:
                            print("[*] File đã được xác minh thành công (MD5 khớp).")
                        else:
                            print("[!] Cảnh báo: MD5 không khớp - file có thể bị sửa đổi.")

        
                elif cmd == "STOU": # STOU (Store Unique - Upload file với tên tự sinh độc nhất)
                    """
                    CƠ CHẾ STOU (STORE UNIQUE):
                    - Giống STOR nhưng Server tự động tạo ra một tên file duy nhất (dựa trên Timestamp + Random)
                      để tránh đè lên các file đã có sẵn trên Server.
                    - Báo tên file mới cho Client trong thông điệp TCP mã 150 & 226.
                    """
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        # Sinh tên file độc nhất tránh trùng lặp
                        unique_filename = f"upload_{int(time.time())}_{random.randint(1000, 9999)}.dat"
                        client_sock.sendall(f"150 File status okay; about to open data connection for {unique_filename}.\r\n".encode('utf-8'))
                        
                        listen_p = data_port if data_port else UDP_DATA_PORT
                        print(f"[SERVER UDP] Đang lắng nghe nhận file độc nhất '{unique_filename}' ở cổng UDP {listen_p}...")
                        self.receive_file_udp_rdt(unique_filename, listen_port=listen_p, append=False)
                        
                        client_sock.sendall(f"226 Transfer complete. Unique file created: {unique_filename}.\r\n".encode('utf-8'))

                elif cmd == "APPE": # APPE <filename> (Nối tiếp dữ liệu vào file có sẵn)
                    """
                    CƠ CHẾ APPE (APPEND FILE):
                    - Giống STOR nhưng khi nhận dữ liệu UDP RDT, Server ghi file ở chế độ Nối Nhị Phân 'ab' (append binary)
                      thay vì ghi đè 'wb'.
                    - Nếu file chưa tồn tại, hệ thống tự tạo mới.
                    """
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        client_sock.sendall(b"150 Opening Data Connection for APPE.\r\n")
                        listen_p = data_port if data_port else UDP_DATA_PORT
                        print(f"[SERVER UDP] Đang lắng nghe nhận dữ liệu nối (append) vào file '{arg}' ở cổng UDP {listen_p}...")
                        
                        # Chạy nhận UDP RDT với flag append=True
                        self.receive_file_udp_rdt(arg, listen_port=listen_p, append=True)
                        
                        client_sock.sendall(b"226 Transfer complete. Data appended.\r\n")

                elif cmd == "DELE": #DELE <filename> (Xóa file khỏi Server)
                    # Dùng os.remove(arg). Thành công "250 File deleted", lỗi "550 Not found"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        if os.path.isfile(arg):
                            try:
                                os.remove(arg) # Gọi hệ điều hành xóa file
                                client_sock.sendall(b"250 Requested file action OK, file deleted.\r\n")
                            except Exception:
                                client_sock.sendall(b"450 File unavailable (e.g., file busy).\r\n")
                        else:
                            client_sock.sendall(b"550 File not found.\r\n")

                elif cmd == "RNFR": #RNFR <oldname> (rename from...)
                    # Lưu 'arg' vào self.rename_temp. Trả về "350 File action pending."
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        if os.path.exists(arg):
                            # LOGIC: Lưu đường dẫn file cũ vào bộ nhớ phiên, chưa đổi tên vội
                            self.rename_temp = arg
                            # Mã 350: Báo cho Client biết hành động đang chờ hoàn tất ở lệnh tiếp theo
                            client_sock.sendall(b"350 Requested file action pending RNTO.\r\n")
                        else:
                            client_sock.sendall(b"550 File not found.\r\n")

                elif cmd == "RNTO": #RNTO <newname> (rename to ...)
                    # Dùng os.rename(self.rename_temp, arg). Thành công trả "250 File renamed."
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    elif not self.rename_temp:
                        # LOGIC BẢO VỆ: Nếu Client gõ RNTO mà trước đó chưa gõ RNFR thì từ chối ngay!
                        client_sock.sendall(b"503 Bad sequence of commands (RNFR required first).\r\n")
                    else:
                        try:
                            # LOGIC: Tiến hành lấy tên cũ (đã lưu) đổi thành tên mới (arg)
                            os.rename(self.rename_temp, arg) 
                            self.rename_temp = None # Reset biến để tránh lỗi cho lần đổi tên sau
                            client_sock.sendall(b"250 Requested file action OK, file renamed.\r\n")
                        except Exception:
                            client_sock.sendall(b"550 Rename failed.\r\n")
                            self.rename_temp = None

                elif cmd == "HASH": #HASH <filename> (Kiểm tra toàn vẹn file bằng MD5/SHA256)
                    # Mở file (đọc nhị phân "rb"). Tính băm: hashlib.md5(f.read()).hexdigest(). Trả về: "213 <chuỗi_hash>\r\n"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        if os.path.isfile(arg):
                            try:
                                with open(arg, "rb") as f:
                                    file_bytes = f.read()
                                    file_hash = hashlib.md5(file_bytes).hexdigest()
                                client_sock.sendall(f"213 {file_hash}\r\n".encode('utf-8'))
                            except Exception:
                                client_sock.sendall(b"450 File unavailable.\r\n")
                        else:
                            client_sock.sendall(b"550 File not found.\r\n")

                elif cmd == "ABOR": # ABOR (Hủy truyền file / Reset cấu hình UDP Data Channel)
                    """
                    CƠ CHẾ ABOR (ABORT DATA CHANNEL):
                    - Reset lại toàn bộ trạng thái kênh dữ liệu UDP (mode, IP, Port).
                    - Đảm bảo kênh dữ liệu trở về trạng thái sạch sẽ sau khi ngắt giữa chừng.
                    """
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        # Reset hoàn toàn trạng thái kênh dữ liệu UDP Active/Passive
                        data_connection_mode = None
                        data_ip = ""
                        data_port = 0
                        client_sock.sendall(b"226 Abort successful. Data channel state reset.\r\n")

                elif cmd == "HELP":
                    # TODO: Trả về "214 Các lệnh hỗ trợ: USER, PASS, QUIT..."
                    # Khởi tạo Dictionary chứa thông tin chi tiết của toàn bộ 28 lệnh
                    help_dict = {
                        "USER": "Syntax: USER <username>\r\n Description: Send the client's username to initiate authentication.",
                        "PASS": "Syntax: PASS <password>\r\n Description: Send the client's password to complete authentication.",
                        "QUIT": "Syntax: QUIT\r\n Description: Gracefully terminate the control connection.",
                        "NOOP": "Syntax: NOOP\r\n Description: No-operation; keep-alive ping.",
                        "PWD":  "Syntax: PWD\r\n Description: Print the server's current working directory.",
                        "CWD":  "Syntax: CWD <path>\r\n Description: Change the server's current working directory.",
                        "CDUP": "Syntax: CDUP\r\n Description: Change to parent directory.",
                        "MKD":  "Syntax: MKD <dirname>\r\n Description: Create a new directory.",
                        "RMD":  "Syntax: RMD <dirname>\r\n Description: Remove an empty directory.",
                        "LIST": "Syntax: LIST [path]\r\n Description: Return a detailed listing of files and directories.",
                        "NLST": "Syntax: NLST [path]\r\n Description: Return a plain name-only listing of files.",
                        "STAT": "Syntax: STAT [path]\r\n Description: Return server status or file/directory metadata.",
                        "SIZE": "Syntax: SIZE <filename>\r\n Description: Return the exact byte size of the file.",
                        "MDTM": "Syntax: MDTM <filename>\r\n Description: Return the last modification timestamp.",
                        "TYPE": "Syntax: TYPE {A | I}\r\n Description: Set the data transfer type (ASCII/Binary).",
                        "MODE": "Syntax: MODE {S | B | C}\r\n Description: Set the transfer mode.",
                        "PORT": "Syntax: PORT <h1,h2,h3,h4,p1,p2>\r\n Description: Active Mode data connection setup.",
                        "PASV": "Syntax: PASV\r\n Description: Passive Mode data connection setup.",
                        "RETR": "Syntax: RETR <filename>\r\n Description: Download file from server.",
                        "STOR": "Syntax: STOR <filename>\r\n Description: Upload file to server.",
                        "STOU": "Syntax: STOU\r\n Description: Upload file with guaranteed unique name.",
                        "APPE": "Syntax: APPE <filename>\r\n Description: Append data to an existing file.",
                        "DELE": "Syntax: DELE <filename>\r\n Description: Delete the specified file.",
                        "RNFR": "Syntax: RNFR <oldname>\r\n Description: Specify file to rename.",
                        "RNTO": "Syntax: RNTO <newname>\r\n Description: Complete the rename operation.",
                        "HASH": "Syntax: HASH <filename>\r\n Description: Request a cryptographic hash (MD5/SHA-256).",
                        "ABOR": "Syntax: ABOR\r\n Description: Abort current data transfer.",
                        "HELP": "Syntax: HELP [command]\r\n Description: Return help text for commands."
                    }
                    if not arg:
                        # Trả về danh sách tên tất cả lệnh nếu không truyền tham số
                        all_cmds = " ".join(help_dict.keys())
                        client_sock.sendall(f"214-The following commands are recognized:\r\n {all_cmds}\r\n214 Help OK.\r\n".encode('utf-8'))
                    else:
                        # Trả về hướng dẫn sử dụng chi tiết nếu có truyền tham số lệnh cụ thể
                        cmd_target = arg.upper()
                        if cmd_target in help_dict:
                            client_sock.sendall(f"214-Help for {cmd_target}:\r\n {help_dict[cmd_target]}\r\n214 Help OK.\r\n".encode('utf-8'))
                        else:
                            client_sock.sendall(f"502 Unknown command '{cmd_target}'.\r\n".encode('utf-8'))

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
        try:
            rdt_send(udp_sock, filename, (target_ip, target_port))
        finally:
            udp_sock.close()

    def receive_file_udp_rdt(self, save_filename, listen_port=UDP_DATA_PORT, append=False):
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            udp_sock.bind((self.host, listen_port))
            rdt_receive(udp_sock, save_filename, append=append)
        finally:
            udp_sock.close()

if __name__ == "__main__":
    # Tự động chuyển thư mục làm việc của Server về server_storage
    storage_dir = os.path.join(os.path.dirname(__file__), "server_storage")
    if os.path.exists(storage_dir):
        os.chdir(storage_dir)
        print(f"[SERVER LOG] Đã thiết lập thư mục làm việc về: {os.getcwd()}")

    server = HybridFTPServer()
    server.start()