import struct

# --- HẰNG SỐ CẤU HÌNH HỆ THỐNG ---
DEFAULT_HOST = "127.0.0.1"
TCP_CONTROL_PORT = 8080
UDP_DATA_PORT = 9000
BUFFER_SIZE = 1024  # Kích thước mỗi chunk dữ liệu
TIMEOUT_SEC = 1.0   # Thời gian chờ ACK trước khi retransmit (Stop-and-Wait)

# --- FLAGS CHO UDP HEADER (Bitwise) ---
FLAG_DATA = 0b0001
FLAG_ACK  = 0b0010
FLAG_SYN  = 0b0100
FLAG_FIN  = 0b1000

# --- CẤU TRÚC UDP CUSTOM HEADER (12 Bytes) ---
# Format 'IIHHH': 
#   I: seq_num (4B), I: ack_num (4B), H: flags (2B), H: checksum (2B), H: payload_len (2B)
HEADER_FORMAT = "!IIHHH"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)  # Đúng 12 Bytes

def calculate_checksum(data: bytes) -> int:
    """Hàm tính Internet Checksum 16-bit cho mảng bytes"""
    if len(data) % 2 == 1:
        data += b'\x00'
    checksum = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) + data[i+1]
        checksum += word
        checksum = (checksum & 0xffff) + (checksum >> 16)
    return ~checksum & 0xffff

def pack_udp_packet(seq_num: int, ack_num: int, flags: int, payload: bytes = b"") -> bytes:
    """Đóng gói Header UDP + Payload thành mảng Byte hoàn chỉnh"""
    payload_len = len(payload)
    # Bước 1: Đóng gói header với checksum = 0 để tính toán
    header_dummy = struct.pack(HEADER_FORMAT, seq_num, ack_num, flags, 0, payload_len)
    checksum = calculate_checksum(header_dummy + payload)
    # Bước 2: Đóng gói header chuẩn có checksum
    header_final = struct.pack(HEADER_FORMAT, seq_num, ack_num, flags, checksum, payload_len)
    return header_final + payload

def unpack_udp_packet(packet: bytes):
    """Giải mã gói tin UDP nhận được thành (seq_num, ack_num, flags, checksum, payload)"""
    if len(packet) < HEADER_SIZE:
        return None, None, None, None, None
    header = packet[:HEADER_SIZE]
    payload = packet[HEADER_SIZE:]
    seq_num, ack_num, flags, checksum, payload_len = struct.unpack(HEADER_FORMAT, header)
    return seq_num, ack_num, flags, checksum, payload
