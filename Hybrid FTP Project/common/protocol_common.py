import struct
import socket
import time
import os
import hashlib

# ==========================================
# HẰNG SỐ CẤU HÌNH HỆ THỐNG
# ==========================================
DEFAULT_HOST = "127.0.0.1"
TCP_CONTROL_PORT = 8080
UDP_DATA_PORT = 9000
BUFFER_SIZE = 1024  # Kích thước tối đa của mỗi đoạn dữ liệu (payload)
TIMEOUT_SEC = 1.0   # Thời gian chờ phản hồi ACK (cho RDT)

class UDPCustomHeader:
    """
    Lớp định nghĩa cấu trúc của UDP Custom Header cho cơ chế RDT.
    Quy ước cờ (Flags): 0 = Dữ liệu (DATA), 1 = Báo nhận (ACK), 2 = Kết thúc (FIN)
    """
    
    # '!I I I B H' là định dạng đóng gói của module struct:
    # '!' : Network byte order (Quy chuẩn truyền mạng để Client/Server không bị ngược byte)
    # 'I' : Unsigned int (4 bytes) - Dành cho Sequence No.
    # 'I' : Unsigned int (4 bytes) - Dành cho ACK No.
    # 'I' : Unsigned int (4 bytes) - Dành cho Checksum (Ví dụ dùng CRC32)
    # 'B' : Unsigned char (1 byte) - Dành cho Flags
    # 'H' : Unsigned short (2 bytes)- Dành cho Payload Length
    # Tổng kích thước Header: 4 + 4 + 4 + 1 + 2 = 15 bytes.

    HEADER_FORMAT = '!I I I B H'
    HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

    def __init__(self, seq_num= 0, ack_num= 0, checksum= 0, flags= 0, payload_length= 0):
        self.seq_num = seq_num
        self.ack_num = ack_num
        self.checksum = checksum
        self.flags = flags
        self.payload_length = payload_length

    def pack(self):
        """
        Đóng gói các thuộc tính của Header thành chuỗi byte (bytes object) để gửi qua socket.
        """
        return struct.pack(
            self.HEADER_FORMAT,
            self.seq_num,
            self.ack_num,
            self.checksum,
            self.flags,
            self.payload_length
        )

    @classmethod
    def unpack(cls, header_bytes):
        """
        Giải nén chuỗi byte nhận được từ socket ngược lại thành đối tượng UDPCustomHeader.
        """
        if len(header_bytes) != cls.HEADER_SIZE:
            raise ValueError("Kích thước header không hợp lệ!")

        unpacked_data = struct.unpack(cls.HEADER_FORMAT, header_bytes)
        return cls(
            seq_num = unpacked_data[0],
            ack_num = unpacked_data[1],
            checksum = unpacked_data[2],
            flags = unpacked_data[3],
            payload_length = unpacked_data[4]
        )


def calculate_checksum(data: bytes) -> int:
    """Hàm tính checksum để kiểm tra lỗi gói tin (Đã code sẵn)"""
    if len(data) % 2 == 1:
        data += b'\x00'
    checksum = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) + data[i+1]
        checksum += word
        checksum = (checksum & 0xffff) + (checksum >> 16)
    return ~checksum & 0xffff


def setup_udp_socket(sock):
    """
    # [FIX-WINERROR-10054] Cấu hình UDP Socket chống sập ứng dụng trên Windows:
    # Phía nhận trả về ICMP Port Unreachable khi cổng UDP đóng.
    # Windows Winsock mặc định ném ra exception [WinError 10054] ở lần recvfrom() kế tiếp.
    # Thiết lập ioctl SIO_UDP_CONNRESET = False để báo OS bỏ qua gói ICMP này.
    """
    if hasattr(socket, "SIO_UDP_CONNRESET"):
        try:
            sock.ioctl(socket.SIO_UDP_CONNRESET, False)
        except Exception:
            pass


