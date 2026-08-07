import struct
import socket
import time
import os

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


def rdt_send(sock, file_path, dest_addr):
    """
    Hàm gửi file tin cậy qua UDP sử dụng Stop-and-Wait.
    """
    # 1. Kiểm tra xem file có tồn tại không
    if not os.path.exists(file_path):
        print(f"Lỗi: Không tìm thấy file {file_path}")
        return False
    # 2. BẬT ĐỒNG HỒ ĐẾM NGƯỢC (Ví dụ: 2 giây)
    # Nếu lệnh recvfrom() đứng đợi quá 2 giây mà không có dữ liệu, nó sẽ văng lỗi Timeout
    sock.settimeout(2.0)

    seq_num = 0 # Bắt đầu đánh số thứ tự gói tin từ 0

    # 3. Mở file ở chế độ nhị phân (rb)

    with open(file_path, 'rb') as f:
        while True:
            chunk = f.read(1024)

            # Nếu không còn dữ liệu (đã đọc hết file) thì thoát vòng lặp ngoài
            if not chunk:
                break

            # 4. CHẾ TẠO GÓI TIN (Header + Dữ liệu)
            # Cờ flags=0 (DATA), tự động gán seq_num và độ dài của khúc dữ liệu
            checksum_value = calculate_checksum(chunk)
            header = UDPCustomHeader(flags=0, seq_num=seq_num, payload_length=len(chunk), checksum=checksum_value)

            # Gộp Header (đã ép thành byte) và Dữ liệu file thành 1 cục hoàn chỉnh

            packet = header.pack() + chunk

            ack_received = False

            while not ack_received:
                try:
                    # Bóp cò: Bắn gói tin qua mạng
                    sock.sendto(packet, dest_addr)

                    # Chờ nhận phản hồi ACK từ bên kia (Lệnh này sẽ bị kẹt lại chờ)
                    # Nếu quá 2 giây không nhận được, nó lập tức văng xuống khối "except"
                    raw_ack_packet, _ = sock.recvfrom(1024)

                    # 1. Đảm bảo gói nhận được đủ lớn để chứa một Header (15 bytes)
                    if len(raw_ack_packet) >= UDPCustomHeader.HEADER_SIZE:
                        # Cắt 15 bytes đầu tiên ra
                        header_bytes = raw_ack_packet[:UDPCustomHeader.HEADER_SIZE]
                        
                        # 2. Đưa vào nhà máy để đúc thành Object
                        ack_header = UDPCustomHeader.unpack(header_bytes)
                        
                        # 3. Soi phong bì: Cờ có phải là ACK (1) và số có khớp không?
                        if ack_header.flags == 1 and ack_header.ack_num == seq_num:
                            print(f"Đã nhận thành công ACK chuẩn cho gói {seq_num}")
                            ack_received = True  # Mọi thứ hoàn hảo, thoát vòng lặp!
                        else:
                            print(f"Nhận được gói tin rác (Sai cờ hoặc sai số Sequence). Tiếp tục chờ...")
                            
                except socket.timeout:
                    print(f"Timeout! Không thấy phản hồi. Đang truyền lại gói số {seq_num}...")
                seq_num += 1

    print("Đã truyền xong toàn bộ dữ liệu file!")
    # Tắt timeout cho socket để trả nó về trạng thái bình thường
    sock.settimeout(None)
    return True


def rdt_receive(sock, save_path):
    """
    Hàm nhận file tin cậy qua UDP, loại bỏ gói trùng lặp và phản hồi ACK.
    """
    expected_seq_num = 0  # Luôn mong đợi gói số 0 đầu tiên
    
    print(f"Đang lắng nghe để nhận file và lưu tại: {save_path}")
    
    # Mở file ở chế độ Ghi Nhị Phân (wb - write binary)
    with open(save_path, 'wb') as f:
        while True:
            # 1. BẮT GÓI TIN TỪ MẠNG 
            raw_packet, sender_addr = sock.recvfrom(2048)
            
            # Đảm bảo gói tin không bị vỡ và đủ chứa Header
            if len(raw_packet) < UDPCustomHeader.HEADER_SIZE:
                continue
                
            # 15 bytes đầu đưa cho hàm unpack, phần còn lại là Dữ liệu file
            header_bytes = raw_packet[:UDPCustomHeader.HEADER_SIZE]
            payload = raw_packet[UDPCustomHeader.HEADER_SIZE:]
            
            # Tính toán checksum cho phần dữ liệu
            calculated_checksum = calculate_checksum(payload)
            
            received_header = UDPCustomHeader.unpack(header_bytes)
            if received_header.checksum != calculated_checksum:
                print(f"Phát hiện lỗi Checksum ở gói số {received_header.seq_num}. Bỏ qua gói này.")
                continue  # Bỏ qua gói tin bị lỗi
            # --- KIỂM TRA TÍN HIỆU KẾT THÚC (FIN) ---
            # Nếu bên gửi báo hết file (Giả sử quy ước cờ flags = 2 là FIN)
            if received_header.flags == 2:
                print("Đã nhận toàn bộ file! Đang đóng kết nối...")
                
                # Vẫn phải lịch sự gửi lại một ACK cuối cùng để báo: "Tôi đã nghe lệnh kết thúc!"
                fin_ack = UDPCustomHeader(flags=1, ack_num=received_header.seq_num)
                sock.sendto(fin_ack.pack(), sender_addr)
                break  # Thoát vòng lặp, Python sẽ tự động gọi f.close()
                
            # 3. LOGIC KIỂM SOÁT GÓI TRÙNG LẶP (Chốt chặn an ninh)
            if received_header.seq_num == expected_seq_num:
                # Đúng gói đang mong đợi -> Ghi dữ liệu vào ổ cứng
                f.write(payload)
                print(f"Nhận và lưu thành công gói số: {expected_seq_num}")
                
                # Cập nhật trạm kiểm soát để chờ số tiếp theo
                expected_seq_num += 1
            else:
                # Nếu số nhận được KHÔNG khớp với số mong đợi
                # Ví dụ: Mình đang đợi số 3, nhưng lại nhận được số 2 (do gói ACK số 2 lúc nãy gửi bị rớt mạng)
                print(f"Phát hiện gói trùng lặp (Số {received_header.seq_num}). Bỏ qua phần ghi file.")
            
       
            # Lưu ý: Dù nhận đúng gói hay gói bị trùng, bạn LUÔN LUÔN phải gửi ACK
            # Để không bị dính Timeout
            ack_header = UDPCustomHeader(flags=1, ack_num=received_header.seq_num)
            sock.sendto(ack_header.pack(), sender_addr)

    print("Hoàn tất quá trình nhận file!")
