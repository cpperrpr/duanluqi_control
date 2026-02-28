Web control UI and API

Usage:

1. Install dependencies (recommended in a venv):

```bash
pip install -r web_control/requirements.txt
```

2. Run the server:

```bash
python -m web_control.server
```

3. Open browser to: http://localhost:5000

Notes:
- The backend uses the existing `ThreePhaseVoltageReader` from `contorl_test.py`.
- Configure `address`, `port`, `baudrate` in the UI to match your device.