def rdt_send(sock, file_path, dest_addr, role="SENDER", abort_event=None):
    """
    ========================================================================================
    CƠ CHẾ RDT SENDER (BÊN GỬI UDP STOP-AND-WAIT):
    ----------------------------------------------------------------------------------------
    1. Đọc từng khối dữ liệu 1024 bytes (chunk) từ file.
    2. Đóng gói Header (seq_num, checksum, flags=0 [DATA], payload_length).
    3. Vòng lặp Retransmission (Stop-and-Wait):
       - Gửi gói tin qua UDP bằng `sock.sendto()`.
       - Chờ nhận ACK từ bên nhận qua `sock.recvfrom()`.
       - Nếu nhận đúng ACK (flags=1 và ack_num == seq_num): Thoát vòng lặp chờ.
       - Nếu Timeout (quá 2 giây không nhận được ACK): Văng vào `except socket.timeout`,
         giữ nguyên `seq_num` và gửi lại (Retransmit) chính gói tin đó.
    4. CHÚ Ý VỀ LOGIC: `seq_num` CHỈ ĐƯỢC TĂNG sau khi đã nhận thành công ACK chuẩn.
    5. Kết thúc file: Gửi gói tin điều khiển FIN (flags=2, payload_length=0) và chờ ACK FIN.
    ========================================================================================
    """
    # [FIX-WINERROR-10054] Bật cấu hình chống sập UDP socket trên Windows
    setup_udp_socket(sock)

    # 1. Kiểm tra xem file có tồn tại không
    if not os.path.exists(file_path):
        print(f"Lỗi: Không tìm thấy file {file_path}")
        return False

    # 2. BẬT ĐỒNG HỒ ĐẾM NGƯỢC TIMEOUT (2.0 giây)
    sock.settimeout(2.0)

    seq_num = 0 # Bắt đầu đánh số byte từ 0

    # 3. Mở file ở chế độ đọc nhị phân (rb)
    with open(file_path, 'rb') as f:
        while True:
            # [FIX-ISSUE-1-3] Kiểm tra cờ ngắt ABOR để hủy truyền file ngay lập tức
            if abort_event and abort_event.is_set():
                print(f"[{role}] Chuyển file bị hủy bởi cờ ABOR!")
                return False

            chunk = f.read(1024)

            # Nếu không còn dữ liệu (đã đọc hết file) thì thoát vòng lặp gửi dữ liệu
            if not chunk:
                break

            payload_len = len(chunk)
            # 4. CHẾ TẠO GÓI TIN DATA (Header 15 bytes + Dữ liệu file 1024 bytes)
            checksum_value = calculate_checksum(chunk)
            header = UDPCustomHeader(flags=0, seq_num=seq_num, payload_length=payload_len, checksum=checksum_value)

            # Gộp Header (bytes) và Payload thành gói packet hoàn chỉnh gửi qua mạng
            packet = header.pack() + chunk

            ack_received = False
            expected_ack = seq_num + payload_len

            # VÒNG LẶP STOP-AND-WAIT: Gửi gói và dừng chờ ACK
            while not ack_received:
                # [FIX-ISSUE-1-3] Kiểm tra cờ ABOR trước mỗi lượt chờ ACK
                if abort_event and abort_event.is_set():
                    print(f"[{role}] Chuyển file bị hủy bởi cờ ABOR!")
                    return False

                try:
                    # Bóp cò: Bắn gói tin UDP sang địa chỉ nhận (dest_addr)
                    sock.sendto(packet, dest_addr)
                    print(f"[{role}] Sending Seq: {seq_num}, {payload_len} bytes")

                    # Đứng chờ phản hồi ACK từ bên nhận
                    raw_ack_packet, _ = sock.recvfrom(1024)

                    # Kiểm tra gói ACK nhận được có hợp lệ không (đủ 15 bytes header)
                    if len(raw_ack_packet) >= UDPCustomHeader.HEADER_SIZE:
                        header_bytes = raw_ack_packet[:UDPCustomHeader.HEADER_SIZE]
                        ack_header = UDPCustomHeader.unpack(header_bytes)
                        
                        # XÁC NHẬN ACK CHUẨN: Cờ là ACK (flags=1) VÀ ack_num khớp đúng với expected_ack
                        if ack_header.flags == 1 and ack_header.ack_num == expected_ack:
                            print(f"[{role}] Receiving ACK: {ack_header.ack_num}")
                            ack_received = True  # Nhận ACK thành công -> Thoát vòng lặp retry
                        else:
                            print(f"[{role}] Invalid ACK (expected: {expected_ack}, got: {ack_header.ack_num}). Retrying...")
                            
                except socket.timeout:
                    # KÍCH HOẠT CƠ CHẾ LẶP TRUYỀN LẠI (RETRANSMISSION ON TIMEOUT)
                    print(f"[{role}] Timeout! Retransmit Seq: {seq_num}")
                except OSError as e:
                    # Socket bị đóng do lệnh ABOR -> đây là hành vi bình thường
                    if abort_event and abort_event.is_set():
                        print(f"[{role}] Transfer aborted by user.")
                    else:
                        print(f"[{role}] Socket closed or error during send: {e}")
                    return False
            
            # [LƯU Ý LOGIC] CHỈ TĂNG seq_num SAU KHI ĐÃ XÁC NHẬN ACK THÀNH CÔNG CHO GÓI NÀY!
            seq_num += payload_len

    # === GIAO THỨC KẾT THÚC TRUYỀN (FIN HANDSHAKE) ===
    print(f"[{role}] Sending FIN...")
    fin_checksum = calculate_checksum(b'')
    fin_header = UDPCustomHeader(flags=2, seq_num=seq_num, payload_length=0, checksum=fin_checksum)
    fin_packet = fin_header.pack()
    
    fin_ack_received = False
    fin_retries = 0
    while not fin_ack_received and fin_retries < 5:
        if abort_event and abort_event.is_set():
            print(f"[{role}] ABOR detected during FIN handshake.")
            return False
        try:
            sock.sendto(fin_packet, dest_addr)
            raw_ack, _ = sock.recvfrom(1024)
            
            if len(raw_ack) >= UDPCustomHeader.HEADER_SIZE:
                ack_header = UDPCustomHeader.unpack(raw_ack[:UDPCustomHeader.HEADER_SIZE])
                if ack_header.flags == 1 and ack_header.ack_num == seq_num:
                    print(f"[{role}] Receiving ACK for FIN. Transfer complete.")
                    fin_ack_received = True
        except socket.timeout:
            fin_retries += 1
            print(f"[{role}] Timeout! Retransmit FIN ({fin_retries}/5)...")
        except OSError:
            return False

    print(f"[{role}] Transfer completed successfully!")
    try:
        sock.settimeout(None)
    except OSError:
        pass
    return True


