import struct

# ==========================================
# HẰNG SỐ CẤU HÌNH HỆ THỐNG
# ==========================================
DEFAULT_HOST = "127.0.0.1"
TCP_CONTROL_PORT = 8080
UDP_DATA_PORT = 9000
BUFFER_SIZE = 1024  # Kích thước tối đa của mỗi đoạn dữ liệu (payload)
TIMEOUT_SEC = 1.0   # Thời gian chờ phản hồi ACK (cho RDT)

# ==========================================
# CẤU TRÚC UDP CUSTOM HEADER (12 Bytes)
# ==========================================
# I: seq_num (4 Bytes) - Số thứ tự gói tin
# I: ack_num (4 Bytes) - Số thứ tự xác nhận
# H: flags   (2 Bytes) - Cờ hiệu (DATA, ACK, FIN...)
# H: checksum(2 Bytes) - Mã kiểm tra lỗi
# H: payload_len (2 Bytes) - Chiều dài dữ liệu thực tế
HEADER_FORMAT = "!IIHHH"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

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

def pack_udp_packet(seq_num: int, ack_num: int, flags: int, payload: bytes = b"") -> bytes:
    """Hàm đóng gói Header và Payload để gửi đi (Đã code sẵn)"""
    payload_len = len(payload)
    header_dummy = struct.pack(HEADER_FORMAT, seq_num, ack_num, flags, 0, payload_len)
    checksum = calculate_checksum(header_dummy + payload)
    header_final = struct.pack(HEADER_FORMAT, seq_num, ack_num, flags, checksum, payload_len)
    return header_final + payload

def unpack_udp_packet(packet: bytes):
    """Hàm tháo gỡ gói tin nhận được thành các thành phần (Đã code sẵn)"""
    if len(packet) < HEADER_SIZE:
        return None, None, None, None, None
    header = packet[:HEADER_SIZE]
    payload = packet[HEADER_SIZE:]
    seq_num, ack_num, flags, checksum, payload_len = struct.unpack(HEADER_FORMAT, header)
    return seq_num, ack_num, flags, checksum, payload