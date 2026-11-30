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
from common.protocol_common import *


# [FIX-ISSUE-5] Cơ chế Quản lý Khóa File (File Locking System) chống Tranh chấp Tài nguyên (Race Condition):
# Đảm bảo khi 2 client cùng ghi/xóa/đổi tên một file cùng lúc trên server, 
# Lock này sẽ ngăn đè dữ liệu hoặc làm hỏng file.
class FileLockManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._file_locks = {}

    def get_lock(self, file_path):
        norm_path = os.path.abspath(file_path)
        with self._lock:
            if norm_path not in self._file_locks:
                self._file_locks[norm_path] = threading.Lock()
            return self._file_locks[norm_path]


class HybridFTPServer:
    def __init__(self, host="0.0.0.0", port=TCP_CONTROL_PORT):
        self.host = host
        self.port = port 
        # [FIX-ISSUE-5] Khởi tạo bộ quản lý khóa file cho toàn bộ Server
        self.lock_manager = FileLockManager()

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
        rename_temp = None  # Biến tạm để lưu tên file khi dùng lệnh RNFR và RNTO

        # [FIX-ISSUE-1-3] Cấu trúc lưu trữ luồng truyền dữ liệu active hỗ trợ lệnh ngắt ABOR
        active_transfer = {
            "socket": None,
            "abort_event": None,
            "in_progress": False
        }

        def cleanup_transfer():
            nonlocal data_connection_mode, data_ip, data_port

            active_transfer["socket"] = None
            active_transfer["abort_event"] = None
            active_transfer["in_progress"] = False

            data_connection_mode = None
            data_ip = ""
            data_port = 0


        server_root = os.getcwd()
        current_dir = server_root

        def resolve_path(path_arg=""):
            """
            Hàm chuyển đổi đường dẫn ảo FTP (VD: /folder1, subfolder, ../) 
            thành đường dẫn thực tế trên ổ cứng, đồng thời chặn hacker đi ra ngoài server_root.
            """
            if not path_arg or path_arg == ".":
                return current_dir

            # 1. Chuẩn hóa dấu xuyệt
            clean_arg = path_arg.replace("\\", "/")

            # 2. Xử lý đường dẫn bắt đầu bằng "/" (Đường dẫn tuyệt đối ảo trong FTP)
            if clean_arg.startswith("/"):
                # Bỏ dấu "/" ở đầu và nối vào server_root
                relative_part = clean_arg.lstrip("/")
                target = os.path.join(server_root, relative_part)
            else:
                # Đường dẫn tương đối dựa trên current_dir hiện tại
                target = os.path.join(current_dir, clean_arg)

            target = os.path.abspath(target)

            # 3. CHỐT CHẶN BẢO VỆ: Chặn Client leo rào ra khỏi server_root bằng "../../"
            if target != server_root and not target.startswith(server_root + os.sep):
                return None

            return target

        # [THÊM MỚI] Các biến lưu cấu hình truyền tải dữ liệu
        transfer_type = "I"         # Mặc định là I (Binary) - TYPE
        transfer_mode = "S"         # Mặc định là S (Stream) - MODE
        data_connection_mode = None # Sẽ là "ACTIVE" (PORT) hoặc "PASSIVE" (PASV)
        data_ip = ""                # Lưu IP để truyền data (UDP)
        data_port = 0               # Lưu Port để truyền data (UDP)

        # Socket UDP được giữ lại sau PASV.
        # Socket này giữ port mà OS đã cấp cho session.
        passive_udp_sock = None

        while True:
            try:
                # Nhận tối đa 1024 Bytes dữ liệu từ Client gửi sang qua TCP
                data = client_sock.recv(1024).decode('utf-8').strip()
                if not data: 
                    print(f"[SERVER] Client {client_addr} đã ngắt kết nối đột ngột.")
                    break

                # Tách câu lệnh và tham số (Ví dụ: "USER admin" -> cmd = "USER", arg = "admin")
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
                        rel_path = os.path.relpath(current_dir, server_root)
                      
                        # Nếu đang ở gốc -> ftp_path = "/"
                        # Nếu ở thư mục con -> ftp_path = "/folder1/folder2"
                        ftp_path = "/" if rel_path == "." else "/" + rel_path.replace(os.sep, "/")
                        
                        client_sock.sendall(f'257 "{ftp_path}" is current directory.\r\n'.encode("utf-8"))

                elif cmd == "CWD": #chuyển thư mục - Change Working Directory. CWD <path> 
                    # TODO: Dùng try...except với os.chdir(arg). Thành công gửi "250 OK", lỗi gửi "550 Failed"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing path.\r\n")
                    else:
                        target = resolve_path(arg)
                        # Bắt buộc kiểm tra target không phải None và thực sự là thư mục
                        if target and os.path.isdir(target):
                            current_dir = target
                            client_sock.sendall(b"250 Directory successfully changed.\r\n")
                        else:
                            client_sock.sendall(b"550 Failed: Path not found or not a directory.\r\n")

                elif cmd == "CDUP": #chuyển lên thư mục cha - change to parent directory
                    # TODO: Giống CWD nhưng chuyển về thư mục cha: os.chdir(".."). Trả về "200 OK"
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        try:
                            parent = os.path.abspath(os.path.join(current_dir, ".."))

                            # Chặn không cho lùi ra khỏi server_root
                            if parent.startswith(server_root):
                                current_dir = parent
                            else:
                                current_dir = server_root
                            # BỔ SUNG LỆNH NÀY ĐỂ CLIENT KHÔNG BỊ ĐƠ
                            client_sock.sendall(b"200 Directory successfully changed to parent.\r\n")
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
                            path = resolve_path(arg)
                            if path:
                                os.mkdir(path)
                                # FIX LỖI: Tính toán lại đường dẫn ảo FTP để gửi về Client
                                rel_path = os.path.relpath(path, server_root)
                                ftp_path = "/" if rel_path == "." else "/" + rel_path.replace(os.sep, "/")
                                client_sock.sendall(f'257 "{ftp_path}" directory created.\r\n'.encode('utf-8'))
                            else:
                                client_sock.sendall(b"550 Invalid path.\r\n")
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
                            path = resolve_path(arg)
                            if path:
                                # Lưu ý: os.rmdir() CHỈ xóa được thư mục RỖNG. Nếu có file bên trong sẽ sinh lỗi OSError
                                os.rmdir(path)
                                client_sock.sendall(b"250 Directory removed.\r\n")
                            else:
                                client_sock.sendall(b"550 Invalid path.\r\n")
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
                        target_dir = resolve_path(arg) if arg else current_dir
                        if target_dir:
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
                    
                                    # 4. Format chuẩn 4 thành phần: Permissions | Type | Size | Name
                                    response_str += f"{permissions}\t{item_type}\t{size} Bytes\t{item}\r\n"
                    
                                response_str += "226 Directory send OK.\r\n"
                
                                # Gửi toàn bộ 1 cục bự về cho Client
                                client_sock.sendall(response_str.encode('utf-8'))
                            except FileNotFoundError:
                                client_sock.sendall(b"550 Path not found.\r\n")
                            except Exception:
                                client_sock.sendall(b"550 Failed to list directory.\r\n")
                        else:
                            client_sock.sendall(b"550 Invalid path.\r\n")

                elif cmd == "NLST": #NLST [path] (Liệt kê danh sách tên gọn nhẹ - Name List)
                    # TODO: Giống LIST nhưng format ngắn gọn hơn (chỉ tên file).
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        target_dir = resolve_path(arg) if arg else current_dir
                        if target_dir:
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
                        else:
                            client_sock.sendall(b"550 Invalid path.\r\n")

                elif cmd == "STAT": #(Trạng thái server hoặc file)
                    # TODO: Nếu có 'arg', dùng os.path.getsize(arg) trả về thông tin file đó. Không có 'arg' trả về trạng thái server.
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        if arg:
                            path = resolve_path(arg)
                            # Nếu Client gõ có tham số (VD: STAT file.txt) -> Trả về thông tin file đó
                            if path and os.path.exists(path):
                                size = os.path.getsize(path) if os.path.isfile(path) else 0
                                rel_path = os.path.relpath(path, server_root)
                                ftp_path = "/" if rel_path == "." else "/" + rel_path.replace(os.sep, "/")
                                # Trả về text nhiều dòng, bắt đầu bằng 211- và kết thúc bằng 211
                                client_sock.sendall(f"211-Status of {ftp_path}:\r\n Size: {size} Bytes\r\n211 End of status.\r\n".encode('utf-8'))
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
                        path = resolve_path(arg)
                        # Kiểm tra xem tham số truyền vào có phải là 1 file hợp lệ không
                        if path and os.path.isfile(path):
                            size = os.path.getsize(path) # Lấy kích thước (Bytes)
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
                        path = resolve_path(arg)
                        if path and os.path.isfile(path):
                            # Lấy Timestamp (số giây từ 1970) của lần sửa cuối
                            mtime = os.path.getmtime(path)
                            # Ép Format về chuẩn RFC 3659: YYYYMMDDHHMMSS (Ví dụ: 20260806123045)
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

                elif cmd == "PASV":
                    """
                    PASSIVE MODE:

                    - Server tạo UDP socket.
                    - Bind port = 0 để OS tự cấp một port còn trống.
                    - QUAN TRỌNG: Không đóng socket sau khi lấy port.
                    - Giữ socket lại trong passive_udp_sock để tránh port collision.
                    """

                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")

                    else:
                        data_connection_mode = "PASSIVE"

                        # Nếu client gọi PASV lần nữa trước khi transfer,
                        # đóng socket PASV cũ để tránh leak.
                        if passive_udp_sock is not None:
                            try:
                                passive_udp_sock.close()
                            except OSError:
                                pass

                            passive_udp_sock = None

                        try:
                            # ==================================================
                            # Tạo socket UDP và để OS cấp port tự động
                            # ==================================================
                            passive_udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                            passive_udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                            passive_udp_sock.bind((self.host, 0))

                            # Lấy port mà OS vừa cấp
                            data_port = passive_udp_sock.getsockname()[1]

                            # Lấy IP server mà Client đang kết nối tới
                            data_ip = client_sock.getsockname()[0]

                            if data_ip == "0.0.0.0":
                                data_ip = DEFAULT_HOST

                            ip_parts = data_ip.replace('.', ',')

                            p1 = data_port // 256
                            p2 = data_port % 256

                            print(
                                f"[SERVER LOG] Passive Mode được kích hoạt. "
                                f"Giữ UDP socket tại {data_ip}:{data_port}"
                            )

                            client_sock.sendall(
                                f"227 Entering Passive Mode "
                                f"({ip_parts},{p1},{p2}).\r\n".encode('utf-8')
                            )

                        except OSError as e:

                            # Nếu bind thực sự thất bại thì báo nguyên nhân,
                            # KHÔNG fallback sang random.randint().
                            print(
                                f"[SERVER PASV ERROR] Không thể cấp UDP port: "
                                f"{type(e).__name__}: {e}"
                            )

                            if passive_udp_sock is not None:
                                try:
                                    passive_udp_sock.close()
                                except OSError:
                                    pass

                            passive_udp_sock = None
                            data_port = 0
                            data_ip = ""
                            data_connection_mode = None

                            client_sock.sendall(
                                b"425 Can't open passive data connection.\r\n"
                            )

                # --- NHÓM 3: FTP SERVICE (TRUYỀN FILE HYBRID BẰNG UDP RDT) ---
                elif cmd == "RETR":  # RETR <filename> (Download file từ Server về Client)
                    """
                    QUY TRÌNH RETR - PASSIVE MODE:
                    1. Server lấy UDP socket đã được PASV cấp.
                    2. Server gửi TCP 150 cho Client.
                    3. Client tạo UDP socket random và gửi RDT-RETR-HELLO.
                    4. Server recvfrom() HELLO để lấy IP:PORT thật của Client.
                    5. Server chạy rdt_send() tới Client UDP port đó.
                    """

                    path = resolve_path(arg)

                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")

                    elif not path:
                        client_sock.sendall(b"501 Syntax error: Missing filename or invalid path.\r\n")

                    elif not os.path.isfile(path):
                        client_sock.sendall(b"550 File unavailable: File not found.\r\n")

                    else:
                        # Không có data mode thì từ chối ngay, không acquire file lock,
                        # không tạo UDP socket và đặc biệt không gửi TCP 150.
                        if data_connection_mode not in ["ACTIVE", "PASSIVE"]:
                            client_sock.sendall(b"425 Use PORT or PASV before RETR.\r\n")
                            continue
                        file_lock = self.lock_manager.get_lock(path)

                        if not file_lock.acquire(timeout=5.0):
                            client_sock.sendall(b"450 File busy. Lock wait timeout.\r\n")
                            continue

                        # ==========================================================
                        # [FIX-ACTIVE-RETR] Khởi tạo trước để tránh lỗi:
                        # "cannot access local variable 'udp_sock'..."
                        # ==========================================================
                        udp_sock = None
                        target_host = None
                        target_p = None
                        # ==========================================================
                        # [PHASE 2 - FIX RETR] Lấy socket UDP mà PASV đã cấp
                        # ==========================================================
                        if data_connection_mode == "PASSIVE":
                            if passive_udp_sock is None:
                                file_lock.release()
                                client_sock.sendall(b"425 Use PASV before RETR.\r\n")
                                continue

                            udp_sock = passive_udp_sock
                            passive_udp_sock = None

                        elif data_connection_mode == "ACTIVE":
                            # ==========================================================
                            # [PHASE 5 - ACTIVE MODE]
                            # Client đã gửi PORT <h1,h2,h3,h4,p1,p2>.
                            # data_ip:data_port chính là UDP endpoint của CLIENT.
                            #
                            # RETR:
                            #   Server = UDP sender
                            #   Client = UDP receiver
                            #
                            # Server KHÔNG bind vào data_port vì data_port thuộc CLIENT.
                            # Server chỉ cần một UDP socket để gửi tới endpoint đó.
                            # ==========================================================
                            if not data_ip or not data_port:
                                file_lock.release()
                                client_sock.sendall(b"425 Use PORT before RETR.\r\n")
                                continue

                            # Tạo UDP socket của SERVER
                            udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                            udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

                            target_host = data_ip
                            target_p = data_port

                            print(
                                f"[SERVER UDP] Active RETR: "
                                f"-> {target_host}:{target_p}"
                            )

                        else:
                            file_lock.release()
                            client_sock.sendall(b"425 Use PASV before RETR.\r\n")
                            continue

                        abort_evt = threading.Event()
                        active_transfer["socket"] = udp_sock
                        active_transfer["abort_event"] = abort_evt
                        active_transfer["in_progress"] = True

                        try:
                            # ==========================================================
                            # [FIX-RETR-DEADLOCK]
                            # PHẢI gửi 150 TRƯỚC khi recvfrom().
                            #
                            # Nếu recvfrom() đặt trước 150:
                            # Server chờ HELLO -> Client chờ 150 -> DEADLOCK.
                            # ==========================================================
                            client_sock.sendall(b"150 Opening Data Connection for RETR.\r\n")

                            print(f"[SERVER UDP] Đang chờ Client xác nhận UDP endpoint cho RETR...")

                            def server_retr_worker():
                                nonlocal data_connection_mode, data_ip, data_port

                                try:
                                    if data_connection_mode == "PASSIVE":
                                        # ==================================================
                                        # [PHASE 2 - FIX RANDOM PORT]
                                        # Client đã bind port random bằng bind(("", 0))
                                        # và gửi HELLO tới UDP socket PASV của Server.
                                        #
                                        # recvfrom() trả về:
                                        # client_udp_addr = (Client_IP, Client_RANDOM_PORT)
                                        # ==================================================
                                        udp_sock.settimeout(5.0)

                                        hello_data, client_udp_addr = udp_sock.recvfrom(1024)

                                        if hello_data != b"RDT-RETR-HELLO":
                                            print("[SERVER UDP RETR] HELLO không hợp lệ.")
                                            client_sock.sendall(b"425 Invalid RETR data handshake.\r\n")
                                            return

                                        target_host = client_udp_addr[0]
                                        target_p = client_udp_addr[1]
                                        
                                        print(f"[SERVER UDP] Nhận RETR HELLO từ Client {target_host}:{target_p}")
                                    
                                    elif data_connection_mode == "ACTIVE":
                                        # ==================================================
                                        # [FIX-ACTIVE-RETR]
                                        # ACTIVE:
                                        # Client đã gửi PORT <h1,h2,h3,h4,p1,p2>.
                                        # data_ip:data_port chính là UDP endpoint của Client.
                                        #
                                        # Không recvfrom() HELLO ở Active Mode.
                                        # Server chỉ cần gửi trực tiếp tới endpoint này.
                                        # ==================================================
                                        if not data_ip or not data_port:
                                            print("[SERVER UDP RETR] Active mode chưa có UDP endpoint.")
                                            client_sock.sendall(b"425 Use PORT before RETR.\r\n")
                                            return

                                        target_host = data_ip
                                        target_p = data_port

                                        print(f"[SERVER UDP] Active RETR target: {target_host}:{target_p}")


                                    # ======================================================
                                    # [PHASE 5 TODO - ACTIVE MODE]
                                    # target_host và target_p đã được lấy từ PORT ở trên.
                                    # ======================================================

                                    print(f"[SERVER UDP] Bắt đầu gửi file '{path}' tới Client {target_host}:{target_p}...")

                                    success = rdt_send(udp_sock, path, (target_host, target_p), role="SERVER", abort_event=abort_evt)

                                    if success and not abort_evt.is_set():
                                        server_hash = calculate_file_md5(path)
                                        client_sock.sendall(f"226 Transfer complete. MD5 {server_hash}\r\n".encode('utf-8'))

                                    elif abort_evt.is_set():
                                        pass

                                    else:
                                        client_sock.sendall(b"425 Transfer failed.\r\n")

                                except socket.timeout:
                                    print("[SERVER UDP RETR] Timeout chờ RETR HELLO từ Client.")
                                    if not abort_evt.is_set():
                                        client_sock.sendall(b"425 RETR data connection timeout.\r\n")

                                except OSError as e:
                                    if not abort_evt.is_set():
                                        print(f"[SERVER UDP RETR ERROR] {e}")
                                        client_sock.sendall(b"425 Transfer failed.\r\n")

                                finally:
                                    file_lock.release()

                                    try:
                                        udp_sock.close()
                                    except OSError:
                                        pass

                                    cleanup_transfer()

                            # [FIX-ABOR] Worker chạy ngầm, TCP thread vẫn rảnh để nhận ABOR.
                            threading.Thread(target=server_retr_worker, daemon=True).start()

                        except Exception as e:
                            print(f"[SERVER UDP RETR ERROR] {e}")
                            client_sock.sendall(b"425 Can't open data connection.\r\n")

                            try:
                                udp_sock.close()
                            except OSError:
                                pass

                            file_lock.release()
                            cleanup_transfer()

                elif cmd == "STOR": # STOR <filename> (Upload file từ Client lên Server)
                    """
                    QUY TRÌNH HYBRID FTP UPLOAD (STOR):
                    1. [FIX-ISSUE-5] Lấy Lock file để tránh 2 Client cùng ghi đè đứt đoạn file.
                    2. [PHASE 2] Dùng UDP socket đã được PASV cấp và giữ lại.
                    3. [FIX-ISSUE-1-3] Nhận file qua UDP RDT hỗ trợ cờ ngắt ABOR.
                    """
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        save_path = resolve_path(arg)
                        if save_path:
                            # Không có data mode thì từ chối ngay, không acquire file lock,
                            # không tạo UDP socket và đặc biệt không gửi TCP 150.
                            if data_connection_mode not in ["ACTIVE", "PASSIVE"]:
                                client_sock.sendall(b"425 Use PORT or PASV before STOR.\r\n")
                                continue

                            file_lock = self.lock_manager.get_lock(save_path)
                            if not file_lock.acquire(timeout=5.0):
                                client_sock.sendall(b"450 File busy. Lock wait timeout.\r\n")
                                continue

                            # [PHASE 2] Lấy UDP socket cho Passive Mode
                            if data_connection_mode == "PASSIVE":
                                if passive_udp_sock is None:
                                    file_lock.release()
                                    client_sock.sendall(b"425 Use PASV before STOR.\r\n")
                                    continue

                                udp_sock = passive_udp_sock
                                passive_udp_sock = None
                                listen_p = data_port

                            elif data_connection_mode == "ACTIVE":
                                # ==========================================================
                                # [PHASE 5 - ACTIVE MODE / STOR]
                                # Client đã gửi PORT -> data_ip:data_port là UDP endpoint
                                # của CLIENT, KHÔNG phải port để Server bind().
                                #
                                # STOR:
                                #   Client = UDP sender
                                #   Server = UDP receiver
                                #
                                # Server phải tạo một UDP socket riêng để nhận file.
                                # Bind port 0 để OS tự cấp một port còn trống.
                                # Sau đó báo port này cho Client qua TCP.
                                # ==========================================================
                                udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                                udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                                udp_sock.bind((self.host, 0))

                                listen_p = udp_sock.getsockname()[1]

                                print(f"[SERVER UDP] Active STOR sẽ nhận tại {self.host}:{listen_p}")

                                # [PHASE 5] Client cần biết UDP endpoint này để gửi RDT.
                                # Client sẽ xử lý response 150 có chứa SERVER-UDP-PORT.

                            else:
                                listen_p = UDP_DATA_PORT
                                udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                                udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                                udp_sock.bind((self.host, listen_p))

                            abort_evt = threading.Event()
                            active_transfer["socket"] = udp_sock
                            active_transfer["abort_event"] = abort_evt
                            active_transfer["in_progress"] = True

                            try:
                                if data_connection_mode == "ACTIVE":

                                    # [FIX-PHASE-5 ACTIVE STOR]
                                    # self.host = "0.0.0.0" chỉ dùng để bind/listen, KHÔNG phải IP đích.
                                    # Lấy IP thật của Server trên interface đang kết nối với Client.
                                    server_udp_host = client_sock.getsockname()[0]

                                    client_sock.sendall(
                                        f"150 Opening Data Connection for STOR; "
                                        f"Server UDP endpoint {server_udp_host}:{listen_p}.\r\n".encode("utf-8")
                                    )
                                else:
                                    client_sock.sendall(b"150 Opening Data Connection for STOR.\r\n")
                                print(f"[SERVER UDP] Đang lắng nghe nhận file '{save_path}' ở cổng UDP {listen_p}...")

                                def server_stor_worker():
                                    nonlocal data_connection_mode, data_ip, data_port
                                    try:
                                        success = rdt_receive(udp_sock, save_path, append=False, role="SERVER", abort_event=abort_evt)
                                        if success and not abort_evt.is_set():
                                            server_hash = calculate_file_md5(save_path)
                                            client_sock.sendall(f"226 Transfer complete. MD5 {server_hash}\r\n".encode('utf-8'))
                                        elif abort_evt.is_set():
                                            if os.path.exists(save_path):
                                                try:
                                                    os.remove(save_path)
                                                    print(f"[SERVER] Đã xóa file dang dở do ABOR: {save_path}")
                                                except Exception:
                                                    pass
                                        else:
                                            client_sock.sendall(b"425 Transfer failed or timed out.\r\n")
                                    finally:
                                        file_lock.release()
                                        try:
                                            udp_sock.close()
                                        except OSError:
                                            pass
                                        cleanup_transfer()

                                threading.Thread(target=server_stor_worker, daemon=True).start()

                            except Exception as e:
                                print(f"[SERVER UDP STOR ERROR] {e}")
                                client_sock.sendall(b"425 Can't open data connection.\r\n")
                                try:
                                    udp_sock.close()
                                except OSError:
                                    pass
                                file_lock.release()
                                cleanup_transfer()
                        else:
                            client_sock.sendall(b"550 Invalid path.\r\n")
        
                elif cmd == "STOU": # STOU (Store Unique - Upload file với tên tự sinh độc nhất)
                    """
                    CƠ CHẾ STOU (STORE UNIQUE):
                    - Server tự động tạo tên file duy nhất.
                    - [PHASE 2] Nếu dùng PASV, sử dụng chính UDP socket đã được PASV cấp.
                    - [FIX-ABOR] RDT chạy trong worker thread để TCP control channel vẫn nhận được ABOR.
                    """
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                        if data_connection_mode not in ["ACTIVE", "PASSIVE"]:
                            client_sock.sendall(b"425 Use PORT or PASV first.\r\n")
                            continue

                        unique_filename = f"upload_{int(time.time())}_{random.randint(1000, 9999)}.dat"
                        path = resolve_path(unique_filename)

                        file_lock = self.lock_manager.get_lock(path)
                        file_lock.acquire()

                        # [PHASE 2] Lấy UDP socket cho Passive Mode
                        if data_connection_mode == "PASSIVE":
                            if passive_udp_sock is None:
                                file_lock.release()
                                client_sock.sendall(b"425 Use PASV before STOU.\r\n")
                                continue

                            udp_sock = passive_udp_sock
                            passive_udp_sock = None
                            listen_p = data_port

                        elif data_connection_mode == "ACTIVE":
                             # Active Mode: Server KHÔNG bind UDP_DATA_PORT để nhận.
                             # Client đã PORT IP:PORT của chính nó -> Server sẽ gửi tới endpoint đó.
                             # Tạo UDP socket riêng cho RDT sender.
                             udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                             udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                             udp_sock.bind((self.host, 0))

                             listen_p = udp_sock.getsockname()[1]

                        else:
                            # Giữ behavior cũ nếu chưa gọi PASV/PORT
                            listen_p = UDP_DATA_PORT
                            udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                            udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                            udp_sock.bind((self.host, listen_p))

                        abort_evt = threading.Event()
                        active_transfer["socket"] = udp_sock
                        active_transfer["abort_event"] = abort_evt
                        active_transfer["in_progress"] = True

                        try:
                            if data_connection_mode == "ACTIVE":
                                # [FIX-PHASE-5 ACTIVE STOU]
                                server_udp_host = client_sock.getsockname()[0]
                                client_sock.sendall(
                                    f"150 File status okay; about to open data connection for "
                                    f"{unique_filename}; Server UDP endpoint {server_udp_host}:{listen_p}.\r\n".encode("utf-8")
                                )
                            else:
                                client_sock.sendall(
                                    f"150 File status okay; about to open data connection for {unique_filename}.\r\n".encode("utf-8")
                                )
                            print(f"[SERVER UDP] Đang lắng nghe nhận file độc nhất '{path}' ở cổng UDP {listen_p}...")

                            def server_stou_worker():
                                nonlocal data_connection_mode, data_ip, data_port
                                try:
                                    success = rdt_receive(udp_sock, path, append=False, role="SERVER", abort_event=abort_evt)
                                    if success and not abort_evt.is_set():
                                        server_hash = calculate_file_md5(path)
                                        client_sock.sendall(f"226 Transfer complete. Unique file created: {unique_filename}. MD5 {server_hash}\r\n".encode('utf-8'))
                                    elif abort_evt.is_set():
                                        if os.path.exists(path):
                                            try:
                                                os.remove(path)
                                                print(f"[SERVER] Đã xóa file dang dở do ABOR: {path}")
                                            except Exception:
                                                pass
                                    else:
                                        client_sock.sendall(b"425 Transfer failed or timed out.\r\n")
                                finally:
                                    file_lock.release()
                                    try:
                                        udp_sock.close()
                                    except OSError:
                                        pass
                                    cleanup_transfer()

                            threading.Thread(target=server_stou_worker, daemon=True).start()

                        except Exception as e:
                            print(f"[SERVER UDP STOU ERROR] {e}")
                            client_sock.sendall(b"425 Can't open data connection.\r\n")
                            try:
                                udp_sock.close()
                            except OSError:
                                pass
                            file_lock.release()
                            cleanup_transfer()

                elif cmd == "APPE": # APPE <filename> (Nối tiếp dữ liệu vào file có sẵn)
                    """
                    CƠ CHẾ APPE (APPEND FILE):
                    - Giống STOR nhưng Server ghi dữ liệu ở chế độ append binary.
                    - [PHASE 2] Nếu dùng PASV, sử dụng chính UDP socket đã được PASV cấp.
                    - [FIX-ABOR] RDT chạy trong worker thread để TCP control channel vẫn nhận được ABOR.
                    """
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        path = resolve_path(arg)
                        if path:
                            if data_connection_mode not in ["ACTIVE", "PASSIVE"]:
                                client_sock.sendall(b"425 Use PORT or PASV first.\r\n")
                                continue
                            file_lock = self.lock_manager.get_lock(path)
                            if not file_lock.acquire(timeout=5.0):
                                client_sock.sendall(b"450 File busy. Lock wait timeout.\r\n")
                                continue

                            # [PHASE 2] Lấy UDP socket cho Passive Mode
                            if data_connection_mode == "PASSIVE":
                                if passive_udp_sock is None:
                                    file_lock.release()
                                    client_sock.sendall(b"425 Use PASV before APPE.\r\n")
                                    continue

                                udp_sock = passive_udp_sock
                                passive_udp_sock = None
                                listen_p = data_port

                            elif data_connection_mode == "ACTIVE":
                                udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                                udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                                udp_sock.bind((self.host, 0))
                                listen_p = udp_sock.getsockname()[1]

                            else:
                                listen_p = UDP_DATA_PORT
                                udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                                udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                                udp_sock.bind((self.host, listen_p))

                            abort_evt = threading.Event()
                            active_transfer["socket"] = udp_sock
                            active_transfer["abort_event"] = abort_evt
                            active_transfer["in_progress"] = True

                            try:
                                if data_connection_mode == "ACTIVE":
                                    server_udp_host = client_sock.getsockname()[0]
                                    client_sock.sendall(
                                        f"150 Opening Data Connection for APPE; Server UDP endpoint {server_udp_host}:{listen_p}.\r\n".encode('utf-8')
                                    )
                                else:
                                    client_sock.sendall(b"150 Opening Data Connection for APPE.\r\n")
                                print(f"[SERVER UDP] Đang lắng nghe nhận dữ liệu nối (append) vào file '{path}' ở cổng UDP {listen_p}...")

                                def server_appe_worker():
                                    nonlocal data_connection_mode, data_ip, data_port
                                    try:
                                        success = rdt_receive(udp_sock, path, append=True, role="SERVER", abort_event=abort_evt)
                                        if success and not abort_evt.is_set():
                                            server_hash = calculate_file_md5(path)
                                            client_sock.sendall(f"226 Transfer complete. Data appended. MD5 {server_hash}\r\n".encode('utf-8'))
                                        elif abort_evt.is_set():
                                            if os.path.exists(path):
                                                try:
                                                    os.remove(path)
                                                    print(f"[SERVER] Đã xóa file dang dở do ABOR: {path}")
                                                except Exception:
                                                    pass
                                        else:
                                            client_sock.sendall(b"425 Transfer failed or timed out.\r\n")
                                    finally:
                                        file_lock.release()
                                        try:
                                            udp_sock.close()
                                        except OSError:
                                            pass
                                        cleanup_transfer()

                                threading.Thread(target=server_appe_worker, daemon=True).start()

                            except Exception as e:
                                print(f"[SERVER UDP APPE ERROR] {e}")
                                client_sock.sendall(b"425 Can't open data connection.\r\n")
                                try:
                                    udp_sock.close()
                                except OSError:
                                    pass
                                file_lock.release()
                                cleanup_transfer()
                        else:
                            client_sock.sendall(b"550 Invalid path.\r\n")

                elif cmd == "DELE": #DELE <filename> (Xóa file khỏi Server)
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        path = resolve_path(arg)
                        if path and os.path.isfile(path):
                            # [FIX-ISSUE-5] Lấy Lock file trước khi xóa
                            file_lock = self.lock_manager.get_lock(path)
                            if not file_lock.acquire(blocking=False):
                                client_sock.sendall(b"450 File busy. Locked by another session.\r\n")
                            else:
                                try:
                                    os.remove(path)
                                    client_sock.sendall(b"250 Requested file action OK, file deleted.\r\n")
                                except Exception:
                                    client_sock.sendall(b"450 File unavailable (e.g., file busy).\r\n")
                                finally:
                                    file_lock.release()
                        else:
                            client_sock.sendall(b"550 File not found or invalid path.\r\n")

                elif cmd == "RNFR": #RNFR <oldname> (rename from...)
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        path = resolve_path(arg)
                        if path and os.path.exists(path):
                            rename_temp = path
                            client_sock.sendall(b"350 Requested file action pending RNTO.\r\n")
                        else:
                            client_sock.sendall(b"550 File not found or invalid path.\r\n")

                elif cmd == "RNTO": #RNTO <newname> (rename to ...)
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    elif not rename_temp:
                        client_sock.sendall(b"503 Bad sequence of commands (RNFR required first).\r\n")
                    else:
                        path = resolve_path(arg)
                        if path:
                            # [FIX-ISSUE-5] Lấy Lock file gốc trước khi tiến hành đổi tên
                            file_lock = self.lock_manager.get_lock(rename_temp)
                            if not file_lock.acquire(blocking=False):
                                client_sock.sendall(b"450 File busy. Cannot rename locked file.\r\n")
                            else:
                                try:
                                    os.rename(rename_temp, path) 
                                    rename_temp = None
                                    client_sock.sendall(b"250 Requested file action OK, file renamed.\r\n")
                                except Exception:
                                    client_sock.sendall(b"550 Rename failed.\r\n")
                                    rename_temp = None
                                finally:
                                    file_lock.release()
                        else:
                            client_sock.sendall(b"550 Invalid target path.\r\n")

                elif cmd == "HASH": #HASH <filename> (Kiểm tra toàn vẹn file bằng MD5/SHA256)
                    if not logged_in:
                        client_sock.sendall(b"530 Please login first.\r\n")
                    elif not arg:
                        client_sock.sendall(b"501 Syntax error: Missing filename.\r\n")
                    else:
                        path = resolve_path(arg)
                        if path and os.path.isfile(path):
                            try:
                                with open(path, "rb") as f:
                                    file_bytes = f.read()
                                    file_hash = hashlib.md5(file_bytes).hexdigest()
                                client_sock.sendall(f"213 {file_hash}\r\n".encode('utf-8'))
                            except Exception:
                                client_sock.sendall(b"450 File unavailable.\r\n")
                        else:
                            client_sock.sendall(b"550 File not found or invalid path.\r\n")

                elif cmd == "ABOR": # ABOR (Hủy truyền file / Reset cấu hình UDP Data Channel)
                    """
                    CƠ CHẾ ABOR (ABORT DATA CHANNEL):
                    - [FIX-ISSUE-1-3] Đặt cờ ngắt abort_event và đóng socket UDP của phiên đang truyền ngay lập tức.
                    - Trả về mã TCP 226/426 theo chuẩn RFC 959.
                    """
                    if not logged_in:
                       client_sock.sendall(b"530 Please login first.\r\n")
                    else:
                       if active_transfer["in_progress"] and active_transfer["abort_event"]:
                           print(f"[SERVER LOG {client_addr}] Nhận lệnh ABOR. Đang hủy luồng truyền dữ liệu...")
                           active_transfer["abort_event"].set()
                           if active_transfer["socket"]:
                               try:
                                   active_transfer["socket"].close()
                               except OSError:
                                   pass
                           client_sock.sendall(b"426 Data transfer aborted.\r\n")
                       else:
                           data_connection_mode = None
                           data_ip = ""
                           data_port = 0
                           client_sock.sendall(b"225 No transfer in progress. Data channel state reset.\r\n")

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
                print(e)
                break
        client_sock.close()

    # ==========================================================
    # KHUNG RDT UDP DÀNH CHO THÀNH VIÊN B (CẦN IMPLEMENT STOP-AND-WAIT)
    # ==========================================================
    def send_file_udp_rdt(self, filename, target_ip, target_port):
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            rdt_send(udp_sock, filename, (target_ip, target_port), role="SERVER")
        finally:
            udp_sock.close()

    def receive_file_udp_rdt(self, save_filename, listen_port=UDP_DATA_PORT, append=False):
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            udp_sock.bind((self.host, listen_port))
            rdt_receive(udp_sock, save_filename, append=append, role="SERVER")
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