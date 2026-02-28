import serial
import json
import time
import os
from pathlib import Path
from datetime import datetime
from typing import Optional
from config_manager import get_config_manager
import threading
import time
import json as _json

# =================================================================
# 从eleakdltbs.py复制和改编的函数
# =================================================================


def json2dict(fname):
    """读取JSON文件并转换为字典。"""
    with open(fname, 'r', encoding='utf-8') as load_f:
        objson = json.load(load_f)
    return objson


def get_serial_config():
    """从config.json获取串口配置。"""
    return get_config_manager().get_serial_config()


def get_device_config():
    """从config.json获取设备配置。"""
    return get_config_manager().get_device_config()


def update_serial_config(**kwargs):
    """更新串口配置并保存到config.json。"""
    get_config_manager().update_config('serial', **kwargs)
    return get_serial_config()


def update_device_config(**kwargs):
    """更新设备配置并保存到config.json。"""
    get_config_manager().update_config('device', **kwargs)
    return get_device_config()


def getdlt(jsonfile):
    """加载DLT645协议定义。"""
    return json2dict(jsonfile)


def save_communication_settings(port=None, baudrate=None, address=None, **kwargs):
    """保存通信设置到config.json。"""
    return get_config_manager().save_communication_settings(
        port=port,
        baudrate=baudrate,
        address=address,
        **kwargs
    )


def getport(port, rate, timeout):
    """配置并打开RS485端口。"""
    return serial.Serial(
        port=port,
        baudrate=rate,
        parity=serial.PARITY_EVEN,  # DLT645协议要求使用偶校验
        timeout=timeout
    )


def calcSum(data_bytes):
    """计算校验和。"""
    return hex(sum(data_bytes) % 256).upper()[2:].zfill(2)


def reDecode(data, cmdict):
    """解码从RS485端口接收的数据帧。"""
    try:
        data_hex = data.hex()

        # 查找响应帧的实际起始位置 '68...68...16'
        # 我们从右侧搜索以处理回显命令
        frame_end_pos = data_hex.rfind('16')
        if frame_end_pos == -1 or frame_end_pos % 2 != 0:
            print("错误：无效的响应帧（缺少'16'）。")
            return '-1'

        # 通过从结尾向前查找帧头'68'的起始位置
        # 这是处理回显数据最可靠的方法
        second_68_pos = data_hex.rfind('68', 0, frame_end_pos)
        if second_68_pos == -1:
            print("错误：无效的响应帧（缺少第二个'68'）。")
            return '-1'

        frame_start_pos = data_hex.rfind('68', 0, second_68_pos)
        if frame_start_pos == -1:
            print("错误：无效的响应帧（缺少起始'68'）。")
            return '-1'

        # 提取完整的帧用于验证
        full_frame_hex = data_hex[frame_start_pos: frame_end_pos + 2]
        full_frame_bytes = bytes.fromhex(full_frame_hex)

        # 1. 验证校验和
        payload_to_check = full_frame_bytes[:-2]
        received_cs = full_frame_hex[-4:-2]
        calculated_cs = calcSum(payload_to_check)
        if received_cs.lower() != calculated_cs.lower():
            print(f"错误：校验和不匹配。收到: {received_cs}，计算的: {calculated_cs}")
            return '-1'

        # 2. 在完整帧中重新定位第二个'68'，从其后解析控制码、数据长度和数据区
        second_68_pos = full_frame_hex.find('68', 2)
        if second_68_pos == -1:
            print("错误：在完整帧中未找到第二个'68'")
            return '-1'

        # 控制码在第二个68后的1字节位置
        control_code_index = second_68_pos + 2
        control_code = full_frame_hex[control_code_index:control_code_index + 2]
        if control_code != '91':
            print(f'错误：设备返回错误代码 {control_code}。')
            return '-1'

        # 3. 解码数据
        # 数据长度在控制码后1字节
        data_len_index = control_code_index + 2
        data_len = int(full_frame_hex[data_len_index:data_len_index + 2], 16)

        # 数据区起始位置：在长度字节之后
        data_content_start = data_len_index + 2

        # 提取数据标识（DI3 DI2 DI1 DI0）- 4个字节
        # 数据内容从第5个字节开始
        data_identifier_hex = full_frame_hex[data_content_start: data_content_start + 8]

        # 整个数据区（含DI）的十六进制串
        full_data_area_hex = full_frame_hex[data_content_start:
                                            data_content_start + data_len * 2]

        # 实际数据从DI之后开始
        actual_data_hex = full_data_area_hex[8:]

        # 根据要求：从数据标识后的数据中，按 long 值取连续 long 个字节
        # 注意：当未配置 long 或 long 为 0 时，表示“不限制长度”，应使用全部 actual_data_hex
        long_val = cmdict.get('long')
        if long_val is not None and str(long_val).isdigit():
            long_value = int(long_val)
            if long_value > 0:
                required_length = long_value * 2

                if len(actual_data_hex) >= required_length:
                    data_to_decode = actual_data_hex[:required_length]
                else:
                    print(f"警告：数据长度不足，无法提取{long_value}字节的数据，使用全部可用数据")
                    data_to_decode = actual_data_hex
            else:
                # long == 0: 不截断，使用全部数据
                data_to_decode = actual_data_hex
        else:
            # 未配置 long: 使用全部数据
            data_to_decode = actual_data_hex

        # 事件记录（classtype == '7'）需要保留原始数据区十六进制，由后续专用解析器解码
        # 因此强制按 BIN 处理，避免在这里先做一次 BCD 解码
        data_type = cmdict.get('type', 'BCD')
        if cmdict.get('classtype') == '7':
            data_type = 'BIN'

        if data_type == 'BCD':
            # 按BCD规则解码：每两个字符为一组，每组减去0x33，然后按从右到左顺序读取
            # 解码后的每个字节仍按两位十六进制（0-9）输出，以保持正确的BCD数字
            bcd_groups = []
            for i in range(0, len(data_to_decode), 2):
                # 提取两个字符并转换为十六进制值
                byte_val = int(data_to_decode[i:i+2], 16)
                # 减去0x33，得到真实BCD字节
                decoded_val = byte_val - 0x33
                # 以两位十六进制形式输出（对应两个十进制数字），与BCD含义一致
                bcd_groups.append(f"{decoded_val:02x}")

            # 按从右到左的顺序连接各组，并统一为大写，便于后续处理
            decoded_data = ''.join(reversed(bcd_groups)).upper()

            # 应用binary缩放因子
            data_binary = cmdict.get('binary')
            if data_binary and int(data_binary) > 0:
                try:
                    value = int(decoded_data) / (10 ** int(data_binary))
                    return str(value)
                except ValueError:
                    return decoded_data
            return decoded_data
        elif data_type == 'BIN':
            # 直接返回数据区十六进制串（包含已加0x33的真实字节），
            # 由上层事件解析逻辑（例如 EventRecordReader._parse_*）自行减0x33并按格式解码
            return data_to_decode
        elif data_type == 'ASCII':
            try:
                return bytes.fromhex(data_to_decode).decode('utf-8', errors='ignore')
            except:
                return data_to_decode
        else:
            return data_to_decode

    except Exception as e:
        print(f"[Decode Error] {e}")
        return '-1'


