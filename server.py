from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import os
import json
from datetime import datetime
from reader import create_reader

# For device discovery
from com_comm import getdlt

DLT_JSON = os.path.join(os.path.dirname(__file__) or '.', 'dlt645.json')
DLT_DICT = getdlt(DLT_JSON)

app = Flask(__name__, static_folder='static', static_url_path='')
CORS(app)

# Single shared reader instance (creates connections per call inside methods)
reader = create_reader()


@app.route('/api/voltages')
def api_voltages():
    address = request.args.get('address')
    port = request.args.get('port')
    baudrate = request.args.get('baudrate', type=int)
    results = reader.read_all_three_phase_voltages(
        address=address, port=port, baudrate=baudrate)
    return jsonify(results)


@app.route('/api/currents')
def api_currents():
    address = request.args.get('address')
    port = request.args.get('port')
    baudrate = request.args.get('baudrate', type=int)
    results = reader.read_all_three_phase_currents(
        address=address, port=port, baudrate=baudrate)
    return jsonify(results)


@app.route('/api/status')
def api_status():
    address = request.args.get('address')
    port = request.args.get('port')
    baudrate = request.args.get('baudrate', type=int)
    status = reader.read_device_status(
        address=address, port=port, baudrate=baudrate)
    return jsonify(status)


@app.route('/api/control/trip', methods=['POST'])
def api_control_trip():
    body = request.get_json() or {}
    minutes = int(body.get('minutes', 0))
    address = body.get('address')
    port = body.get('port')
    baudrate = body.get('baudrate')
    result = reader.remote_trip_control(
        minutes=minutes, address=address, port=port, baudrate=baudrate)
    return jsonify(result)


@app.route('/api/control/close', methods=['POST'])
def api_control_close():
    body = request.get_json() or {}
    minutes = int(body.get('minutes', 0))
    address = body.get('address')
    port = body.get('port')
    baudrate = body.get('baudrate')
    result = reader.remote_close_control(
        minutes=minutes, address=address, port=port, baudrate=baudrate)
    return jsonify(result)


@app.route('/api/log', methods=['POST'])
def api_log():
    try:
        body = request.get_json() or {}
        ts = body.get('timestamp') or datetime.utcnow().isoformat()
        endpoint = body.get('endpoint', '')
        context = body.get('context', '')
        error = body.get('error', '')
        # Save one JSON-per-line for easier parsing
        log_entry = {'timestamp': ts, 'endpoint': endpoint,
                     'context': context, 'error': error, 'full': body}
        log_path = os.path.join(os.path.dirname(__file__) or '.', 'errors.log')
        with open(log_path, 'a', encoding='utf-8') as fh:
            fh.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        return jsonify({'ok': True})
    except Exception as e:
        # If logging fails, return 500 but don't raise
        return jsonify({'ok': False, 'error': str(e)}), 500


@app.route('/api/residual')
def api_residual():
    address = request.args.get('address')
    port = request.args.get('port')
    baudrate = request.args.get('baudrate', type=int)
    try:
        val = reader.read_residual_current(
            address=address, port=port, baudrate=baudrate)
        # reader may return an error string; normalize response
        if isinstance(val, (int, float)):
            return jsonify({'residual': val})
        else:
            return jsonify({'error': str(val)}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices')
def api_devices():
    """Scan configured addresses and return detected devices with basic info.

    Returns list of {address, device_no, asset_code}
    """
    port = request.args.get('port')
    baudrate = request.args.get('baudrate', type=int)
    result = reader.scan_devices(port=port, baudrate=baudrate)
    if isinstance(result, dict) and result.get('error'):
        return jsonify(result), 500
    return jsonify(result)


def control_bits_info(index):
    # return mapping of bit labels from DLT_DICT if available
    try:
        if index == 1:
            mapping = DLT_DICT.get('control1', {})
        elif index == 2:
            mapping = DLT_DICT.get('control2', {})
        elif index == 3:
            mapping = DLT_DICT.get('control3', {})
        elif index == 4:
            mapping = DLT_DICT.get('control4', {})
        else:
            mapping = {}
    except Exception:
        mapping = {}
    return mapping


@app.route('/api/controlwords')
def api_controlwords():
    address = request.args.get('address')
    port = request.args.get('port')
    baudrate = request.args.get('baudrate', type=int)
    out = {}
    for i in (1, 2, 3, 4):
        val = reader.read_control_word(
            i, address=address, port=port, baudrate=baudrate)
        entry = {'value': val}
        try:
            if isinstance(val, int):
                bits = {}
                if i != 4:
                    mapping = control_bits_info(i)
                    for key, label in mapping.items():
                        # key like 'B6' or 'B0'
                        if key.startswith('B'):
                            b = int(key[1:])
                            bits[key] = {'label': label,
                                         'bit': b, 'value': (val >> b) & 1}
                else:
                    # control4: split fields
                    bits = {
                        'rated_step': {'label': '额定剩余电流动作值 (bits7-4)', 'value': (val >> 4) & 0x0F},
                        'limit_time': {'label': '额定极限不驱动时间 (bits3-2)', 'value': (val >> 2) & 0x03},
                        'alarm_time': {'label': '剩余电流报警时间 (bits1-0)', 'value': val & 0x03}
                    }
                entry['bits'] = bits
        except Exception:
            pass
        out[f'control{i}'] = entry
    return jsonify(out)


@app.route('/api/controlword/<int:index>', methods=['GET', 'POST'])
def api_controlword(index):
    address = request.args.get('address')
    port = request.args.get('port')
    baudrate = request.args.get('baudrate', type=int)
    if request.method == 'GET':
        val = reader.read_control_word(
            index, address=address, port=port, baudrate=baudrate)
        return jsonify({'value': val})

    # POST => write
    body = request.get_json() or {}
    if 'value' not in body:
        return jsonify({'error': 'missing value'}), 400
    try:
        v = int(body.get('value')) & 0xFF
    except Exception:
        return jsonify({'error': 'invalid value'}), 400
    res = reader.write_control_word(
        index, v, address=address, port=port, baudrate=baudrate)
    return jsonify(res)


@app.route('/')
def index():
    return send_from_directory(app.static_folder, 'index.html')


@app.route('/edit')
def edit_page():
    return send_from_directory(app.static_folder, 'edit.html')


def run(port=5000):
    app.run(host='0.0.0.0', port=port, debug=True)


if __name__ == '__main__':
    run()
