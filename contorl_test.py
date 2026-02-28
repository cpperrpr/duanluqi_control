import serial
import time
import json
from pathlib import Path
import com_comm
from config_manager import get_config_manager


class ThreePhaseVoltageReader:
    """
    ABC三相电压数据读取器
    用于通过DLT645协议从智能设备读取三相电压数据
    使用 HexSerialCommunicator 进行串口通信
    """

    def __init__(self, dlt_json_path='dlt645.json', port='COM6', baudrate=2400):
        """
        初始化读取器

        Args:
            dlt_json_path: DLT645协议定义文件路径
            port: 串口号
            baudrate: 波特率
        """
        try:
            self.dlt_dict = com_comm.getdlt(dlt_json_path)
            self.serial_config = com_comm.get_serial_config()
            self.device_config = com_comm.get_device_config()
            self.port = port or self.serial_config.get('port', 'COM6')
            self.baudrate = baudrate or self.serial_config.get(
                'baudrate', 2400)
            print(f"✓ 三相电压读取器初始化成功 (串口: {self.port}, 波特率: {self.baudrate})")
        except Exception as e:
            print(f"✗ 初始化失败: {e}")
            raise

    def _build_read_command(self, address, command_name):
        """
        构造DLT645读取命令帧

        Args:
            address: 设备地址 (两位或12位)
            command_name: 命令名称 ('当前A相电压值' 等)

        Returns:
            str: 完整的十六进制命令字符串（含空格）
        """
        if command_name not in self.dlt_dict:
            return None

        cmdict = self.dlt_dict[command_name]

        # 构造地址字段 (6字节)
        if len(address) == 2:
            address_str = f"{address} 00 00 00 00 00"
        elif len(address) == 12:
            addr_parts = [address[i:i+2] for i in range(0, 12, 2)]
            address_str = ' '.join(addr_parts)
        else:
            address_str = address + " 00 00 00 00 00"

        # 构造数据标识 (DI0-DI3, 每个加0x33)
        di_parts = []
        for i in range(4):
            di_byte = int(cmdict[f'DI{i}'], 16) + 0x33
            di_parts.append(f'{di_byte:02X}')
        di = ' '.join(di_parts)

        # 构造命令帧 (去掉校验和前的部分)
        cmd = f'68 {address_str} 68 11 04 {di}'

        # 计算校验和
        cmd_bytes = bytes.fromhex(cmd.replace(' ', ''))
        checksum = sum(cmd_bytes) & 0xFF

        # 完整命令帧
        cmd_full = f'{cmd} {checksum:02X} 16'

        return cmd_full

    def _build_write_command(self, address, command_name, data_bytes):
        """
        构造DLT645写控制命令帧

        按照协议规范：
        - 功能：主站向从站请求动作控制
        - 控制码：C = 1CH
        - 数据域长度：L = 04H(DI) + 04H(密码) + 04H(操作者代码) + m数据
        - 数据域：DI0 DI1 DI2 DI3 + PA P0 P1 P2 + C0 C1 C2 C3 + DATA

        Args:
            address: 设备地址 (两位或12位)
            command_name: 命令名称 ('预约远程跳闸控制(0-99)' 等)
            data_bytes: 要写入的数据（字节列表或十六进制字符串）

        Returns:
            str: 完整的十六进制命令字符串（含空格）
        """
        if command_name not in self.dlt_dict:
            return None

        cmdict = self.dlt_dict[command_name]

        # 构造地址字段 (6字节)
        if len(address) == 2:
            address_str = f"{address} 00 00 00 00 00"
        elif len(address) == 12:
            addr_parts = [address[i:i+2] for i in range(0, 12, 2)]
            address_str = ' '.join(addr_parts)
        else:
            address_str = address + " 00 00 00 00 00"

        # 构造数据标识 (DI0-DI3, 每个加0x33)
        di_parts = []
        for i in range(4):
            di_byte = int(cmdict[f'DI{i}'], 16) + 0x33
            di_parts.append(f'{di_byte:02X}')
        di_hex = ''.join(di_parts)  # 不加空格，用于长度计算

        # 处理数据部分
        if isinstance(data_bytes, str):
            # 如果是十六进制字符串，直接使用
            data_hex = data_bytes.replace(' ', '')
        elif isinstance(data_bytes, (list, tuple)):
            # 如果是字节列表，转换为十六进制字符串
            data_hex = ''.join([f'{b:02X}' for b in data_bytes])
        elif isinstance(data_bytes, bytes):
            # 如果是字节对象，转换为十六进制字符串
            data_hex = data_bytes.hex().upper()
        else:
            data_hex = ''

        # 密码和操作者代码（都是00 00 00 00）
        password_hex = '33333333'  # PA P0 P1 P2
        operator_code_hex = '33333333'  # C0 C1 C2 C3

        # 按照协议构造数据域
        # 数据长度 = DI(4字节) + 密码(4字节) + 操作者代码(4字节) + 数据
        data_area_hex = di_hex + password_hex + operator_code_hex + data_hex
        data_len = len(data_area_hex) // 2
        length_hex = f'{data_len:02X}'

        # 构造命令帧（不含校验和）
        # 控制码：0x1C 表示主站向从站请求动作控制
        cmd = f'68 {address_str} 68 1C {length_hex} {data_area_hex}'

        # 对格式化显示用的命令字符串进行格式化处理
        cmd_formatted = f'68 {address_str} 68 1C {length_hex}'
        # 将数据区分成DI、密码、操作者代码、数据几段
        di_formatted = ' '.join([di_hex[i:i+2]
                                for i in range(0, len(di_hex), 2)])
        pwd_formatted = ' '.join([password_hex[i:i+2]
                                 for i in range(0, len(password_hex), 2)])
        op_formatted = ' '.join([operator_code_hex[i:i+2]
                                for i in range(0, len(operator_code_hex), 2)])
        data_formatted = ' '.join(
            [data_hex[i:i+2] for i in range(0, len(data_hex), 2)]) if data_hex else ''
        data_segment = ' '.join(
            filter(None, [di_formatted, pwd_formatted, op_formatted, data_formatted]))
        cmd_for_display = f'{cmd_formatted} {data_segment}'

        # 计算校验和（使用无空格的版本）
        cmd_bytes = bytes.fromhex(cmd.replace(' ', ''))
        checksum = sum(cmd_bytes) & 0xFF

        # 完整命令帧
        cmd_full = f'{cmd_for_display} {checksum:02X} 16'

        return cmd_full

    def read_voltage(self, phase, address=None, port=None, baudrate=None):
        """
        读取指定相的电压值（使用HexSerialCommunicator）

        Args:
            phase: 相位 ('A', 'B', 或 'C')
            address: 设备地址，不提供则使用配置中的默认地址
            port: 串口号，不提供则使用初始化时的值
            baudrate: 波特率，不提供则使用初始化时的值

        Returns:
            float/str: 电压值(单位V)或错误信息
        """
        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        # 确定命令字符串
        phase_map = {
            'A': '当前A相电压值',
            'B': '当前B相电压值',
            'C': '当前C相电压值'
        }

        if phase.upper() not in phase_map:
            return f"错误: 无效的相位 '{phase}'，请使用 'A', 'B' 或 'C'"

        command_name = phase_map[phase.upper()]

        comm = None
        try:
            print(f"\n开始读取{phase.upper()}相电压...")
            print(f"  设备地址: {address}")
            print(f"  串口: {port}")
            print(f"  波特率: {baudrate}")
            print(f"  命令: {command_name}")

            # 创建通信器
            comm = HexSerialCommunicator(port=port, baudrate=baudrate)

            # 打开串口
            if not comm.open():
                return f"错误: 无法打开串口 {port}"

            # 构造命令
            cmd = self._build_read_command(address, command_name)
            if not cmd:
                return f"错误: 无法构造命令 {command_name}"

            print(f"  命令帧: {cmd}")

            # 发送唤醒前导符
            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)

            # 发送命令并接收响应
            sent, response = comm.send_and_receive(cmd, receive_timeout=2)

            if not response:
                return f"错误: 读取{phase.upper()}相电压失败（设备无响应）"

            # Record successful communication
            try:
                com_comm.record_comm(command_name, cmd, response.hex())
            except Exception:
                pass

            # 解析响应数据
            voltage = self._parse_voltage_response(response, phase)
            return voltage

        except Exception as e:
            return f"错误: 读取{phase.upper()}相电压异常 - {str(e)}"
        finally:
            if comm:
                comm.close()

    def _parse_voltage_response(self, response_bytes, phase):
        """
        解析DLT645响应帧，提取电压值
        使用正确的BCD解码规则（减0x33）

        Args:
            response_bytes: 响应数据字节
            phase: 相位标识

        Returns:
            float: 电压值
        """
        try:
            resp_hex = response_bytes.hex().upper()
            print(f"  原始响应: {resp_hex}")

            # 查找帧结构: 68 ... 68 91 LL [DI3 DI2 DI1 DI0] [data] CS 16
            frame_end_idx = resp_hex.rfind('16')
            if frame_end_idx == -1:
                return f"错误: 无效响应帧格式（无帧结束标志）"

            # 查找第二个 68（数据帧起始）
            second_68_idx = resp_hex.rfind('68', 0, frame_end_idx)
            if second_68_idx == -1:
                return f"错误: 无效响应帧格式（无数据帧头）"

            # 查找第一个 68（地址帧起始）
            first_68_idx = resp_hex.rfind('68', 0, second_68_idx)
            if first_68_idx == -1:
                return f"错误: 无效响应帧格式（无地址帧头）"

            # 提取完整帧
            frame_hex = resp_hex[first_68_idx:frame_end_idx + 2]
            print(f"  完整帧: {frame_hex}")

            # 验证控制码（应该是 91）
            ctrl_code_idx = second_68_idx - first_68_idx + 2
            ctrl_code = frame_hex[ctrl_code_idx:ctrl_code_idx + 2]
            if ctrl_code != '91':
                return f"错误: 控制码异常 (期望91, 实际{ctrl_code})"

            # 获取数据长度
            len_idx = ctrl_code_idx + 2
            data_len = int(frame_hex[len_idx:len_idx + 2], 16)
            print(f"  数据长度: {data_len} 字节")

            # 提取数据区 (DI3 DI2 DI1 DI0 + 实际数据)
            data_start_idx = len_idx + 2
            data_area_hex = frame_hex[data_start_idx:data_start_idx + data_len * 2]
            print(f"  数据区(含DI): {data_area_hex}")

            # 跳过4字节的DI，取后续数据
            actual_data_hex = data_area_hex[8:]
            print(f"  实际数据(去DI): {actual_data_hex}")
            print(
                f"  以空格分隔: {' '.join([actual_data_hex[i:i+2] for i in range(0, len(actual_data_hex), 2)])}")

            # 调用BCD解码
            voltage = self._decode_bcd_voltage(actual_data_hex)
            return voltage

        except Exception as e:
            return f"错误: 解析响应异常 - {str(e)}"

    def _decode_bcd_voltage(self, data_hex):
        """
        按照DLT645标准解码BCD电压数据（使用减0x33规则）

        电压数据格式：XXX.X （3位整数 + 1位小数）
        长度：2字节（4个十进制数字）

        Args:
            data_hex (str): 十六进制数据字符串（已含0x33处理，长度应为4）

        Returns:
            float: 解码后的电压值
        """
        if not data_hex or len(data_hex) < 4:
            return f"错误: 数据不足 (长度={len(data_hex)}, 期望>=4)"

        try:
            # 1. 逐字节处理
            bcd_bytes = []
            for i in range(0, len(data_hex), 2):
                byte_hex = data_hex[i:i+2]
                byte_val = int(byte_hex, 16)
                byte_after_sub = byte_val - 0x33  # 减0x33得到原始BCD值
                bcd_bytes.append((byte_hex, byte_val, byte_after_sub))

            print(f"  BCD字节分析 (格式: XXX.X, 长度: 2字节):")

            # 2. 反转字节顺序（小端序处理）
            # 接收顺序：byte0, byte1（93 55表示后字节在前）
            # 处理顺序：应该反转为byte1, byte0（55 93表示高字节在前）
            if len(bcd_bytes) == 2:
                bcd_bytes = bcd_bytes[::-1]  # 反转列表
                print(f"  注意：字节已反转（小端序处理，93 55 → 55 93）")

            # 3. 转换为十进制数（4位数字）
            result = 0
            for byte_hex, byte_val, byte_after_sub in bcd_bytes:
                high = (byte_after_sub >> 4) & 0x0F
                low = byte_after_sub & 0x0F

                # 验证BCD有效性
                if high > 9 or low > 9:
                    return f"错误: 无效BCD ({byte_hex}→0x{byte_after_sub:02X}, 半字节值超过9)"

                result = result * 100 + high * 10 + low
                print(
                    f"    {byte_hex}(十进制{byte_val}) - 0x33 = 0x{byte_after_sub:02X} → {high}{low}")

            print(f"  组合的4位十进制: {result}")

            # 3. 根据格式处理小数位
            # 格式为 XXX.X，最后一位是小数，前三位是整数
            # 所以结果需要除以10
            # 例如：2260 → 226.0V, 2312 → 231.2V

            voltage = result / 10

            print(f"  按XXX.X格式处理: {result} ÷ 10 = {voltage:.1f}V")

            return voltage

        except Exception as e:
            return f"错误: BCD解码异常 - {str(e)}"

    def read_all_three_phase_voltages(self, address=None, port=None, baudrate=None):
        """
        一次性读取ABC三相电压值

        Args:
            address: 设备地址
            port: 串口号
            baudrate: 波特率

        Returns:
            dict: 包含三个相的电压值或错误信息
                  {
                      'A': 电压值(float)或错误信息(str),
                      'B': 电压值(float)或错误信息(str),
                      'C': 电压值(float)或错误信息(str),
                      'timestamp': 读取时间戳
                  }
        """
        # 使用配置中的值如果未提供
        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        results = {
            'A': None,
            'B': None,
            'C': None,
            'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
        }

        print("\n" + "="*60)
        print("开始读取ABC三相电压数据")
        print("="*60)

        # 逐个读取三个相的数据
        for phase in ['A', 'B', 'C']:
            voltage = self.read_voltage(phase, address, port, baudrate)
            results[phase] = voltage
            print(f"{phase}相结果: {voltage}")
            time.sleep(0.5)  # 相位间隔，避免串口冲突

        print("="*60)
        return results

    def read_current(self, phase, address=None, port=None, baudrate=None):
        """
        读取指定相的电流值（使用HexSerialCommunicator）

        Args:
            phase: 相位 ('A', 'B', 或 'C')
            address: 设备地址，不提供则使用配置中的默认地址
            port: 串口号，不提供则使用初始化时的值
            baudrate: 波特率，不提供则使用初始化时的值

        Returns:
            float/str: 电流值(单位A)或错误信息
        """
        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        # 确定命令字符串
        phase_map = {
            'A': '当前A相电流值',
            'B': '当前B相电流值',
            'C': '当前C相电流值'
        }

        if phase.upper() not in phase_map:
            return f"错误: 无效的相位 '{phase}'，请使用 'A', 'B' 或 'C'"

        command_name = phase_map[phase.upper()]

        comm = None
        try:
            print(f"\n开始读取{phase.upper()}相电流...")
            print(f"  设备地址: {address}")
            print(f"  串口: {port}")
            print(f"  波特率: {baudrate}")
            print(f"  命令: {command_name}")

            # 创建通信器
            comm = HexSerialCommunicator(port=port, baudrate=baudrate)

            # 打开串口
            if not comm.open():
                return f"错误: 无法打开串口 {port}"

            # 构造命令
            cmd = self._build_read_command(address, command_name)
            if not cmd:
                return f"错误: 无法构造命令 {command_name}"

            print(f"  命令帧: {cmd}")

            # 发送唤醒前导符
            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)

            # 发送命令并接收响应
            sent, response = comm.send_and_receive(cmd, receive_timeout=2)

            if not response:
                return f"错误: 读取{phase.upper()}相电流失败（设备无响应）"

            # 解析响应数据
            current = self._parse_current_response(response, phase)
            try:
                com_comm.record_comm(command_name, cmd, response.hex())
            except Exception:
                pass
            return current

        except Exception as e:
            return f"错误: 读取{phase.upper()}相电流异常 - {str(e)}"
        finally:
            if comm:
                comm.close()

    def read_residual_current(self, address=None, port=None, baudrate=None):
        """
        读取设备的当前剩余电流（单位 mA）

        Returns:
            float/str: 剩余电流值(mA)或错误信息
        """
        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        comm = None
        try:
            print("\n开始读取当前剩余电流...")
            print(f"  设备地址: {address}")
            print(f"  串口: {port}")
            print(f"  波特率: {baudrate}")

            # 创建通信器
            comm = HexSerialCommunicator(port=port, baudrate=baudrate)

            # 打开串口
            if not comm.open():
                return f"错误: 无法打开串口 {port}"

            # 构造命令
            cmd = self._build_read_command(address, '当前剩余电流')
            if not cmd:
                return f"错误: 无法构造命令 当前剩余电流"

            print(f"  命令帧: {cmd}")

            # 发送唤醒前导符
            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)

            # 发送命令并接收响应
            sent, response = comm.send_and_receive(cmd, receive_timeout=2)

            if not response:
                return f"错误: 读取当前剩余电流失败（设备无响应）"

            # Record successful communication
            try:
                com_comm.record_comm('当前剩余电流', cmd, response.hex())
            except Exception:
                pass

            # 解析响应数据
            residual = self._parse_residual_response(response)
            return residual

        except Exception as e:
            return f"错误: 读取当前剩余电流异常 - {str(e)}"
        finally:
            if comm:
                comm.close()

    def read_communication_address(self, address=None, port=None, baudrate=None):
        """
        读取设备的通信地址（ASCII/BCD 格式，来自 DLT 字典的 '通信地址' 项）
        """
        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        comm = None
        try:
            comm = HexSerialCommunicator(port=port, baudrate=baudrate)
            if not comm.open():
                return f"错误: 无法打开串口 {port}"

            cmd = self._build_read_command(address, '通信地址')
            if not cmd:
                return f"错误: 无法构造命令 通信地址"

            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)
            sent, response = comm.send_and_receive(cmd, receive_timeout=2)
            if not response:
                return f"错误: 读取通信地址失败（设备无响应）"

            # decode using local generic decoder (avoids external reDecode)
            cmdict = self.dlt_dict.get('通信地址')
            if not cmdict:
                return f"错误: DLT 字典中未定义 通信地址"
            decoded = self._decode_generic_response(response, cmdict)
            try:
                com_comm.record_comm('通信地址', cmd, response.hex())
            except Exception:
                pass
            return decoded
        except Exception as e:
            return f"错误: 读取通信地址异常 - {str(e)}"
        finally:
            if comm:
                comm.close()

    def read_device_number(self, address=None, port=None, baudrate=None):
        """读取设备号（DLT 列表中的 '设备号'）"""
        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        comm = None
        try:
            comm = HexSerialCommunicator(port=port, baudrate=baudrate)
            if not comm.open():
                return f"错误: 无法打开串口 {port}"

            cmd = self._build_read_command(address, '设备号')
            if not cmd:
                return f"错误: 无法构造命令 设备号"

            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)
            sent, response = comm.send_and_receive(cmd, receive_timeout=2)
            if not response:
                return f"错误: 读取设备号失败（设备无响应）"
            try:
                com_comm.record_comm('设备号', cmd, response.hex())
            except Exception:
                pass

            cmdict = self.dlt_dict.get('设备号')
            if not cmdict:
                return f"错误: DLT 字典中未定义 设备号"
            decoded = self._decode_generic_response(response, cmdict)
            try:
                com_comm.record_comm('设备号', cmd, response.hex())
            except Exception:
                pass
            return decoded
        except Exception as e:
            return f"错误: 读取设备号异常 - {str(e)}"
        finally:
            if comm:
                comm.close()

    def read_asset_code(self, address=None, port=None, baudrate=None):
        """读取资产管理编码（如果设备支持）"""
        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        comm = None
        try:
            comm = HexSerialCommunicator(port=port, baudrate=baudrate)
            if not comm.open():
                return f"错误: 无法打开串口 {port}"

            cmd = self._build_read_command(address, '资产管理编码')
            if not cmd:
                return f"错误: 无法构造命令 资产管理编码"

            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)
            sent, response = comm.send_and_receive(cmd, receive_timeout=2)
            if not response:
                return f"错误: 读取资产管理编码失败（设备无响应）"
            try:
                com_comm.record_comm('资产管理编码', cmd, response.hex())
            except Exception:
                pass

            cmdict = self.dlt_dict.get('资产管理编码')
            if not cmdict:
                return f"错误: DLT 字典中未定义 资产管理编码"
            decoded = self._decode_generic_response(response, cmdict)
            try:
                com_comm.record_comm('资产管理编码', cmd, response.hex())
            except Exception:
                pass
            return decoded
        except Exception as e:
            return f"错误: 读取资产管理编码异常 - {str(e)}"
        finally:
            if comm:
                comm.close()

    def _parse_scan_response(self, response_bytes, cmdict):
        """设备扫描场景的独立响应解析函数。"""
        if not response_bytes or not cmdict:
            return '-1'
        try:
            resp_hex = response_bytes.hex().upper()
            frame_end_idx = resp_hex.rfind('16')
            if frame_end_idx == -1:
                return '-1'

            second_68_idx = resp_hex.rfind('68', 0, frame_end_idx)
            if second_68_idx == -1:
                return '-1'

            first_68_idx = resp_hex.rfind('68', 0, second_68_idx)
            if first_68_idx == -1:
                return '-1'

            return com_comm.reDecode(response_bytes, cmdict)
        except Exception:
            return '-1'

    def _send_scan_command(self, comm, address, command_name, receive_timeout=2):
        """设备扫描场景：发送读取命令并返回解析结果。"""
        try:
            cmd = self._build_read_command(address, command_name)
            if not cmd:
                return '-1'

            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)
            _, response = comm.send_and_receive(
                cmd, receive_timeout=receive_timeout)
            if not response:
                return '-1'

            cmdict = self.dlt_dict.get(command_name)
            decoded = self._parse_scan_response(response, cmdict)

            try:
                com_comm.record_comm(command_name, cmd, response.hex())
            except Exception:
                pass

            return decoded
        except Exception:
            return '-1'

    def scan_devices(self, port=None, baudrate=None, addresses=None):
        """扫描设备并返回基础信息列表。

        Returns:
            dict: {'devices': [...]} 或 {'error': '...'}
        """
        if port is None:
            port = self.serial_config.get('port', self.port)
        if baudrate is None:
            baudrate = self.serial_config.get('baudrate', self.baudrate)
        if addresses is None:
            addresses = self.device_config.get('scan_addresses', [])

        comm = HexSerialCommunicator(port=port, baudrate=baudrate)
        if not comm.open():
            return {'error': f'无法打开串口 {port}'}

        devices = []
        try:
            for addr in addresses:
                try:
                    comm_addr = self._send_scan_command(comm, addr, '通信地址')
                    device_no = self._send_scan_command(comm, addr, '设备号')
                    asset = self._send_scan_command(comm, addr, '资产管理编码')

                    # 三项都失败视为该地址无设备
                    if comm_addr == '-1' and device_no == '-1' and asset == '-1':
                        continue

                    devices.append({
                        'address': addr,
                        'communication_address': comm_addr,
                        'device_no': device_no,
                        'asset_code': asset
                    })
                except Exception:
                    continue
        finally:
            comm.close()

        return {'devices': devices}

    def read_control_word(self, index, address=None, port=None, baudrate=None):
        """Read control word N (1-4) and return integer value or error string."""
        if index not in (1, 2, 3, 4):
            return f"错误: 不支持的控制字索引 {index}"
        name = f'控制字 {index}'

        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        comm = None
        try:
            comm = HexSerialCommunicator(port=port, baudrate=baudrate)
            if not comm.open():
                return f"错误: 无法打开串口 {port}"

            cmd = self._build_read_command(address, name)
            if not cmd:
                return f"错误: 无法构造命令 {name}"

            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)
            sent, response = comm.send_and_receive(cmd, receive_timeout=2)
            if not response:
                return f"错误: 读取{name}失败（设备无响应）"
            try:
                com_comm.record_comm(name, cmd, response.hex())
            except Exception:
                pass

            # parse frame similarly to other parsers to extract actual data hex
            resp_hex = response.hex().upper()
            frame_end_idx = resp_hex.rfind('16')
            if frame_end_idx == -1:
                return f"错误: 无效响应帧格式（无帧结束标志）"
            second_68_idx = resp_hex.rfind('68', 0, frame_end_idx)
            if second_68_idx == -1:
                return f"错误: 无效响应帧格式（无数据帧头）"
            first_68_idx = resp_hex.rfind('68', 0, second_68_idx)
            if first_68_idx == -1:
                return f"错误: 无效响应帧格式（无地址帧头）"
            frame_hex = resp_hex[first_68_idx:frame_end_idx + 2]
            ctrl_code_idx = second_68_idx - first_68_idx + 2
            ctrl_code = frame_hex[ctrl_code_idx:ctrl_code_idx + 2]
            if ctrl_code != '91':
                return f"错误: 控制码异常 (期望91, 实际{ctrl_code})"
            len_idx = ctrl_code_idx + 2
            data_len = int(frame_hex[len_idx:len_idx + 2], 16)
            data_start_idx = len_idx + 2
            data_area_hex = frame_hex[data_start_idx:data_start_idx + data_len * 2]
            actual_data_hex = data_area_hex[8:]
            if len(actual_data_hex) < 2:
                return f"错误: 数据长度不足 ({actual_data_hex})"
            # control words are 1 byte
            byte_hex = actual_data_hex[:2]
            try:
                value = int(byte_hex, 16)
                return value
            except Exception as e:
                return f"错误: 解析控制字异常 - {e}"
        except Exception as e:
            return f"错误: 读取{name}异常 - {str(e)}"
        finally:
            if comm:
                comm.close()

    def write_control_word(self, index, value, address=None, port=None, baudrate=None):
        """Write control word N (1-4) with given integer value (0-255)."""
        if index not in (1, 2, 3, 4):
            return {'error': f'不支持的控制字索引 {index}'}
        name = f'控制字 {index}'

        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        # prepare 1-byte data, and add 0x33 per protocol for data bytes
        b = int(value) & 0xFF
        data_bytes = [(b + 0x33) & 0xFF]

        comm = None
        try:
            comm = HexSerialCommunicator(port=port, baudrate=baudrate)
            if not comm.open():
                return {'error': f"无法打开串口 {port}"}

            cmd = self._build_write_command(address, name, data_bytes)
            if not cmd:
                return {'error': f"无法构造命令 {name}"}

            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)
            sent, response = comm.send_and_receive(cmd, receive_timeout=2)
            if not response:
                return {'error': "设备无响应"}
            try:
                com_comm.record_comm(name, cmd, response.hex())
            except Exception:
                pass
            # record control communication
            try:
                com_comm.record_comm(name, cmd, response.hex())
            except Exception:
                pass

            resp_hex = response.hex().upper()
            if '9C' in resp_hex:
                return {'success': True, 'value': b}
            else:
                return {'error': f'设备响应异常: {resp_hex}'}
        except Exception as e:
            return {'error': f'写入异常 - {str(e)}'}
        finally:
            if comm:
                comm.close()

    def _parse_current_response(self, response_bytes, phase):
        """
        解析DLT645响应帧，提取电流值

        Args:
            response_bytes: 响应数据字节
            phase: 相位标识

        Returns:
            float: 电流值
        """
        try:
            resp_hex = response_bytes.hex().upper()
            print(f"  原始响应: {resp_hex}")

            # 查找帧结构: 68 ... 68 91 LL [DI3 DI2 DI1 DI0] [data] CS 16
            frame_end_idx = resp_hex.rfind('16')
            if frame_end_idx == -1:
                return f"错误: 无效响应帧格式（无帧结束标志）"

            # 查找第二个 68（数据帧起始）
            second_68_idx = resp_hex.rfind('68', 0, frame_end_idx)
            if second_68_idx == -1:
                return f"错误: 无效响应帧格式（无数据帧头）"

            # 查找第一个 68（地址帧起始）
            first_68_idx = resp_hex.rfind('68', 0, second_68_idx)
            if first_68_idx == -1:
                return f"错误: 无效响应帧格式（无地址帧头）"

            # 提取完整帧
            frame_hex = resp_hex[first_68_idx:frame_end_idx + 2]
            print(f"  完整帧: {frame_hex}")

            # 验证控制码（应该是 91）
            ctrl_code_idx = second_68_idx - first_68_idx + 2
            ctrl_code = frame_hex[ctrl_code_idx:ctrl_code_idx + 2]
            if ctrl_code != '91':
                return f"错误: 控制码异常 (期望91, 实际{ctrl_code})"

            # 获取数据长度
            len_idx = ctrl_code_idx + 2
            data_len = int(frame_hex[len_idx:len_idx + 2], 16)
            print(f"  数据长度: {data_len} 字节")

            # 提取数据区 (DI3 DI2 DI1 DI0 + 实际数据)
            data_start_idx = len_idx + 2
            data_area_hex = frame_hex[data_start_idx:data_start_idx + data_len * 2]
            print(f"  数据区(含DI): {data_area_hex}")

            # 跳过4字节的DI，取后续数据
            actual_data_hex = data_area_hex[8:]
            print(f"  实际数据(去DI): {actual_data_hex}")
            print(
                f"  以空格分隔: {' '.join([actual_data_hex[i:i+2] for i in range(0, len(actual_data_hex), 2)])}")

            # 调用BCD解码
            current = self._decode_bcd_current(actual_data_hex)
            return current

        except Exception as e:
            return f"错误: 解析响应异常 - {str(e)}"

    def _parse_residual_response(self, response_bytes):
        """
        解析剩余电流响应帧
        """
        try:
            resp_hex = response_bytes.hex().upper()
            print(f"  原始响应: {resp_hex}")

            # 查找帧结构: 68 ... 68 91 LL [DI3 DI2 DI1 DI0] [data] CS 16
            frame_end_idx = resp_hex.rfind('16')
            if frame_end_idx == -1:
                return f"错误: 无效响应帧格式（无帧结束标志）"

            # 查找第二个 68（数据帧起始）
            second_68_idx = resp_hex.rfind('68', 0, frame_end_idx)
            if second_68_idx == -1:
                return f"错误: 无效响应帧格式（无数据帧头）"

            # 查找第一个 68（地址帧起始）
            first_68_idx = resp_hex.rfind('68', 0, second_68_idx)
            if first_68_idx == -1:
                return f"错误: 无效响应帧格式（无地址帧头）"

            # 提取完整帧
            frame_hex = resp_hex[first_68_idx:frame_end_idx + 2]
            print(f"  完整帧: {frame_hex}")

            # 验证控制码（应该是 91）
            ctrl_code_idx = second_68_idx - first_68_idx + 2
            ctrl_code = frame_hex[ctrl_code_idx:ctrl_code_idx + 2]
            if ctrl_code != '91':
                return f"错误: 控制码异常 (期望91, 实际{ctrl_code})"

            # 获取数据长度
            len_idx = ctrl_code_idx + 2
            data_len = int(frame_hex[len_idx:len_idx + 2], 16)
            print(f"  数据长度: {data_len} 字节")

            # 提取数据区 (DI3 DI2 DI1 DI0 + 实际数据)
            data_start_idx = len_idx + 2
            data_area_hex = frame_hex[data_start_idx:data_start_idx + data_len * 2]
            print(f"  数据区(含DI): {data_area_hex}")

            # 跳过4字节的DI，取后续数据
            actual_data_hex = data_area_hex[8:]
            print(f"  实际数据(去DI): {actual_data_hex}")
            print(
                f"  以空格分隔: {' '.join([actual_data_hex[i:i+2] for i in range(0, len(actual_data_hex), 2)])}")

            # 调用 BCD 解码（2字节，单位 mA）
            residual = self._decode_bcd_residual(actual_data_hex)
            return residual

        except Exception as e:
            return f"错误: 解析响应异常 - {str(e)}"

    def _decode_bcd_current(self, data_hex):
        """
        按照DLT645标准解码BCD电流数据（使用减0x33规则）

        电流数据格式：XXXX.XX （4位整数 + 2位小数）
        长度：3字节（6个十进制数字）
        注意：字节顺序为小端序（低字节在前）

        Args:
            data_hex (str): 十六进制数据字符串，长度应为6

        Returns:
            float: 解码后的电流值
        """
        if not data_hex or len(data_hex) < 6:
            return f"错误: 数据不足 (长度={len(data_hex)}, 期望>=6)"

        try:
            # 1. 提取三个字节并减0x33
            bcd_bytes = []
            for i in range(0, min(6, len(data_hex)), 2):
                byte_hex = data_hex[i:i+2]
                byte_val = int(byte_hex, 16)
                byte_after_sub = byte_val - 0x33
                bcd_bytes.append((byte_hex, byte_val, byte_after_sub))

            print(f"  BCD字节分析 (格式: XXXX.XX, 长度: 3字节):")

            # 2. 反转字节顺序（小端序处理）
            if len(bcd_bytes) == 3:
                bcd_bytes = bcd_bytes[::-1]
                print(f"  注意：字节已反转（小端序处理）")

            # 3. 转换为十进制数（6位数字）
            result = 0
            for byte_hex, byte_val, byte_after_sub in bcd_bytes:
                high = (byte_after_sub >> 4) & 0x0F
                low = byte_after_sub & 0x0F

                # 验证BCD有效性
                if high > 9 or low > 9:
                    return f"错误: 无效BCD ({byte_hex}→0x{byte_after_sub:02X}, 半字节值超过9)"

                result = result * 100 + high * 10 + low
                print(
                    f"    {byte_hex}(十进制{byte_val}) - 0x33 = 0x{byte_after_sub:02X} → {high}{low}")

            print(f"  组合的6位十进制: {result}")

            # 4. 根据格式处理小数位
            # 格式为 XXXX.XX，最后两位是小数
            current = result / 100

            print(f"  按XXXX.XX格式处理: {result} ÷ 100 = {current:.2f}A")

            return current

        except Exception as e:
            return f"错误: BCD解码异常 - {str(e)}"

    def _decode_bcd_residual(self, data_hex):
        """
        解码剩余电流的BCD数据（2字节 -> 4位十进制，单位 mA）
        """
        if not data_hex or len(data_hex) < 4:
            return f"错误: 数据不足 (长度={len(data_hex)}, 期望>=4)"

        try:
            bcd_bytes = []
            for i in range(0, 4, 2):
                byte_hex = data_hex[i:i+2]
                byte_val = int(byte_hex, 16)
                byte_after_sub = (byte_val - 0x33) & 0xFF
                bcd_bytes.append((byte_hex, byte_val, byte_after_sub))

            # 小端序处理：接收顺序低字节在前，反转为高字节在前
            bcd_bytes = bcd_bytes[::-1]

            result = 0
            for byte_hex, byte_val, byte_after_sub in bcd_bytes:
                high = (byte_after_sub >> 4) & 0x0F
                low = byte_after_sub & 0x0F
                if high > 9 or low > 9:
                    return f"错误: 无效BCD ({byte_hex}→0x{byte_after_sub:02X}, 半字节值超过9)"
                result = result * 100 + high * 10 + low

            # 返回 mA（整数）
            return result

        except Exception as e:
            return f"错误: BCD解码异常 - {str(e)}"

    def read_all_three_phase_currents(self, address=None, port=None, baudrate=None):
        """
        一次性读取ABC三相电流值

        Args:
            address: 设备地址
            port: 串口号
            baudrate: 波特率

        Returns:
            dict: 包含三个相的电流值或错误信息
        """
        # 使用配置中的值如果未提供
        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        results = {
            'A': None,
            'B': None,
            'C': None,
            'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
        }

        print("\n" + "="*60)
        print("开始读取ABC三相电流数据")
        print("="*60)

        # 逐个读取三个相的数据
        for phase in ['A', 'B', 'C']:
            current = self.read_current(phase, address, port, baudrate)
            results[phase] = current
            print(f"{phase}相结果: {current}")
            time.sleep(0.5)  # 相位间隔，避免串口冲突

        print("="*60)
        return results

    def read_residual_current(self, address=None, port=None, baudrate=None):
        """
        读取设备当前剩余电流（单位 mA）

        Returns:
            float/str: 剩余电流值(mA)或错误信息
        """
        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        command_name = '当前剩余电流'

        comm = None
        try:
            print(f"\n开始读取剩余电流...")
            print(f"  设备地址: {address}")
            print(f"  串口: {port}")
            print(f"  波特率: {baudrate}")
            print(f"  命令: {command_name}")

            comm = HexSerialCommunicator(port=port, baudrate=baudrate)
            if not comm.open():
                return f"错误: 无法打开串口 {port}"

            cmd = self._build_read_command(address, command_name)
            if not cmd:
                return f"错误: 无法构造命令 {command_name}"

            print(f"  命令帧: {cmd}")

            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)

            sent, response = comm.send_and_receive(cmd, receive_timeout=2)
            if not response:
                return f"错误: 读取剩余电流失败（设备无响应）"

            # 记录剩余电流请求帧与应答帧到 responses.json
            try:
                com_comm.record_comm(command_name, cmd, response.hex())
            except Exception:
                pass

            # 解析响应
            residual = self._parse_residual_response(response)
            return residual

        except Exception as e:
            return f"错误: 读取剩余电流异常 - {str(e)}"
        finally:
            if comm:
                comm.close()

    def _parse_residual_response(self, response_bytes):
        """
        解析DLT645响应帧，提取剩余电流值（单位 mA）
        """
        try:
            resp_hex = response_bytes.hex().upper()
            print(f"  原始响应: {resp_hex}")

            frame_end_idx = resp_hex.rfind('16')
            if frame_end_idx == -1:
                return f"错误: 无效响应帧格式（无帧结束标志）"

            second_68_idx = resp_hex.rfind('68', 0, frame_end_idx)
            if second_68_idx == -1:
                return f"错误: 无效响应帧格式（无数据帧头）"

            first_68_idx = resp_hex.rfind('68', 0, second_68_idx)
            if first_68_idx == -1:
                return f"错误: 无效响应帧格式（无地址帧头）"

            frame_hex = resp_hex[first_68_idx:frame_end_idx + 2]
            print(f"  完整帧: {frame_hex}")

            ctrl_code_idx = second_68_idx - first_68_idx + 2
            ctrl_code = frame_hex[ctrl_code_idx:ctrl_code_idx + 2]
            if ctrl_code != '91':
                return f"错误: 控制码异常 (期望91, 实际{ctrl_code})"

            len_idx = ctrl_code_idx + 2
            data_len = int(frame_hex[len_idx:len_idx + 2], 16)
            print(f"  数据长度: {data_len} 字节")

            data_start_idx = len_idx + 2
            data_area_hex = frame_hex[data_start_idx:data_start_idx + data_len * 2]
            print(f"  数据区(含DI): {data_area_hex}")

            actual_data_hex = data_area_hex[8:]
            print(f"  实际数据(去DI): {actual_data_hex}")

            # 调用BCD解码，按 dlt645.json 的配置，单位 mA，长 2 字节
            residual = self._decode_bcd_residual(actual_data_hex)
            return residual

        except Exception as e:
            return f"错误: 解析响应异常 - {str(e)}"

    def _decode_bcd_residual(self, data_hex):
        """
        解码剩余电流的BCD数据（按 DLT645，减0x33）。
        假设数据为 2 字节（4 位十进制），表示 mA。
        """
        if not data_hex or len(data_hex) < 4:
            return f"错误: 数据不足 (长度={len(data_hex)}, 期望>=4)"

        try:
            # 逐字节处理并减0x33
            bcd_bytes = []
            for i in range(0, min(4, len(data_hex)), 2):
                byte_hex = data_hex[i:i+2]
                byte_val = int(byte_hex, 16)
                byte_after_sub = byte_val - 0x33
                bcd_bytes.append((byte_hex, byte_val, byte_after_sub))

            # 小端序处理（反转）
            if len(bcd_bytes) == 2:
                bcd_bytes = bcd_bytes[::-1]

            result = 0
            for byte_hex, byte_val, byte_after_sub in bcd_bytes:
                high = (byte_after_sub >> 4) & 0x0F
                low = byte_after_sub & 0x0F
                if high > 9 or low > 9:
                    return f"错误: 无效BCD ({byte_hex}→0x{byte_after_sub:02X})"
                result = result * 100 + high * 10 + low

            # 剩余电流以 mA 为单位，返回整数或浮点
            return float(result)
        except Exception as e:
            return f"错误: 解析响应异常 - {str(e)}"

    def _decode_generic_response(self, response_bytes, cmdict=None):
        """
        通用的DLT645响应解析器：提取完整帧、控制码和实际数据区（去掉DI域）

        返回:
            dict: {'frame': <完整帧HEX>, 'ctrl': <控制码>, 'data': <实际数据HEX>} 或者错误字符串
        """
        try:
            resp_hex = response_bytes.hex().upper()

            frame_end_idx = resp_hex.rfind('16')
            if frame_end_idx == -1:
                return f"错误: 无效响应帧格式（无帧结束标志）"

            second_68_idx = resp_hex.rfind('68', 0, frame_end_idx)
            if second_68_idx == -1:
                return f"错误: 无效响应帧格式（无数据帧头）"

            first_68_idx = resp_hex.rfind('68', 0, second_68_idx)
            if first_68_idx == -1:
                return f"错误: 无效响应帧格式（无地址帧头）"

            frame_hex = resp_hex[first_68_idx:frame_end_idx + 2]

            ctrl_code_idx = second_68_idx - first_68_idx + 2
            ctrl_code = frame_hex[ctrl_code_idx:ctrl_code_idx + 2]

            len_idx = ctrl_code_idx + 2
            data_len = int(frame_hex[len_idx:len_idx + 2], 16)
            data_start_idx = len_idx + 2
            data_area_hex = frame_hex[data_start_idx:data_start_idx + data_len * 2]

            # 跳过4字节的DI，取实际数据
            actual_data_hex = data_area_hex[8:]

            return {'frame': frame_hex, 'ctrl': ctrl_code, 'data': actual_data_hex}

        except Exception as e:
            return f"错误: 通用解析异常 - {str(e)}"

    def format_current_results(self, results):
        """
        格式化电流读取结果

        Args:
            results: read_all_three_phase_currents() 的返回值

        Returns:
            str: 格式化的结果字符串
        """
        output = f"\n{'='*60}\n"
        output += f"ABC三相电流读取结果\n"
        output += f"读取时间: {results['timestamp']}\n"
        output += f"{'='*60}\n"

        for phase in ['A', 'B', 'C']:
            value = results[phase]
            if isinstance(value, float):
                output += f"  {phase}相电流: {value:.1f} A\n"
            elif isinstance(value, str) and '错误' in value:
                output += f"  {phase}相电流: {value}\n"
            else:
                output += f"  {phase}相电流: {value}\n"

        output += f"{'='*60}\n"
        return output

    def format_voltage_results(self, results):
        """
        格式化电压读取结果

        Args:
            results: read_all_three_phase_voltages() 的返回值

        Returns:
            str: 格式化的结果字符串
        """
        output = f"\n{'='*60}\n"
        output += f"ABC三相电压读取结果\n"
        output += f"读取时间: {results['timestamp']}\n"
        output += f"{'='*60}\n"

        for phase in ['A', 'B', 'C']:
            value = results[phase]
            if isinstance(value, float):
                output += f"  {phase}相电压: {value:.2f} V\n"
            elif isinstance(value, str) and '错误' in value:
                output += f"  {phase}相电压: {value}\n"
            else:
                output += f"  {phase}相电压: {value}\n"

        output += f"{'='*60}\n"
        return output

    def read_device_status(self, address=None, port=None, baudrate=None):
        """
        读取设备运行状态字1

        运行状态字1格式 (1字节):
        - Bit 7: 告警状态 (0=无告警, 1=有告警)
        - Bit 6-5: 闸位状态 (00=合闸, 01=保留, 10=重合闸, 11=闭锁跳闸)
        - Bit 4-0: 跳闸/告警原因 (5位二进制)

        Args:
            address: 设备地址
            port: 串口号
            baudrate: 波特率

        Returns:
            dict: 解析后的状态信息或错误信息
        """
        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        comm = None
        try:
            print("\n开始读取设备运行状态...")
            print(f"  设备地址: {address}")
            print(f"  串口: {port}")
            print(f"  波特率: {baudrate}")
            print(f"  命令: 运行状态字1")

            # 创建通信器
            comm = HexSerialCommunicator(port=port, baudrate=baudrate)

            # 打开串口
            if not comm.open():
                return {'error': f"无法打开串口 {port}"}

            # 构造命令
            cmd = self._build_read_command(address, '运行状态字1')
            if not cmd:
                return {'error': "无法构造命令（运行状态字1未定义）"}

            print(f"  命令帧: {cmd}")

            # 发送唤醒前导符
            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)

            # 发送命令并接收响应
            sent, response = comm.send_and_receive(cmd, receive_timeout=2)

            if not response:
                return {'error': "设备无响应"}

            # Record successful communication for device status
            try:
                com_comm.record_comm('运行状态字1', cmd, response.hex())
            except Exception:
                pass

            # 解析响应数据
            status = self._parse_status_response(response)
            return status

        except Exception as e:
            return {'error': f"读取状态异常 - {str(e)}"}
        finally:
            if comm:
                comm.close()

    def _parse_status_response(self, response_bytes):
        """
        解析运行状态字响应帧

        Args:
            response_bytes: 响应数据字节

        Returns:
            dict: 解析后的状态信息
        """
        try:
            resp_hex = response_bytes.hex().upper()
            print(f"  原始响应: {resp_hex}")

            # 查找帧结构: 68 ... 68 91 LL [DI3 DI2 DI1 DI0] [data] CS 16
            frame_end_idx = resp_hex.rfind('16')
            if frame_end_idx == -1:
                return {'error': "无效响应帧格式（无帧结束标志）"}

            # 查找第二个 68（数据帧起始）
            second_68_idx = resp_hex.rfind('68', 0, frame_end_idx)
            if second_68_idx == -1:
                return {'error': "无效响应帧格式（无数据帧头）"}

            # 查找第一个 68（地址帧起始）
            first_68_idx = resp_hex.rfind('68', 0, second_68_idx)
            if first_68_idx == -1:
                return {'error': "无效响应帧格式（无地址帧头）"}

            # 提取完整帧
            frame_hex = resp_hex[first_68_idx:frame_end_idx + 2]
            print(f"  完整帧: {frame_hex}")

            # 验证控制码（应该是 91）
            ctrl_code_idx = second_68_idx - first_68_idx + 2
            ctrl_code = frame_hex[ctrl_code_idx:ctrl_code_idx + 2]
            if ctrl_code != '91':
                return {'error': f"控制码异常 (期望91, 实际{ctrl_code})"}

            # 获取数据长度
            len_idx = ctrl_code_idx + 2
            data_len = int(frame_hex[len_idx:len_idx + 2], 16)
            print(f"  数据长度: {data_len} 字节")

            # 提取数据区 (DI3 DI2 DI1 DI0 + 实际数据)
            data_start_idx = len_idx + 2
            data_area_hex = frame_hex[data_start_idx:data_start_idx + data_len * 2]
            print(f"  数据区(含DI): {data_area_hex}")

            # 跳过4字节的DI，取后续数据
            actual_data_hex = data_area_hex[8:]
            print(f"  实际数据(去DI): {actual_data_hex}")

            # 解码二进制状态数据
            status = self._decode_binary_status(actual_data_hex)
            status['timestamp'] = time.strftime('%Y-%m-%d %H:%M:%S')
            return status

        except Exception as e:
            return {'error': f"解析响应异常 - {str(e)}"}

    def _decode_binary_status(self, data_hex):
        """
        解码运行状态字1的二进制数据

        运行状态字1 (1字节):
        - Bit 7: 告警状态 (0=无告警, 1=有告警)
        - Bit 6-5: 闸位状态 (00=合闸, 01=保留, 10=重合闸, 11=闭锁跳闸)
        - Bit 4-0: 跳闸/告警原因编码

        Args:
            data_hex: 十六进制字符串（应为2字符，代表1字节）

        Returns:
            dict: 包含解析结果的字典
        """
        try:
            if not data_hex or len(data_hex) < 2:
                return {'error': f"数据不足 (长度={len(data_hex)}, 期望=2)"}

            # 取第一个字节（运行状态字1只有1字节）
            status_byte_hex = data_hex[0:2]
            status_byte = int(status_byte_hex, 16)

            print(f"  状态字节: 0x{status_byte:02X} (二进制: {bin(status_byte)})")

            # 提取各个位
            alarm_status = (status_byte >> 7) & 0x01
            gate_status = (status_byte >> 5) & 0x03
            fault_reason = status_byte & 0x1F

            print(f"    - Bit 7 (告警状态): {alarm_status}")
            print(f"    - Bit 6-5 (闸位状态): {gate_status:02b}")
            print(f"    - Bit 4-0 (故障原因): {fault_reason:05b}")

            # 解释各个部分
            result = {
                'status_byte': f"0x{status_byte:02X}",
                'binary': bin(status_byte),
            }

            # 1. 告警状态
            if alarm_status == 0:
                result['alarm_status'] = '无告警'
                result['alarm_status_code'] = 0
            else:
                result['alarm_status'] = '有告警'
                result['alarm_status_code'] = 1

            # 2. 闸位状态
            gate_map = {
                0b00: '合闸',
                0b01: '保留',
                0b10: '重合闸',
                0b11: '闭锁跳闸'
            }
            result['gate_status'] = gate_map.get(gate_status, '未知')
            result['gate_status_code'] = gate_status

            # 3. 跳闸/告警原因
            fault_map = {
                0b00000: '正常运行',
                0b00010: '剩余电流',
                0b00100: '缺零',
                0b00101: '过载',
                0b00110: '短路',
                0b00111: '缺相',
                0b01000: '欠压',
                0b01001: '过压',
                0b01010: '接地',
                0b01011: '停电',
                0b01100: '定时试验',
                0b01101: '远程',
                0b01110: '按键试验',
                0b01111: '闭锁',
                0b10010: '手动',
                0b10000: '互感器故障',
                0b10001: '合闸失败',
                0b10011: '设置更改'
            }
            result['fault_reason'] = fault_map.get(fault_reason, '未知')
            result['fault_reason_code'] = fault_reason

            return result

        except Exception as e:
            return {'error': f"BCD解码异常 - {str(e)}"}

    def format_status_result(self, status):
        """
        格式化设备状态读取结果

        Args:
            status: read_device_status() 的返回值

        Returns:
            str: 格式化的结果字符串
        """
        output = f"\n{'='*60}\n"
        output += f"设备运行状态字 1 读取结果\n"

        if 'error' in status:
            output += f"错误: {status['error']}\n"
        else:
            output += f"读取时间: {status.get('timestamp', 'N/A')}\n"
            output += f"{'='*60}\n"
            output += f"状态字节: {status.get('status_byte', 'N/A')} ({status.get('binary', 'N/A')})\n"
            output += f"{'='*60}\n"
            output += f"\n1. 告警状态 (Bit 7):\n"
            output += f"   状态: {status.get('alarm_status', 'N/A')}\n"
            output += f"\n2. 闸位状态 (Bit 6-5):\n"
            output += f"   状态: {status.get('gate_status', 'N/A')}\n"
            output += f"\n3. 跳闸/告警原因 (Bit 4-0):\n"
            output += f"   原因: {status.get('fault_reason', 'N/A')}\n"

        output += f"{'='*60}\n"
        return output

    def remote_trip_control(self, minutes, address=None, port=None, baudrate=None):
        """
        预约远程跳闸控制

        参数说明：
        - 预约时间范围：0-99分钟
        - 0表示立即跳闸
        - 1-99表示预约跳闸时间（分钟）

        Args:
            minutes: 预约时间（0-99分钟）
            address: 设备地址
            port: 串口号
            baudrate: 波特率

        Returns:
            dict: 操作结果
        """
        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        # 验证输入
        if not isinstance(minutes, int) or minutes < 0 or minutes > 99:
            return {'error': f"预约时间应为0-99分钟，输入值: {minutes}"}

        comm = None
        try:
            print("\n开始执行预约远程跳闸控制...")
            print(f"  设备地址: {address}")
            print(f"  串口: {port}")
            print(f"  波特率: {baudrate}")
            print(f"  预约时间: {minutes} 分钟")

            # 创建通信器
            comm = HexSerialCommunicator(port=port, baudrate=baudrate)

            # 打开串口
            if not comm.open():
                return {'error': f"无法打开串口 {port}"}

            # 构造控制数据
            # 预约远程跳闸需要2字节数据：高字节为十位，低字节为个位
            high_byte = (minutes // 10) & 0x0F
            low_byte = (minutes % 10) & 0x0F
            control_byte_1 = (high_byte << 4) | low_byte
            control_byte_2 = 0x02  # 第二字节为0

            # 数据需要加0x33
            data_bytes = [control_byte_1 + 0x33, control_byte_2 + 0x33]

            print(f"  控制数据: {' '.join([f'{b:02X}' for b in data_bytes])}")

            # 构造命令
            cmd = self._build_write_command(
                address, '预约远程跳闸控制(0-99)', data_bytes)
            if not cmd:
                return {'error': "无法构造命令"}

            print(f"  命令帧: {cmd}")

            # 发送唤醒前导符
            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)

            # 发送命令并接收响应
            sent, response = comm.send_and_receive(cmd, receive_timeout=2)

            if not response:
                return {'error': "设备无响应"}
            # record control communication (trip)
            try:
                com_comm.record_comm('预约远程跳闸控制(0-99)', cmd, response.hex())
            except Exception:
                pass

            # 解析响应
            resp_hex = response.hex().upper()
            print(f"  响应: {resp_hex}")

            # 检查响应是否表示成功（控制码应该是0x9C，对应请求的0x1C）
            if '9C' in resp_hex:
                return {
                    'success': True,
                    'minutes': minutes,
                    'message': f"预约远程跳闸成功，预约时间：{minutes}分钟",
                    'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
                }
            else:
                return {
                    'error': f"设备响应异常: {resp_hex}"
                }

        except Exception as e:
            return {'error': f"执行预约远程跳闸异常 - {str(e)}"}
        finally:
            if comm:
                comm.close()

    def remote_close_control(self, minutes, address=None, port=None, baudrate=None):
        """
        预约远程合闸控制

        参数说明：
        - 预约时间范围：0-99分钟
        - 0表示立即合闸
        - 1-99表示预约合闸时间（分钟）

        Args:
            minutes: 预约时间（0-99分钟）
            address: 设备地址
            port: 串口号
            baudrate: 波特率

        Returns:
            dict: 操作结果
        """
        if address is None:
            address = self.device_config.get('default_address', '01')
        if port is None:
            port = self.port
        if baudrate is None:
            baudrate = self.baudrate

        # 验证输入
        if not isinstance(minutes, int) or minutes < 0 or minutes > 99:
            return {'error': f"预约时间应为0-99分钟，输入值: {minutes}"}

        comm = None
        try:
            print("\n开始执行预约远程合闸控制...")
            print(f"  设备地址: {address}")
            print(f"  串口: {port}")
            print(f"  波特率: {baudrate}")
            print(f"  预约时间: {minutes} 分钟")

            # 创建通信器
            comm = HexSerialCommunicator(port=port, baudrate=baudrate)

            # 打开串口
            if not comm.open():
                return {'error': f"无法打开串口 {port}"}

            # 构造控制数据
            # 预约远程合闸需要2字节数据：高字节为十位，低字节为个位
            high_byte = (minutes // 10) & 0x0F
            low_byte = (minutes % 10) & 0x0F
            control_byte_1 = (high_byte << 4) | low_byte
            control_byte_2 = 0x02  # 第二字节为0

            # 数据需要加0x33
            data_bytes = [control_byte_1 + 0x33, control_byte_2 + 0x33]

            print(f"  控制数据: {' '.join([f'{b:02X}' for b in data_bytes])}")

            # 构造命令
            cmd = self._build_write_command(
                address, '预约远程合闸控制(0-99)', data_bytes)
            if not cmd:
                return {'error': "无法构造命令"}

            print(f"  命令帧: {cmd}")

            # 发送唤醒前导符
            comm.send_hex_string("FE FE FE FE")
            time.sleep(0.1)

            # 发送命令并接收响应
            sent, response = comm.send_and_receive(cmd, receive_timeout=2)

            if not response:
                return {'error': "设备无响应"}

            # record control communication (close)
            try:
                com_comm.record_comm('预约远程合闸控制(0-99)', cmd, response.hex())
            except Exception:
                pass

            # 解析响应
            resp_hex = response.hex().upper()
            print(f"  响应: {resp_hex}")

            # 检查响应是否表示成功（控制码应该是0x9C，对应请求的0x1C）
            if '9C' in resp_hex:
                return {
                    'success': True,
                    'minutes': minutes,
                    'message': f"预约远程合闸成功，预约时间：{minutes}分钟",
                    'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
                }
            else:
                return {
                    'error': f"设备响应异常: {resp_hex}"
                }

        except Exception as e:
            return {'error': f"执行预约远程合闸异常 - {str(e)}"}
        finally:
            if comm:
                comm.close()

    def format_control_result(self, result):
        """
        格式化远程控制操作结果

        Args:
            result: 控制操作的返回值

        Returns:
            str: 格式化的结果字符串
        """
        output = f"\n{'='*60}\n"
        output += f"远程控制操作结果\n"

        if 'error' in result:
            output += f"错误: {result['error']}\n"
        elif result.get('success'):
            output += f"操作成功\n"
            output += f"{'='*60}\n"
            output += f"消息: {result.get('message', 'N/A')}\n"
            output += f"时间: {result.get('timestamp', 'N/A')}\n"
        else:
            output += f"未知状态\n"

        output += f"{'='*60}\n"
        return output


class HexSerialCommunicator:
    """
    十六进制串口通信器
    """

    def __init__(self, port='COM6', baudrate=2400):
        self.port = port
        self.baudrate = baudrate
        self.ser = None

    def open(self):
        """打开串口"""
        try:
            self.ser = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                parity="E",
                stopbits=1,
                timeout=1,
                write_timeout=1
            )
            return True
        except Exception as e:
            print(f"打开串口失败: {e}")
            return False

    def close(self):
        """关闭串口"""
        if self.ser and self.ser.is_open:
            self.ser.close()

    def send_hex_string(self, hex_str):
        """
        发送十六进制字符串

        Args:
            hex_str: 十六进制字符串，可以带空格或不带
        Returns:
            发送的字节数，失败返回-1
        """
        if not self.ser or not self.ser.is_open:
            print("串口未打开")
            return -1

        try:
            # 清理十六进制字符串
            hex_str = hex_str.strip().replace(' ', '').replace(
                '\r', '').replace('\n', '').replace('\t', '')

            # 检查是否为有效的十六进制字符串
            if not all(c in '0123456789ABCDEFabcdef' for c in hex_str):
                print("无效的十六进制字符串")
                return -1

            # 转换为字节并发送
            data = bytes.fromhex(hex_str)
            bytes_sent = self.ser.write(data)

            print(f"发送: {hex_str.upper()}")
            print(f"字节: {data.hex().upper()}")
            print(f"长度: {bytes_sent} 字节")

            return bytes_sent

        except Exception as e:
            print(f"发送失败: {e}")
            return -1

    def receive_with_timeout(self, timeout=2, max_bytes=1024):
        """
        接收数据

        Args:
            timeout: 超时时间（秒）
            max_bytes: 最大接收字节数

        Returns:
            接收到的字节数据
        """
        if not self.ser or not self.ser.is_open:
            return None

        try:
            # 设置临时超时
            original_timeout = self.ser.timeout
            self.ser.timeout = timeout

            # 读取数据
            data = self.ser.read(max_bytes)

            # 恢复原始超时
            self.ser.timeout = original_timeout

            if data:
                print(f"接收: {data.hex().upper()}")
                print(f"字节: {data}")
                print(f"长度: {len(data)} 字节")

                # 格式化显示
                hex_display = ' '.join([f'{b:02X}' for b in data])
                print(f"Hex格式: {hex_display}")

            return data

        except Exception as e:
            print(f"接收失败: {e}")
            return None

    def send_and_receive(self, hex_str, receive_timeout=2):
        """
        发送并接收响应

        Returns:
            (发送字节数, 响应数据)
        """
        bytes_sent = self.send_hex_string(hex_str)
        if bytes_sent > 0:
            time.sleep(0.1)  # 等待设备处理
            response = self.receive_with_timeout(receive_timeout)
            return bytes_sent, response
        return bytes_sent, None


