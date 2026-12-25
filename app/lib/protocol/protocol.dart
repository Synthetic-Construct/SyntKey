import 'dart:typed_data';

const serviceUuid = '758e0001-6ba8-4b9d-a1d4-514a53594e54';
const commandUuid = '758e0002-6ba8-4b9d-a1d4-514a53594e54';
const responseUuid = '758e0003-6ba8-4b9d-a1d4-514a53594e54';
const helloText = 'Hello Traveler';
const protocolVersion = 3;

enum Operation {
  status(1),
  text(2),
  key(3),
  release(4),
  control(5),
  chord(6);

  const Operation(this.code);
  final int code;
}

enum ResultCode {
  ok,
  badFrame,
  badVersion,
  badOperation,
  badPayload,
  notArmed,
  usbUnavailable,
  outputFailed,
  staleId,
}

enum HostKey {
  enter('Enter', 0x28),
  escape('Esc', 0x29),
  backspace('Backspace', 0x2a),
  tab('Tab', 0x2b),
  right('→', 0x4f),
  left('←', 0x50),
  down('↓', 0x51),
  up('↑', 0x52);

  const HostKey(this.label, this.usage);
  final String label;
  final int usage;
}

List<Uint8List> splitText(String text) {
  if (text.isEmpty || text.length > 1024) {
    throw const FormatException('Enter between 1 and 1024 characters.');
  }
  final bytes = text.codeUnits;
  if (bytes.any((b) => b < 0x20 || b > 0x7e)) {
    throw const FormatException(
      'This version supports printable ASCII only, without accented characters or newlines.',
    );
  }
  return [
    for (var i = 0; i < bytes.length; i += 16)
      Uint8List.fromList(bytes.sublist(i, (i + 16).clamp(0, bytes.length))),
  ];
}

Uint8List encodeCommand(
  Operation operation,
  int id, [
  List<int> payload = const [],
]) {
  if (id < 1 || id > 65535) {
    throw const FormatException(
      'Session identifiers exhausted. Reconnect before sending more commands.',
    );
  }
  final valid = switch (operation) {
    Operation.text =>
      payload.isNotEmpty &&
          payload.length <= 16 &&
          payload.every((b) => b >= 0x20 && b <= 0x7e),
    Operation.key =>
      payload.length == 1 && HostKey.values.any((k) => k.usage == payload[0]),
    Operation.control =>
      payload.length == 1 && (payload[0] == 0 || payload[0] == 1),
    Operation.chord =>
      payload.length == 2 &&
          payload[0] >= 0 &&
          payload[0] <= 15 &&
          payload[1] >= 4 &&
          payload[1] <= 0x65,
    _ => payload.isEmpty,
  };
  if (!valid) throw const FormatException('Invalid command payload.');
  return Uint8List.fromList([
    protocolVersion,
    operation.code,
    id & 0xff,
    id >> 8,
    ...payload,
  ]);
}

class DeviceResponse {
  const DeviceResponse({
    required this.operation,
    required this.id,
    required this.result,
    required this.usbReady,
    required this.armed,
    required this.completed,
  });

  final Operation operation;
  final int id;
  final ResultCode result;
  final bool usbReady;
  final bool armed;
  final int completed;

  factory DeviceResponse.decode(List<int> data) {
    if (data.isNotEmpty && data[0] != protocolVersion) {
      throw const FormatException(
        'Protocol mismatch. Update both the app and firmware to protocol v3.',
      );
    }
    if (data.length != 7 ||
        data[0] != protocolVersion ||
        (data[1] & 0x80) == 0 ||
        (data[5] & ~3) != 0 ||
        (data[2] | data[3]) == 0 ||
        data[4] >= ResultCode.values.length) {
      throw const FormatException('Invalid SyntKey response.');
    }
    final code = data[1] & 0x7f;
    if (code < 1 || code > 6) {
      throw const FormatException('Unknown operation in response.');
    }
    return DeviceResponse(
      operation: Operation.values[code - 1],
      id: data[2] | data[3] << 8,
      result: ResultCode.values[data[4]],
      usbReady: data[5] & 1 != 0,
      armed: data[5] & 2 != 0,
      completed: data[6],
    );
  }
}
