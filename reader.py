from contorl_test import ThreePhaseVoltageReader


def create_reader(port=None, baudrate=None):
    """Return a configured ThreePhaseVoltageReader instance."""
    # Use defaults if not provided; ThreePhaseVoltageReader will read config_manager
    return ThreePhaseVoltageReader(port=port or None, baudrate=baudrate or None)


__all__ = ["create_reader"]