def example_protocol_communication():
    """
    示例：完整的协议通信流程
    """
    print("="*60)
    print("十六进制串口通信示例")
    print("="*60)

    # 创建通信器
    comm = HexSerialCommunicator(port='COM6', baudrate=2400)

    # 打开串口
    if not comm.open():
        return

    try:
        # 示例1: 发送给定的数据帧
        print("\n[示例1] 发送测试数据帧")
        hex_data = "FE FE FE FE 68 01 00 00 00 00 00 68 11 04 33 34 c3 35 45 16"
        sent, response = comm.send_and_receive(hex_data)

        if response:
            # 分析响应
            print("\n响应分析:")
            resp_hex = response.hex().upper()
            print(f"响应Hex: {resp_hex}")

            # 如果响应是有效的协议帧，可以进一步解析
            if len(response) >= 2 and response[0] == 0x68 and response[-1] == 0x16:
                print("✓ 有效协议帧格式")

        # 示例2: 发送多个不同的命令（根据实际设备协议）
        print("\n[示例2] 发送其他可能的命令")

        # 假设的设备命令（需要根据实际协议调整）
        commands = [
            "FE FE FE FE 68 01 00 00 00 00 00 68 11 04 33 34 c3 35 45 16",  # 简单命令
            "FE FE FE FE 68 01 00 00 00 00 00 68 11 04 33 35 35 35 B8 16",  # 读取数据命令
        ]

        for i, cmd in enumerate(commands):
            print(f"\n发送命令 {i+1}: {cmd}")
            sent, resp = comm.send_and_receive(cmd)
            if resp:
                print(f"响应: {resp.hex().upper()}")

        # 示例3: 构建动态命令
        print("\n[示例3] 构建动态命令")

        # 构建一个简单的请求帧
        frame_start = "FE FE FE FE 68"           # 起始符
        address = "01 00 00 00 00 00"  # 地址域
        frame_start2 = "68"          # 第二个起始符
        control_code = "1C"          # 控制码
        data_length = "04"           # 数据长度
        data_field = "3A 33 B4 36"   # 数据域
        pass_word = "33 33 33 33"
        worker_code = "33 33 33 33"

        # 计算校验和（简单示例：所有数据相加取低8位）
        # 注意：实际协议校验算法可能不同
        hex_parts = frame_start + address + frame_start2 + \
            control_code + data_length + data_field + pass_word + worker_code
        hex_parts = hex_parts.replace(' ', '')

        # 计算校验和
        checksum = 0
        for i in range(0, len(hex_parts), 2):
            byte = int(hex_parts[i:i+2], 16)
            checksum = (checksum + byte) & 0xFF  # 取低8位

        frame_end = "16"  # 结束符

        # 构建完整帧
        full_frame = f"{frame_start} {address} {frame_start2} {control_code} {data_length} {data_field} {checksum:02X} {frame_end}"
        print(f"动态构建的帧: {full_frame}")

        # 发送动态构建的帧
        sent, resp = comm.send_and_receive(full_frame)

    finally:
        # 关闭串口
        comm.close()
        print("\n通信结束")


