import socket
import threading
import os
import time
import hashlib
import sys
import common.rdt_protocol
import random
import stat

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from common.rdt_protocol import *


#2. Lộ trình 4 Bước "Chinh phục 28 lệnh" (Mỗi chặng chỉ 5-7 lệnh)

#Chặng 2 (Quản lý Thư mục & Hệ thống - 7 lệnh): PWD, CWD, CDUP, MKD, RMD, LIST, NLST.

#Chặng 3 (Cấu hình Tham số & Thông tin File - 8 lệnh): TYPE, MODE, PORT, PASV, STAT, SIZE, MDTM, HELP.

#chặng 4 (Thao tác File Nâng cao - 9 lệnh): DELE, RNFR, RNTO, HASH, STOU, APPE, RETR, STOR, ABOR.


class HybridFTPServer:
    def __init__(self, host=DEFAULT_HOST, port=TCP_CONTROL_PORT):
        self.host = host
        self.port = port
        self.rename_temp = None  # Biến tạm để lưu tên file khi dùng lệnh RNFR và RNTO

    def start(self):
        """
        Khởi tạo TCP Listening Socket cho Server
        """
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # SO_REUSEADDR cho phép Server khởi động lại ngay lập tức mà không bị dính lỗi "Address already in use"
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_socket.bind((self.host, self.port))
        server_socket.listen(5)
        print(f"[SERVER] TCP Control Channel is listening on Port {self.port}...")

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

                elif cmd == "PORT": #PORT h1,h2,h3,h4,p1,p2 (Active Mode)
                    # Client yêu cầu Server: "Khi nào truyền file, hãy bắn Data về IP và Port này nhé!"
                    # TODO: Gửi "200 PORT command successful.\r\n"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing parameters.\r\n")
                    else:
                        try:
                            # LOGIC: Bóc tách chuỗi "192,168,1,10,35,40"
                            parts = arg.split(',')
                            if len(parts) == 6:
                                # 4 số đầu ghép lại thành chuỗi IP
                                data_ip = f"{parts[0]}.{parts[1]}.{parts[2]}.{parts[3]}"
                                # 2 số cuối tính ra Port = (p1 * 256) + p2
                                data_port = (int(parts[4]) * 256) + int(parts[5])
                                
                                # Lưu trạng thái là đang dùng ACTIVE MODE
                                data_connection_mode = "ACTIVE"
                                
                                print(f"[LOG] Active Mode được kích hoạt. Data Target: {data_ip}:{data_port}")
                                client_sock.sendall(b"200 PORT command successful.\r\n")
                            else:
                                client_sock.sendall(b"501 Syntax error: Invalid PORT format.\r\n")
                        except ValueError:
                            client_sock.sendall(b"501 Syntax error: Parameters must be numbers.\r\n")

                elif cmd == "PASV":
                    # TODO: Tính toán Port thụ động. Ví dụ UDP_DATA_PORT = 9000.
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        # LOGIC: Cấu hình Server sang trạng thái Bị động
                        data_connection_mode = "PASSIVE"

                        # LOGIC 2: Sinh một Port ngẫu nhiên chưa ai dùng (từ 10000 đến 65000)
                        random_port = random.randint(10000, 65000)
                        
                        # Set IP là IP của Server hiện tại, Port là cổng UDP khai báo trong common
                        data_ip = self.host
                        #data_port = UDP_DATA_PORT # Ví dụ: 9000 (ch chắc nên ch bỏ)
                        data_port = random_port
                        
                        # Chuyển đổi định dạng để gửi về Client
                        ip_parts = data_ip.replace('.', ',')
                        p1 = data_port // 256
                        p2 = data_port % 256
                        
                        print(f"[LOG] Passive Mode được kích hoạt. Chờ Client tại: {data_ip}:{data_port}")
                        client_sock.sendall(f"227 Entering Passive Mode ({ip_parts},{p1},{p2}).\r\n".encode('utf-8'))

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

                elif cmd == "DELE": #DELE <filename> (Xóa file khỏi Server)
                    # TODO: Dùng os.remove(arg). Thành công "250 File deleted", lỗi "550 Not found"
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
                    # TODO: Lưu 'arg' vào self.rename_temp. Trả về "350 File action pending."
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
                    # TODO: Dùng os.rename(self.rename_temp, arg). Thành công trả "250 File renamed."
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
                    # TODO: Mở file (đọc nhị phân "rb"). Tính băm: hashlib.md5(f.read()).hexdigest(). 
                    # Trả về: "213 <chuỗi_hash>\r\n"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        if os.path.isfile(arg):
                            try:
                                # Đọc file dưới dạng nhị phân (rb) và cho chạy qua thuật toán mã hóa MD5
                                with open(arg, "rb") as f:
                                    file_bytes = f.read()
                                    file_hash = hashlib.md5(file_bytes).hexdigest()
                                # Trả về chuỗi băm gồm 32 ký tự
                                client_sock.sendall(f"213 {file_hash}\r\n".encode('utf-8'))
                            except Exception:
                                client_sock.sendall(b"450 File unavailable.\r\n")
                        else:
                            client_sock.sendall(b"550 File not found.\r\n")

                elif cmd == "ABOR": #ABOR (Hủy truyền file / Reset cấu hình UDP) 
                    # TODO: Trả về "226 ABOR successful."
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        # Ở chặng này, ta GIẢ LẬP việc ngắt kênh bằng cách reset trạng thái Active/Passive
                        #Cái này phải đợi bên UDP khi merge vào mới hoàn thiện được!
                        data_mode = None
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
        common.rdt_protocol.rdt_send(udp_sock, filename, (target_ip, target_port))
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
        common.rdt_protocol.rdt_receive(udp_sock, save_filename)
        udp_sock.close()

if __name__ == "__main__":
    server = HybridFTPServer()
    server.start()