def cfReCmd(ser, address, cmdtxt, dltdict):
    """构造并执行DLT645读取命令。"""
    # 支持两种格式的地址：两位数字(转为6字节)或12位数字(直接使用)
    print(f"准备发送命令: {cmdtxt}, 原始地址: {address}")
    print(f"地址长度: {len(address)}位")

    # 确保地址格式正确
    if len(address) == 2:
        # 两位数字格式，转为6字节（12位）
        address_str = address + " 00 00 00 00 00"
        print(f"两位地址格式，转换为12位: {address_str}")
    elif len(address) == 12:
        # 12位数字格式，分割为6字节
        addr_parts = [address[i:i+2] for i in range(0, 12, 2)]
        address_str = ' '.join(addr_parts)
        print(f"12位地址格式，转换为字节: {address_str}")
    else:
        # 其他长度的地址处理方式
        addr_parts = [address[i:i+2]
                      for i in range(0, min(12, len(address)), 2)]
        address_str = ' '.join(addr_parts)
        while address_str.count(' ') < 5:  # 确保有6字节
            address_str += " 00"
        print(f"其他地址格式，转换为字节: {address_str}")

    cmdict = dltdict[cmdtxt]
    print(f"命令字典: {cmdict}")

    di_parts = []
    for i in range(4):
        di_byte = int(cmdict[f'DI{i}'], 16) + 0x33
        di_parts.append(f'{di_byte:02x}')
    di = ' '.join(di_parts)
    print(f"数据标识(DI): {di}")

    cmd = f'68 {address_str} 68 11 04 {di}'
    cs = calcSum(bytes.fromhex(cmd))
    cmd_full = f'{cmd} {cs} 16'
    cmd_bytes = bytes.fromhex(cmd_full)

    print(f"命令帧: {cmd_full}")
    print(f"命令字节: {cmd_bytes.hex(' ')}")

    # 清空串口缓存
    ser.flushInput()
    ser.flushOutput()
    print("串口缓存已清空")

    # 发送唤醒前导符
    ser.write(bytes([0xFE, 0xFE, 0xFE, 0xFE]))
    print("发送唤醒前导符")
    time.sleep(0.1)  # 唤醒后短暂暂停

    # 增加重试机制
    max_retries = 2
    retry_count = 0
    response = b''

    while retry_count <= max_retries:
        if retry_count > 0:
            print(f"重试 {retry_count}/{max_retries}...")

        # 发送命令
        bytes_sent = ser.write(cmd_bytes)
        print(f"命令已发送，字节数: {bytes_sent}")

        # 轮询响应，最长2秒
        response = b''
        for _ in range(40):  # 40 * 50ms = 2000ms = 2s
            if ser.in_waiting > 0:
                time.sleep(0.1)  # 允许缓冲区填充更多数据
                response = ser.read(ser.in_waiting)
                print(f"收到响应数据: {response.hex(' ')} ({len(response)}字节)")
                break
            time.sleep(0.05)

        if response:
            break

        retry_count += 1

    if not response:
        print(f"错误: 设备无响应，已重试 {max_retries + 1} 次")
        return '-1'

    print(f"完整响应数据: {response.hex()}")
    print(f"响应长度: {len(response)}字节")

    # 调用解码函数
    decoded_result = reDecode(response, dltdict[cmdtxt])
    print(f"解码结果: {decoded_result}")

    try:
        # record this successful communication (sent frame and received frame)
        try:
            sent_hex = cmd_bytes.hex(' ').upper()
        except Exception:
            sent_hex = ''
        try:
            recv_hex = response.hex(' ').upper()
        except Exception:
            recv_hex = ''
        _record_comm(cmdtxt, sent_hex, recv_hex)
    except Exception:
        pass

    return decoded_result