if __name__ == "__main__":
    # 可以选择运行的模式
    print("\n请选择要运行的模式:")
    print("1. 运行十六进制串口通信示例 (原始功能)")
    print("2. 读取ABC三相电压数据 (新功能)")
    print("3. 读取ABC三相电流数据 (新功能)")
    print("4. 读取设备运行状态字1 (新功能)")
    print("5. 预约远程跳闸控制 (新功能)")
    print("6. 预约远程合闸控制 (新功能)")

    choice = input("\n请输入选择(1-6，默认为2): ").strip()
    if not choice:
        choice = '2'

    if choice == '1':
        # 显示菜单
        example_protocol_communication()
    elif choice == '2':
        # 运行三相电压读取功能
        try:
            print("\n" + "="*60)
            print("ABC三相电压读取工具")
            print("="*60)

            # 获取配置
            device_config = com_comm.get_device_config()
            serial_config = com_comm.get_device_config()
            default_address = device_config.get('default_address', '01')
            default_port = serial_config.get('port', 'COM6')
            default_baudrate = serial_config.get('baudrate', 2400)

            # 获取用户输入
            user_address = input(f"\n请输入设备地址(默认为 {default_address}): ").strip()
            address = user_address if user_address else default_address

            user_port = input(f"请输入串口(默认为 {default_port}): ").strip()
            port = user_port if user_port else default_port

            user_baudrate = input(f"请输入波特率(默认为 {default_baudrate}): ").strip()
            baudrate = int(
                user_baudrate) if user_baudrate else default_baudrate

            # 创建读取器实例
            reader = ThreePhaseVoltageReader(port=port, baudrate=baudrate)

            # 读取所有三相电压
            results = reader.read_all_three_phase_voltages(
                address=address, port=port, baudrate=baudrate)

            # 打印格式化后的结果
            print(reader.format_voltage_results(results))

            # 保存结果到JSON文件（可选）
            save_choice = input(
                "\n是否保存结果到JSON文件? (y/n, 默认n): ").strip().lower()
            if save_choice == 'y':
                output_file = f"voltage_reading_{time.strftime('%Y%m%d_%H%M%S')}.json"
                with open(output_file, 'w', encoding='utf-8') as f:
                    json.dump(results, f, ensure_ascii=False, indent=2)
                print(f"✓ 结果已保存到: {output_file}")

        except Exception as e:
            print(f"\n✗ 发生错误: {e}")
            import traceback
            traceback.print_exc()
    elif choice == '3':
        # 运行三相电流读取功能
        try:
            print("\n" + "="*60)
            print("ABC三相电流读取工具")
            print("="*60)

            # 获取配置
            device_config = com_comm.get_device_config()
            serial_config = com_comm.get_serial_config()
            default_address = device_config.get('default_address', '01')
            default_port = serial_config.get('port', 'COM6')
            default_baudrate = serial_config.get('baudrate', 2400)

            # 获取用户输入
            user_address = input(f"\n请输入设备地址(默认为 {default_address}): ").strip()
            address = user_address if user_address else default_address

            user_port = input(f"请输入串口(默认为 {default_port}): ").strip()
            port = user_port if user_port else default_port

            user_baudrate = input(f"请输入波特率(默认为 {default_baudrate}): ").strip()
            baudrate = int(
                user_baudrate) if user_baudrate else default_baudrate

            # 创建读取器实例
            reader = ThreePhaseVoltageReader(port=port, baudrate=baudrate)

            # 读取所有三相电流
            results = reader.read_all_three_phase_currents(
                address=address, port=port, baudrate=baudrate)

            # 打印格式化后的结果
            print(reader.format_current_results(results))

            # 保存结果到JSON文件（可选）
            save_choice = input(
                "\n是否保存结果到JSON文件? (y/n, 默认n): ").strip().lower()
            if save_choice == 'y':
                output_file = f"current_reading_{time.strftime('%Y%m%d_%H%M%S')}.json"
                with open(output_file, 'w', encoding='utf-8') as f:
                    json.dump(results, f, ensure_ascii=False, indent=2)
                print(f"✓ 结果已保存到: {output_file}")

        except Exception as e:
            print(f"\n✗ 发生错误: {e}")
            import traceback
            traceback.print_exc()
    elif choice == '4':
        # 运行设备运行状态读取功能
        try:
            print("\n" + "="*60)
            print("设备运行状态字 1 读取工具")
            print("="*60)

            # 获取配置
            device_config = com_comm.get_device_config()
            serial_config = com_comm.get_serial_config()
            default_address = device_config.get('default_address', '01')
            default_port = serial_config.get('port', 'COM6')
            default_baudrate = serial_config.get('baudrate', 2400)

            # 获取用户输入
            user_address = input(f"\n请输入设备地址(默认为 {default_address}): ").strip()
            address = user_address if user_address else default_address

            user_port = input(f"请输入串口(默认为 {default_port}): ").strip()
            port = user_port if user_port else default_port

            user_baudrate = input(f"请输入波特率(默认为 {default_baudrate}): ").strip()
            baudrate = int(
                user_baudrate) if user_baudrate else default_baudrate

            # 创建读取器实例
            reader = ThreePhaseVoltageReader(port=port, baudrate=baudrate)

            # 读取设备运行状态
            status = reader.read_device_status(
                address=address, port=port, baudrate=baudrate)

            # 打印格式化后的结果
            print(reader.format_status_result(status))

            # 保存结果到JSON文件（可选）
            save_choice = input(
                "\n是否保存结果到JSON文件? (y/n, 默认n): ").strip().lower()
            if save_choice == 'y':
                output_file = f"device_status_{time.strftime('%Y%m%d_%H%M%S')}.json"
                with open(output_file, 'w', encoding='utf-8') as f:
                    json.dump(status, f, ensure_ascii=False, indent=2)
                print(f"✓ 结果已保存到: {output_file}")

        except Exception as e:
            print(f"\n✗ 发生错误: {e}")
            import traceback
            traceback.print_exc()
    elif choice == '5':
        # 运行预约远程跳闸控制功能
        try:
            print("\n" + "="*60)
            print("预约远程跳闸控制工具")
            print("="*60)

            # 获取配置
            device_config = com_comm.get_device_config()
            serial_config = com_comm.get_serial_config()
            default_address = device_config.get('default_address', '01')
            default_port = serial_config.get('port', 'COM6')
            default_baudrate = serial_config.get('baudrate', 2400)

            # 获取用户输入
            user_address = input(f"\n请输入设备地址(默认为 {default_address}): ").strip()
            address = user_address if user_address else default_address

            user_port = input(f"请输入串口(默认为 {default_port}): ").strip()
            port = user_port if user_port else default_port

            user_baudrate = input(f"请输入波特率(默认为 {default_baudrate}): ").strip()
            baudrate = int(
                user_baudrate) if user_baudrate else default_baudrate

            # 获取预约时间
            minutes_input = input("\n请输入预约时间(0-99分钟，0表示立即跳闸): ").strip()
            minutes = int(minutes_input) if minutes_input else 0

            # 创建读取器实例
            reader = ThreePhaseVoltageReader(port=port, baudrate=baudrate)

            # 执行预约远程跳闸
            result = reader.remote_trip_control(
                minutes=minutes, address=address, port=port, baudrate=baudrate)

            # 打印格式化后的结果
            print(reader.format_control_result(result))

            # 保存结果到JSON文件（可选）
            save_choice = input(
                "\n是否保存操作日志到JSON文件? (y/n, 默认n): ").strip().lower()
            if save_choice == 'y':
                output_file = f"remote_trip_control_{time.strftime('%Y%m%d_%H%M%S')}.json"
                with open(output_file, 'w', encoding='utf-8') as f:
                    json.dump(result, f, ensure_ascii=False, indent=2)
                print(f"✓ 日志已保存到: {output_file}")

        except Exception as e:
            print(f"\n✗ 发生错误: {e}")
            import traceback
            traceback.print_exc()
    elif choice == '6':
        # 运行预约远程合闸控制功能
        try:
            print("\n" + "="*60)
            print("预约远程合闸控制工具")
            print("="*60)

            # 获取配置
            device_config = com_comm.get_device_config()
            serial_config = com_comm.get_serial_config()
            default_address = device_config.get('default_address', '01')
            default_port = serial_config.get('port', 'COM6')
            default_baudrate = serial_config.get('baudrate', 2400)

            # 获取用户输入
            user_address = input(f"\n请输入设备地址(默认为 {default_address}): ").strip()
            address = user_address if user_address else default_address

            user_port = input(f"请输入串口(默认为 {default_port}): ").strip()
            port = user_port if user_port else default_port

            user_baudrate = input(f"请输入波特率(默认为 {default_baudrate}): ").strip()
            baudrate = int(
                user_baudrate) if user_baudrate else default_baudrate

            # 获取预约时间
            minutes_input = input("\n请输入预约时间(0-99分钟，0表示立即合闸): ").strip()
            minutes = int(minutes_input) if minutes_input else 0

            # 创建读取器实例
            reader = ThreePhaseVoltageReader(port=port, baudrate=baudrate)

            # 执行预约远程合闸
            result = reader.remote_close_control(
                minutes=minutes, address=address, port=port, baudrate=baudrate)

            # 打印格式化后的结果
            print(reader.format_control_result(result))

            # 保存结果到JSON文件（可选）
            save_choice = input(
                "\n是否保存操作日志到JSON文件? (y/n, 默认n): ").strip().lower()
            if save_choice == 'y':
                output_file = f"remote_close_control_{time.strftime('%Y%m%d_%H%M%S')}.json"
                with open(output_file, 'w', encoding='utf-8') as f:
                    json.dump(result, f, ensure_ascii=False, indent=2)
                print(f"✓ 日志已保存到: {output_file}")

        except Exception as e:
            print(f"\n✗ 发生错误: {e}")
            import traceback
            traceback.print_exc()
