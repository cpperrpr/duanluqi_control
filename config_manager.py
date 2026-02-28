"""
配置管理器 - 统一管理所有配置的保存和读取
确保所有通讯端口配置都能正确写入config.json
"""
import json
import os
from pathlib import Path
from datetime import datetime


class ConfigManager:
    """配置管理器类"""

    def __init__(self, config_file='config.json'):
        """初始化配置管理器

        Args:
            config_file: 配置文件路径
        """
        self.config_file = Path(__file__).parent / config_file
        self._config = None
        self.load_config()

    def load_config(self):
        """加载配置文件"""
        try:
            if self.config_file.exists():
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    self._config = json.load(f)
            else:
                self._config = self._get_default_config()
                self.save_config()
        except Exception as e:
            print(f"加载配置文件失败: {e}")
            self._config = self._get_default_config()

    def _get_default_config(self):
        """获取默认配置"""
        return {
            'database': {
                'name': 'switch_control.db',
                'path': 'switch_control.db'
            },
            'serial': {
                'port': 'COM5',
                'baudrate': 2400,
                'bytesize': 8,
                'parity': 'E',
                'stopbits': 1,
                'timeout': 1,
                'write_timeout': 1
            },
            'device': {
                'default_address': '01',
                'scan_addresses': [f"{i:02d}" for i in range(1, 11)],
                'scan_baudrates': [2400, 4800, 9600, 19200],
                'scan_timeout': 0.5,
                'communication_timeout': 2.0
            },
            'system': {
                'app_name': '剩余电流动作断路器调试工具',
                'version': '1.0.0',
                'debug': True,
                'data_retention_days': 365,
                'log_retention_days': 30
            },
            'web': {
                'host': '0.0.0.0',
                'port': 8501,
                'debug': True,
                'static_folder': 'static',
                'template_folder': 'templates'
            }
        }

    def save_config(self):
        """保存配置到文件"""
        try:
            # 添加保存时间戳
            self._config['_last_updated'] = datetime.now().strftime(
                '%Y-%m-%d %H:%M:%S')

            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self._config, f, ensure_ascii=False, indent=4)
            return True
        except Exception as e:
            print(f"保存配置文件失败: {e}")
            return False

    def get_config(self, section=None):
        """获取配置

        Args:
            section: 配置节名称，如果为None则返回全部配置

        Returns:
            dict: 配置数据
        """
        if section:
            return self._config.get(section, {})
        return self._config.copy()

    def update_config(self, section, **kwargs):
        """更新配置

        Args:
            section: 配置节名称
            **kwargs: 要更新的配置项

        Returns:
            bool: 是否保存成功
        """
        if section not in self._config:
            self._config[section] = {}

        for key, value in kwargs.items():
            self._config[section][key] = value

        return self.save_config()

    def save_communication_settings(self, port=None, baudrate=None, address=None, **kwargs):
        """保存通讯设置

        Args:
            port: 串口名称
            baudrate: 波特率
            address: 设备地址
            **kwargs: 其他配置参数

        Returns:
            dict: 更新后的配置
        """
        # 更新串口配置
        serial_updates = {}
        if port is not None:
            serial_updates['port'] = port
        if baudrate is not None:
            serial_updates['baudrate'] = int(baudrate)

        # 添加其他串口相关参数
        for key in ['bytesize', 'parity', 'stopbits', 'timeout', 'write_timeout']:
            if key in kwargs:
                serial_updates[key] = kwargs[key]

        if serial_updates:
            self.update_config('serial', **serial_updates)

        # 更新设备配置
        device_updates = {}
        if address is not None:
            device_updates['default_address'] = address

        # 添加其他设备相关参数
        for key in ['scan_addresses', 'scan_baudrates', 'scan_timeout', 'communication_timeout']:
            if key in kwargs:
                device_updates[key] = kwargs[key]

        if device_updates:
            self.update_config('device', **device_updates)

        return {
            'serial': self.get_config('serial'),
            'device': self.get_config('device'),
            'saved_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }

    def get_serial_config(self):
        """获取串口配置"""
        return self.get_config('serial')

    def get_device_config(self):
        """获取设备配置"""
        return self.get_config('device')

    def backup_config(self, backup_suffix=None):
        """备份当前配置

        Args:
            backup_suffix: 备份文件后缀，默认使用时间戳

        Returns:
            str: 备份文件路径
        """
        if backup_suffix is None:
            backup_suffix = datetime.now().strftime('%Y%m%d_%H%M%S')

        backup_file = self.config_file.with_suffix(f'.{backup_suffix}.json')

        try:
            with open(backup_file, 'w', encoding='utf-8') as f:
                json.dump(self._config, f, ensure_ascii=False, indent=4)
            return str(backup_file)
        except Exception as e:
            print(f"备份配置失败: {e}")
            return None

    def restore_config(self, backup_file):
        """从备份恢复配置

        Args:
            backup_file: 备份文件路径

        Returns:
            bool: 是否恢复成功
        """
        try:
            with open(backup_file, 'r', encoding='utf-8') as f:
                self._config = json.load(f)
            return self.save_config()
        except Exception as e:
            print(f"恢复配置失败: {e}")
            return False

    def validate_config(self):
        """验证配置的有效性

        Returns:
            dict: 验证结果
        """
        errors = []
        warnings = []

        # 验证串口配置
        serial_config = self.get_config('serial')
        if not serial_config.get('port'):
            errors.append('串口端口不能为空')

        baudrate = serial_config.get('baudrate')
        if not isinstance(baudrate, int) or baudrate <= 0:
            errors.append('波特率必须为正整数')

        # 验证设备配置
        device_config = self.get_config('device')
        if not device_config.get('default_address'):
            warnings.append('默认设备地址为空')

        scan_baudrates = device_config.get('scan_baudrates', [])
        if not isinstance(scan_baudrates, list) or len(scan_baudrates) == 0:
            warnings.append('扫描波特率列表为空')

        return {
            'valid': len(errors) == 0,
            'errors': errors,
            'warnings': warnings
        }


# 全局配置管理器实例
_config_manager = None


def get_config_manager():
    """获取全局配置管理器实例"""
    global _config_manager
    if _config_manager is None:
        _config_manager = ConfigManager()
    return _config_manager

# 便捷函数


def save_communication_settings(**kwargs):
    """保存通讯设置的便捷函数"""
    return get_config_manager().save_communication_settings(**kwargs)


def get_serial_config():
    """获取串口配置的便捷函数"""
    return get_config_manager().get_serial_config()


def get_device_config():
    """获取设备配置的便捷函数"""
    return get_config_manager().get_device_config()


def update_config(section, **kwargs):
    """更新配置的便捷函数"""
    return get_config_manager().update_config(section, **kwargs)


if __name__ == '__main__':
    # 测试配置管理器
    print("配置管理器测试")
    print("=" * 50)

    manager = ConfigManager()

    # 显示当前配置
    print("当前串口配置:")
    print(json.dumps(manager.get_serial_config(), indent=2, ensure_ascii=False))

    print("\n当前设备配置:")
    print(json.dumps(manager.get_device_config(), indent=2, ensure_ascii=False))

    # 测试保存通讯设置
    print("\n测试保存通讯设置...")
    result = manager.save_communication_settings(
        port='COM4',
        baudrate=9600,
        address='02'
    )
    print("保存结果:")
    print(json.dumps(result, indent=2, ensure_ascii=False))

    # 验证配置
    print("\n配置验证结果:")
    validation = manager.validate_config()
    print(json.dumps(validation, indent=2, ensure_ascii=False))

    print("\n测试完成！")