def chkstata(ser, address, dltdict):
    """通过读取'运行状态字1'来检查设备状态。"""
    return cfReCmd(ser, address, '运行状态字1', dltdict)


def getstatstring(data, dltdict, type=0):
    """将状态字转换为人类可读的字符串。"""
    if data == "-1":
        return "读取状态失败。"
    try:
        bytv = bin(int(str(data), 16))[2:].zfill(8)
        if type == 1:
            return bytv
        valdict = dltdict["状态字1取值"]
        B7 = valdict["B7"][bytv[0]]  # 最高位
        B65 = valdict["B65"][bytv[1:3]]  # 第6-5位
        B40 = valdict["B40"][bytv[3:8]]  # 第4-0位
        return f"告警: {B7} || 跳闸: {B65} || 跳闸/告警原因: {B40}"
    except KeyError as e:
        return f"解析状态字失败: 找不到键 {e}"
    except Exception as e:
        return f"解析状态字时发生未知错误: {e}"


def broadcast_time_sync(ser):
    """执行DLT645协议的广播校时功能。

    Args:
        ser: 已打开的串口对象

    Returns:
        bool: 命令发送是否成功
    """
    try:
        # 获取当前时间
        now = datetime.now()

        # 提取时间组件，先转成 BCD 数值
        # 注意：协议文档给的顺序是 ss mm hh DD MM YY；
        # 按 DLT645 写数据习惯，这里对这 6 个字节均先 +0x33 后再参与校验和和发送。
        ss_val = now.second
        mm_val = now.minute
        hh_val = now.hour
        DD_val = now.day
        MM_val = now.month
        YY_val = now.year % 100

        def _bcd_plus_33(v: int) -> str:
            high = v // 10
            low = v % 10
            bcd = (high << 4) | low
            return f"{(bcd + 0x33) & 0xFF:02X}"

        ss = _bcd_plus_33(ss_val)
        mm = _bcd_plus_33(mm_val)
        hh = _bcd_plus_33(hh_val)
        DD = _bcd_plus_33(DD_val)
        MM = _bcd_plus_33(MM_val)
        YY = _bcd_plus_33(YY_val)

        # 构造广播地址 (99H 99H 99H 99H 99H 99H)
        broadcast_addr = "99 99 99 99 99 99"

        # 构造命令帧：控制码08H，数据长度06H
        cmd = f'68 {broadcast_addr} 68 08 06 {ss} {mm} {hh} {DD} {MM} {YY}'

        # 计算校验和（基于已加 0x33 的真实发送字节）
        cs = calcSum(bytes.fromhex(cmd))

        # 组装完整的命令帧
        cmd_full = f'{cmd} {cs} 16'
        cmd_bytes = bytes.fromhex(cmd_full)

        print(f"发送广播校时命令: {cmd_full}")
        print(f"校时时间: {now.year}-{MM}-{DD} {hh}:{mm}:{ss}")

        # 清空输入缓冲区
        ser.flushInput()

        # 发送唤醒前导符
        ser.write(bytes([0xFE, 0xFE, 0xFE, 0xFE]))
        time.sleep(0.1)  # 唤醒后短暂暂停

        # 发送广播校时命令
        ser.write(cmd_bytes)

        # 注意：根据协议规范8.6.2，从站不要求应答广播校时命令
        print("广播校时命令发送完成")

        return True

    except Exception as e:
        print(f"广播校时过程中发生错误: {e}")
        return False

# 模块级函数 - 用于Web应用集成