def rdt_receive(sock, save_path, append=False, role="RECEIVER", abort_event=None):
    """
    ========================================================================================
    CƠ CHẾ RDT RECEIVER (BÊN NHẬN UDP STOP-AND-WAIT):
    ----------------------------------------------------------------------------------------
    1. Duy trì `expected_seq_num` khởi tạo từ 0.
    2. Vòng lặp chờ nhận gói tin qua `sock.recvfrom()`:
       - Tách Header 15 bytes và Payload.
       - Tính toán lại Checksum cho Payload, so sánh với `header.checksum`.
         Nếu sai Checksum -> Phát hiện gói bị lỗi trên đường truyền -> Bỏ qua.
       - Kiểm tra Cờ FIN (`flags == 2`): Nếu là FIN -> Gửi ACK đáp lễ rồi đóng file thoát lặp.
       - Kiểm tra Số Sequence (`seq_num == expected_seq_num`):
         + Nếu KHỚP: Ghi payload vào ổ cứng (`f.write`), tăng `expected_seq_num += len(payload)`.
         + Nếu TRÙNG LẶP (`seq_num < expected_seq_num`): Bỏ qua không ghi trùng vào file.
       - LUÔN LUÔN gửi trả ACK (`ack_num = expected_seq_num`) về cho bên gửi.
    3. Hỗ trợ 2 chế độ ghi file: `append=False` (ghi mới 'wb' cho STOR/RETR) và `append=True` (ghi nối 'ab' cho APPE).
    ========================================================================================
    """
    # [FIX-WINERROR-10054] Gọi cấu hình vô hiệu hóa WinError 10054 trên Windows OS
    setup_udp_socket(sock)
    
    # [FIX-ISSUE-1-3] Đặt timeout cho Socket Receiver (12.0 giây) để tránh timeout non khi sender đang retransmit trên mạng chậm
    sock.settimeout(12.0)

    expected_seq_num = 0  # Luôn mong đợi byte 0 đầu tiên
    
    mode_str = 'ab' if append else 'wb'
    print(f"[{role}] Listening for file: {save_path} (mode: {mode_str})")
    
    success = False
    # Mở file ở chế độ Ghi Nhị Phân (wb) hoặc Nối Nhị Phân (ab)
    with open(save_path, mode_str) as f:
        while True:
            # [FIX-ISSUE-1-3] Kiểm tra cờ ngắt ABOR
            if abort_event and abort_event.is_set():
                print(f"[{role}] Nhận file bị hủy bởi cờ ABOR!")
                break

            try:
                # 1. BẮT GÓI TIN TỪ MẠNG 
                raw_packet, sender_addr = sock.recvfrom(2048)
            except socket.timeout:
                print(f"[{role}] Timeout waiting for data. Closing receive channel.")
                break
            except OSError as e:
                # Socket bị đóng do lệnh ABOR -> đây là hành vi bình thường
                if abort_event and abort_event.is_set():
                    print(f"[{role}] Transfer aborted by user.")
                else:
                    print(f"[{role}] Socket closed or error during send: {e}")
                break
            
            # Đảm bảo gói tin không bị vỡ và đủ chứa Header 15 bytes
            if len(raw_packet) < UDPCustomHeader.HEADER_SIZE:
                continue
                
            # 15 bytes đầu đưa cho hàm unpack, phần còn lại là Dữ liệu payload
            header_bytes = raw_packet[:UDPCustomHeader.HEADER_SIZE]
            payload = raw_packet[UDPCustomHeader.HEADER_SIZE:]
            
            # Tính toán checksum của payload nhận được để kiểm tra lỗi kênh truyền
            calculated_checksum = calculate_checksum(payload)
            received_header = UDPCustomHeader.unpack(header_bytes)

            # --- CƠ CHẾ VERIFY CHECKSUM ---
            if received_header.checksum != calculated_checksum:
                print(f"[{role}] Checksum error at Seq: {received_header.seq_num}. Discarded.")
                continue  # Bỏ qua gói tin hỏng
            
            # --- CƠ CHẾ XỬ LÝ GÓI FIN (KẾT THÚC TRUYỀN) ---
            if received_header.flags == 2:
                print(f"[{role}] Receiving FIN. Sending final ACK...")
                # Phản hồi ACK đáp lễ cho gói FIN
                fin_ack = UDPCustomHeader(flags=1, ack_num=received_header.seq_num)
                try:
                    sock.sendto(fin_ack.pack(), sender_addr)
                except OSError:
                    pass
                success = True
                break  # Thoát vòng lặp, Python tự động đóng file
                
            # --- CƠ CHẾ KIỂM SOÁT SEQUENCE VÀ GÓI TRÙNG LẶP ---
            if received_header.seq_num == expected_seq_num:
                # Đúng gói mong đợi -> Ghi dữ liệu vào đĩa
                f.write(payload)
                print(f"[{role}] Receiving Seq: {expected_seq_num}, {len(payload)} bytes")
                expected_seq_num += len(payload)
            else:
                # Gói trùng lặp (do ACK trước đó gửi đi bị mất trên đường truyền khiến sender gửi lại)
                print(f"[{role}] Duplicate Seq: {received_header.seq_num}. Skipped.")
            
            # LUÔN PHẢI GỬI ACK TRẢ VỀ CHO BÊN GỬI (Gửi expected_seq_num - số Sequence mong đợi tiếp theo)
            ack_header = UDPCustomHeader(flags=1, ack_num=expected_seq_num)
            try:
                sock.sendto(ack_header.pack(), sender_addr)
                print(f"[{role}] Sending ACK: {expected_seq_num}")
            except OSError:
                break

    if success:
        print(f"[{role}] File received successfully!")
        return True
    else:
        print(f"[{role}] File transfer failed or incomplete.")
        if os.path.exists(save_path):
            try:
                os.remove(save_path)
                print(f"[{role}] Deleted incomplete file: {save_path}")
            except Exception as e:
                print(f"[{role}] Error deleting incomplete file {save_path}: {e}")
        return False


def calculate_file_md5(file_path):
    """Hàm tính toán MD5 checksum của file để xác minh tính toàn vẹn dữ liệu."""
    md5_hash = hashlib.md5()
    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            md5_hash.update(byte_block)
    return md5_hash.hexdigest()