def devscan(dlt_path, portname=None, cancel_cb=None):
    """通过遍历地址和波特率在指定端口上扫描设备。"""
    dlt_dict = getdlt(dlt_path)

    # 获取配置
    serial_config = get_serial_config()
    device_config = get_device_config()

    # 如果未指定，使用配置的端口
    if portname is None:
        portname = serial_config['port']

    baud_rates = device_config['scan_baudrates']
    addresses = device_config['scan_addresses']

    for rate in baud_rates:
        ser = None
        try:
            ser = getport(portname, rate, device_config['scan_timeout'])
            if not ser.is_open:
                continue

            for addr in addresses:
                # 检查Web UI是否请求取消
                if cancel_cb and cancel_cb():
                    return False, {'error': '已取消'}

                print(f"扫描地址: {addr}，波特率: {rate}...")
                status_hex = chkstata(ser, addr, dlt_dict)
                if status_hex != '-1':
                    # 找到设备 - 返回详细的设备信息
                    device_info = {
                        'device_id': f"DEV_{addr}_{rate}",
                        'device_name': f"剩余电流断路器_{addr}",
                        'device_type': 'RCBO',
                        'model': 'DZ47LE-63',
                        'manufacturer': '正泰电器',
                        'addr': addr,
                        'rate': rate,
                        'port': portname,
                        'status': status_hex
                    }
                    return True, [device_info]

        except serial.SerialException as e:
            # 忽略无法打开的端口错误
            print(f"端口 {portname} 波特率 {rate} 错误: {e}")
            continue
        finally:
            if ser and ser.is_open:
                ser.close()

    # 检查完所有地址和波特率后未找到设备
    return False, "未找到设备"


def datascan(info_path, dlt_path, addr=None, rate=None, port=None):
    """读取devinfo.json中定义的多个数据点。"""
    dlt_dict = getdlt(dlt_path)
    dev_info = json2dict(info_path)
    commands_to_read = dev_info.get('dlt645', [])

    # 获取配置
    serial_config = get_serial_config()
    device_config = get_device_config()

    # 如果未指定，使用配置的值
    if port is None:
        port = serial_config['port']
    if rate is None:
        rate = serial_config['baudrate']
    if addr is None:
        addr = device_config['default_address']

    results = []
    ser = None
    try:
        ser = getport(port, rate, serial_config['timeout'])
        if not ser.is_open:
            raise serial.SerialException(f"无法打开端口 {port}")

        for item in commands_to_read:
            cmdtxt = item.get('cmdtxt')
            if not cmdtxt:
                continue

            # 对于状态字，使用专用的解析函数
            if cmdtxt == '运行状态字1':
                status_hex = chkstata(ser, addr, dlt_dict)
                value = getstatstring(status_hex, dlt_dict)
            else:
                value = cfReCmd(ser, addr, cmdtxt, dlt_dict)

            result_item = {
                'name': item.get('name', cmdtxt),
                'value': value,
                'unit': item.get('unit', '')
            }
            results.append(result_item)

    finally:
        if ser and ser.is_open:
            ser.close()
            print(f"端口 {port} 已关闭。")

    return results


def _build_address_str(address: str) -> str:
    """按照 cfReCmd 的规则把地址字符串转换为 6 字节格式字符串。"""
    if len(address) == 2:
        address_str = address + " 00 00 00 00 00"
    elif len(address) == 12:
        addr_parts = [address[i:i+2] for i in range(0, 12, 2)]
        address_str = ' '.join(addr_parts)
    else:
        addr_parts = [address[i:i+2]
                      for i in range(0, min(12, len(address)), 2)]
        address_str = ' '.join(addr_parts)
        while address_str.count(' ') < 5:
            address_str += " 00"
    return address_str


def _send_cmd_raw(ser, address: str, cmdtxt: str, dlt_dict: dict) -> bytes:
    """发送读取命令并返回原始响应字节，不通过 reDecode 解码。

    用于对时间类数据做专用解析，以避免通用 BCD 解码里的反转等逻辑干扰。
    """
    address_str = _build_address_str(address)
    cmdict = dlt_dict[cmdtxt]

    di_parts = []
    for i in range(4):
        di_byte = int(cmdict[f'DI{i}'], 16) + 0x33
        di_parts.append(f'{di_byte:02x}')
    di = ' '.join(di_parts)

    cmd = f'68 {address_str} 68 11 04 {di}'
    cs = calcSum(bytes.fromhex(cmd))
    cmd_full = f'{cmd} {cs} 16'
    cmd_bytes = bytes.fromhex(cmd_full)

    print(f"[RAW] 发送命令帧: {cmd_full}")

    ser.flushInput()
    ser.flushOutput()
    ser.write(bytes([0xFE, 0xFE, 0xFE, 0xFE]))
    time.sleep(0.1)

    max_retries = 2
    for retry in range(max_retries + 1):
        if retry > 0:
            print(f"[RAW] 重试 {retry}/{max_retries} ...")

        ser.write(cmd_bytes)

        resp = b''
        for _ in range(40):  # 最长约2秒
            if ser.in_waiting > 0:
                time.sleep(0.1)
                resp = ser.read(ser.in_waiting)
                break
            time.sleep(0.05)

        if resp:
            print(f"[RAW] 收到响应: {resp.hex(' ')}")
            try:
                _record_comm(cmdtxt, cmd_bytes.hex(' ').upper(), resp.hex(' ').upper())
            except Exception:
                pass
            return resp

    print("[RAW] 设备无响应")
    return b''


def _parse_datetime_from_raw_frame(resp: bytes) -> Optional[datetime]:
    """从原始 DLT645 响应帧中按 YYMMDDhhmmss 解析时间。

    规则：
    - 去掉前导 FE
    - 按 "68 ... 68 91 LL DI3 DI2 DI1 DI0 data... CS 16" 结构解析
    - data 区前 6 个字节为 YY、MM、DD、hh、mm、ss，每个字节都先减 0x33 再按 BCD 解码
    - 不做字节顺序反转
    """
    if not resp:
        return None

    data_hex = resp.hex()

    # 找到最后一个 16 作为帧结束
    end_pos = data_hex.rfind('16')
    if end_pos == -1 or end_pos % 2 != 0:
        print("[RAW] 无效帧: 找不到帧结束 16")
        return None

    # 找到两个 68
    second_68 = data_hex.rfind('68', 0, end_pos)
    if second_68 == -1:
        print("[RAW] 无效帧: 找不到第二个68")
        return None
    first_68 = data_hex.rfind('68', 0, second_68)
    if first_68 == -1:
        print("[RAW] 无效帧: 找不到起始68")
        return None

    frame_hex = data_hex[first_68:end_pos + 2]
    frame = bytes.fromhex(frame_hex)

    # 校验和
    payload = frame[:-2]
    recv_cs = frame_hex[-4:-2]
    calc_cs = calcSum(payload)
    if recv_cs.lower() != calc_cs.lower():
        print(f"[RAW] 校验和不匹配 recv={recv_cs} calc={calc_cs}")
        return None

    # 在帧内部再次定位第二个 68
    inner_hex = frame_hex
    inner_second_68 = inner_hex.find('68', 2)
    if inner_second_68 == -1:
        print("[RAW] 无效帧: 内部找不到第二个68")
        return None

    ctrl_idx = inner_second_68 + 2
    ctrl_code = inner_hex[ctrl_idx:ctrl_idx + 2]
    if ctrl_code != '91':
        print(f"[RAW] 控制码不是 91H，而是 {ctrl_code}")
        return None

    len_idx = ctrl_idx + 2
    data_len = int(inner_hex[len_idx:len_idx + 2], 16)
    data_start = len_idx + 2
    data_area_hex = inner_hex[data_start:data_start + data_len * 2]

    # 跳过 4 字节 DI，后续 6 字节为时间数据
    if len(data_area_hex) < (4 + 6) * 2:
        print(f"[RAW] 数据区长度不足: {len(data_area_hex)//2} 字节")
        return None

    data_bytes_hex = data_area_hex[8:8 + 12]  # 6 字节
    print(f"[RAW] 时间数据区(含+0x33): {data_bytes_hex}")

    vals = []
    for i in range(0, len(data_bytes_hex), 2):
        b = int(data_bytes_hex[i:i+2], 16)
        v = (b - 0x33) & 0xFF
        high = (v >> 4) & 0x0F
        low = v & 0x0F
        if high > 9 or low > 9:
            print(f"[RAW] 非法 BCD 字节: {v:02X}")
            return None
        vals.append(high * 10 + low)

    if len(vals) < 6:
        print("[RAW] 解析到的时间字节不足 6 个")
        return None

    yy, mm, dd, hh, mi, ss = vals[:6]
    year = 2000 + yy

    try:
        dt = datetime(year, mm, dd, hh, mi, ss)
    except ValueError as e:
        print(f"[RAW] 构造 datetime 失败: {e}")
        return None

    print(f"[RAW] 解析得到设备时间: {dt}")
    return dt


def read_device_time(ser, address, dlt_dict):
    """读取DLT645设备的当前时间，优先使用原始帧解析 YYMMDDhhmmss。"""
    try:
        print(f"开始读取设备时间 - 地址格式: {len(address)}位")

        # 1) 优先尝试一次性读取 "当前日期和时间"，使用原始帧专用解析
        if "当前日期和时间" in dlt_dict:
            print("尝试通过原始帧读取'当前日期和时间'...")
            try:
                raw_resp = _send_cmd_raw(ser, address, "当前日期和时间", dlt_dict)
                dt = _parse_datetime_from_raw_frame(raw_resp)
                if dt is not None:
                    return {
                        "success": True,
                        "datetime": dt,
                        "message": "成功读取设备日期和时间(原始帧解析)"
                    }
            except Exception as e:
                print(f"[RAW] 读取'当前日期和时间'原始帧失败: {e}")

        # 2) 回退到分别读取 "当前日期" 和 "当前时间" 的旧逻辑
        print("尝试分别读取'当前日期'和'当前时间'...")

        print(f"发送'当前日期'命令到地址: {address}")
        date_data = cfReCmd(ser, address, "当前日期", dlt_dict)
        print(f"收到日期响应: {date_data}")

        if date_data == "-1":
            return {"success": False, "message": "读取设备日期失败 - 无响应"}

        print(f"发送'当前时间'命令到地址: {address}")
        time_data = cfReCmd(ser, address, "当前时间", dlt_dict)
        print(f"收到时间响应: {time_data}")

        if time_data == "-1":
            return {"success": False, "message": "读取设备时间失败 - 无响应"}

        print(f"读取到的日期数据: {date_data}")
        print(f"读取到的时间数据: {time_data}")

        date_str = str(date_data)
        time_str = str(time_data)

        date_digits = ''.join(filter(str.isdigit, date_str))
        time_digits = ''.join(filter(str.isdigit, time_str))

        print(f"提取的日期数字: {date_digits}")
        print(f"提取的时间数字: {time_digits}")

        try:
            if len(date_digits) >= 6 and len(time_digits) >= 6:
                year = 2000 + int(date_digits[0:2])
                month = int(date_digits[2:4])
                day = int(date_digits[4:6])

                hour = int(time_digits[0:2])
                minute = int(time_digits[2:4])
                second = int(time_digits[4:6])

                print(f"解析的日期: {year}-{month}-{day}")
                print(f"解析的时间: {hour}:{minute}:{second}")

                if 1 <= month <= 12 and 1 <= day <= 31 and 0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59:
                    device_dt = datetime(
                        year, month, day, hour, minute, second)
                    return {
                        "success": True,
                        "datetime": device_dt,
                        "message": "成功读取设备日期和时间"
                    }
                else:
                    print("警告: 解析的日期时间超出有效范围")
        except ValueError as e:
            print(f"解析错误: {str(e)}")

        return {"success": False, "message": "无法解析设备返回的日期时间格式"}

    except Exception as e:
        return {"success": False, "message": f"读取设备时间过程中发生错误: {str(e)}"}


def perform_time_sync(port=None, rate=None):
    """执行广播校时功能的公共接口函数。

    Args:
        port: 串口名称，如果不提供则使用配置文件中的值
        rate: 波特率，如果不提供则使用配置文件中的值

    Returns:
        dict: 包含操作结果的字典
    """
    # 获取配置
    serial_config = get_serial_config()

    # 如果未指定，使用配置的值
    if port is None:
        port = serial_config['port']
    if rate is None:
        rate = serial_config['baudrate']

    ser = None
    try:
        # 打开串口
        ser = getport(port, rate, serial_config['timeout'])

        # 调用广播校时函数
        result = broadcast_time_sync(ser)

        # 返回成功结果
        return {
            'success': True,
            'message': '广播校时成功',
            'port': port,
            'baudrate': rate
        }

    except Exception as e:
        # 捕获所有异常并返回失败结果
        return {
            'success': False,
            'message': f'广播校时失败: {str(e)}',
            'port': port,
            'baudrate': rate
        }
    finally:
        # 确保串口被关闭
        if ser and ser.is_open:
            ser.close()


def verify_time_sync(device_datetime, tolerance_seconds=60):
    """验证设备时间与系统时间的同步性。

    Args:
        device_datetime: 从设备读取的datetime对象
        tolerance_seconds: 允许的时间偏差（秒），默认为60秒

    Returns:
        dict: 包含同步状态信息的字典，格式如下：
              {
                  "success": True/False,
                  "is_synced": True/False,  # 时间是否同步
                  "device_time": 设备时间字符串,
                  "system_time": 系统时间字符串,
                  "time_diff": 时间差（秒）,
                  "tolerance": 允许的时间偏差（秒）,
                  "needs_sync": True/False,  # 是否需要重新校时
                  "message": 结果消息
              }
    """
    try:
        # 获取系统当前时间
        system_dt = datetime.now()

        # 计算时间差（秒）
        time_diff = abs((system_dt - device_datetime).total_seconds())

        # 判断是否同步
        is_synced = time_diff <= tolerance_seconds
        needs_sync = not is_synced

        # 构建返回结果
        result = {
            "success": True,
            "is_synced": is_synced,
            "device_time": device_datetime.strftime("%Y-%m-%d %H:%M:%S"),
            "system_time": system_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "time_diff": time_diff,
            "tolerance": tolerance_seconds,
            "needs_sync": needs_sync
        }

        # 根据同步状态生成消息
        if is_synced:
            result["message"] = f"设备时间与系统时间同步正常，时间差为{time_diff:.2f}秒，在允许的{int(tolerance_seconds)}秒偏差范围内"
        else:
            result["message"] = f"设备时间与系统时间不同步，时间差为{time_diff:.2f}秒，超过允许的{int(tolerance_seconds)}秒偏差范围，建议重新校时"

        # 打印校对结果
        print(f"\n时间校对结果:")
        print(f"  设备时间: {result['device_time']}")
        print(f"  系统时间: {result['system_time']}")
        print(f"  时间差: {time_diff:.2f}秒")
        print(f"  允许偏差: {int(tolerance_seconds)}秒")
        print(f"  结论: {'同步正常' if is_synced else '需要重新校时'}")

        return result

    except Exception as e:
        return {
            "success": False,
            "is_synced": False,
            "device_time": "",
            "system_time": "",
            "time_diff": 0,
            "tolerance": tolerance_seconds,
            "needs_sync": False,
            "message": f"验证时间同步过程中发生错误: {str(e)}"
        }


def broadcast_time_sync_alt(ser):
    """按 YY MM DD hh mm ss 顺序构造并发送广播校时帧，用于测试设备是否采用这种解析顺序。

    帧格式: 68 99 99 99 99 99 99 68 08 06 YY MM DD hh mm ss CS 16
    """
    try:
        now = datetime.now()
        ss = f"{now.second:02d}"
        mm = f"{now.minute:02d}"
        hh = f"{now.hour:02d}"
        DD = f"{now.day:02d}"
        MM = f"{now.month:02d}"
        YY = f"{now.year % 100:02d}"

        broadcast_addr = "99 99 99 99 99 99"

        cmd = f'68 {broadcast_addr} 68 08 06 {YY} {MM} {DD} {hh} {mm} {ss}'
        cs = calcSum(bytes.fromhex(cmd))
        cmd_full = f'{cmd} {cs} 16'
        cmd_bytes = bytes.fromhex(cmd_full)

        print(f"发送备用顺序广播校时命令: {cmd_full}")
        print(f"校时时间(备用顺序): {now.year}-{MM}-{DD} {hh}:{mm}:{ss}")

        # 清空输入缓冲区
        ser.flushInput()

        # 发送唤醒前导符
        ser.write(bytes([0xFE, 0xFE, 0xFE, 0xFE]))
        time.sleep(0.1)

        # 发送命令
        ser.write(cmd_bytes)

        print("备用顺序广播校时命令发送完成")
        return True

    except Exception as e:
        print(f"备用顺序广播校时过程中发生错误: {e}")
        return False


# -------------------- communication recording --------------------
_record_lock = threading.Lock()
_responses_file = Path(__file__).parent / 'responses.json'


def _normalize_hex_str(s: str) -> str:
    """Normalize a hex string: remove non-hex, uppercase, insert spaces every 2 chars."""
    if not s:
        return ''
    # remove spaces and non-hex
    cleaned = ''.join([c for c in s if c in '0123456789abcdefABCDEF'])
    cleaned = cleaned.upper()
    return ' '.join([cleaned[i:i+2] for i in range(0, len(cleaned), 2)])


def _record_comm(feature: str, sent_hex: str, recv_hex: str):
    """Record a successful communication to responses.json.

    Overwrites existing entry for the same feature (keeps latest only).
    """
    data = {}
    try:
        with _record_lock:
            if _responses_file.exists():
                try:
                    with open(_responses_file, 'r', encoding='utf-8') as f:
                        data = _json.load(f)
                except Exception:
                    data = {}

            entry = {
                'feature': feature,
                'sent': _normalize_hex_str(sent_hex),
                'received': _normalize_hex_str(recv_hex),
                'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
            }

            # overwrite latest for this feature
            data[feature] = entry

            # atomic write
            tmp = _responses_file.with_suffix('.tmp')
            with open(tmp, 'w', encoding='utf-8') as f:
                _json.dump(data, f, ensure_ascii=False, indent=2)
            tmp.replace(_responses_file)
    except Exception as e:
        print(f"记录通信失败: {e}")


def get_recorded_response(feature: str):
    try:
        if _responses_file.exists():
            with open(_responses_file, 'r', encoding='utf-8') as f:
                data = _json.load(f)
                return data.get(feature)
    except Exception:
        return None
    return None


def record_comm(feature: str, sent_hex: str, recv_hex: str):
    """Public wrapper to record communication."""
    return _record_comm(feature, sent_hex, recv_hex)


def test_time_sync_order(address=None, tolerance_seconds=20):
    serial_config = get_serial_config()
    device_config = get_device_config()
    dlt_dict = json2dict("dlt645.json")

    if address is None:
        address = device_config.get(
            "default_address", "01") if device_config else "01"

    port = serial_config.get("port")
    baudrate = serial_config.get("baudrate", 9600)
    timeout = serial_config.get("timeout", 2)

    if not port:
        raise RuntimeError("串口配置不完整，缺少端口号")

    ser = None
    try:
        ser = getport(port, baudrate, timeout)
        if not ser.is_open:
            raise RuntimeError(f"无法打开串口 {port}")

        print("\n===== 测试轮次1：当前实现顺序 ss mm hh DD MM YY =====")
        ok1 = broadcast_time_sync(ser)
        if not ok1:
            print("轮次1 广播校时发送失败")
        time.sleep(2)
        r1 = read_device_time(ser, address, dlt_dict)
        if not r1.get("success"):
            print(f"轮次1 读取设备时间失败: {r1.get('message')}")
            v1 = {"success": False, "reason": r1.get("message")}
        else:
            v1 = verify_time_sync(
                r1["datetime"], tolerance_seconds=tolerance_seconds)

        print("\n===== 测试轮次2：备用顺序 YY MM DD hh mm ss =====")
        ok2 = broadcast_time_sync_alt(ser)
        if not ok2:
            print("轮次2 广播校时发送失败")
        time.sleep(2)
        r2 = read_device_time(ser, address, dlt_dict)
        if not r2.get("success"):
            print(f"轮次2 读取设备时间失败: {r2.get('message')}")
            v2 = {"success": False, "reason": r2.get("message")}
        else:
            v2 = verify_time_sync(
                r2["datetime"], tolerance_seconds=tolerance_seconds)

        return {
            "round1": {
                "order": "ss mm hh DD MM YY",
                "broadcast_ok": bool(ok1),
                "read_result": r1,
                "verify_result": v1,
            },
            "round2": {
                "order": "YY MM DD hh mm ss",
                "broadcast_ok": bool(ok2),
                "read_result": r2,
                "verify_result": v2,
            },
        }

    finally:
        if ser and ser.is_open:
            ser.close()


# =================================================================
# 独立测试的主执行代码
# =================================================================

if __name__ == "__main__":
    # 设备时间读取和校对模式
    print("==========================================")
    print("    DLT645协议 - 设备时间读取与校对    ")
    print("==========================================")

    # 显示配置信息
    serial_config = get_serial_config()
    print(f"配置信息:")
    print(f"  串口: {serial_config['port']}")
    print(f"  波特率: {serial_config['baudrate']}")
    print(f"  超时时间: {serial_config['timeout']}秒")

    # 获取DLT645协议定义
    dlt_dict = json2dict("dlt645.json")

    # 使用配置文件中的默认设备地址或让用户输入
    device_config = get_device_config()
    default_address = device_config['default_address']  # 从配置获取默认地址(两位数字格式)
    print(f"\n提示: 设备地址支持两种格式:")
    print(f"  1. 两位数字格式(01-99)，如'01'、'02'等")
    print(f"  2. 六字节格式(12位数字)，如'000000000001'或广播地址'000000000000'")
    user_address = input(f"请输入设备地址(默认为{default_address}): ")
    device_address = user_address.strip() if user_address.strip() else default_address
    print(f"使用设备地址: {device_address}")
    print(f"地址长度: {len(device_address)}位")

    # 打开串口
    ser = None
    try:
        print("\n正在初始化串口连接...")
        ser = getport(
            serial_config['port'], serial_config['baudrate'], serial_config['timeout'])

        if not ser.is_open:
            print("✗ 无法打开串口")
            exit(1)

        print("✓ 串口连接成功")

        # 读取设备时间
        print("\n正在读取设备时间...")
        time_result = read_device_time(ser, device_address, dlt_dict)

        if not time_result['success']:
            print(f"✗ 读取设备时间失败: {time_result['message']}")
        else:
            # 验证时间同步性
            sync_result = verify_time_sync(time_result['datetime'])

            # 如果不同步，询问是否重新校时
            if sync_result['success'] and sync_result['needs_sync']:
                choice = input("\n设备时间与系统时间不同步，是否执行重新校时? (y/n): ")
                if choice.lower() == 'y':
                    print("\n正在执行广播校时...")
                    sync_result = perform_time_sync()
                    if sync_result['success']:
                        print("✓ 校时完成")
                    else:
                        print(f"✗ 校时失败: {sync_result['message']}")
                else:
                    print("已取消校时操作")

            print("\n==========================================")
            print("        读取设备静态信息 (DLT645)        ")
            print("==========================================")

            extra_items = [
                "通信地址",
                "设备号",
                "资产管理编码",
                "额定电压",
                "额定电流/基本电流(In)",
                "最大（壳架）电流(Inm)",
                "设备型号",
                "生产日期",
                "协议版本号"
            ]

            # 先逐项读取并收集结果
            static_results = []
            for key in extra_items:
                if key not in dlt_dict:
                    print(f"[跳过] 配置中未找到键: {key}")
                    static_results.append((key, "配置缺失"))
                    continue

                print(f"\n>>> 正在读取: {key}")
                try:
                    value = cfReCmd(ser, device_address, key, dlt_dict)
                    static_results.append((key, value))
                except Exception as e:
                    err = f"读取失败: {e}"
                    print(f"[错误] {err}")
                    static_results.append((key, err))

            # 统一汇总打印结果
            print("\n************** 设备静态信息汇总 **************")
            for key, value in static_results:
                print(f"{key}: {value}")
            print("*******************************************")

    except Exception as e:
        print(f"✗ 发生错误: {str(e)}")
    finally:
        # 关闭串口
        if ser and ser.is_open:
            ser.close()
            print("\n✓ 串口已关闭")

    print("\n==========================================")
