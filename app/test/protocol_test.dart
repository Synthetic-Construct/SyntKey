import 'package:flutter_test/flutter_test.dart';
import 'package:syntkey_master/protocol/protocol.dart';

void main() {
  test('matches the C++/Python wire example including little endian ID', () {
    expect(encodeCommand(Operation.text, 0x1234, 'Hi'.codeUnits), [
      3,
      2,
      0x34,
      0x12,
      72,
      105,
    ]);
    final response = DeviceResponse.decode([3, 0x82, 0x34, 0x12, 0, 3, 2]);
    expect(response.id, 0x1234);
    expect(response.operation, Operation.text);
    expect(response.completed, 2);
    expect(response.usbReady && response.armed, isTrue);
  });

  test('all printable ASCII fits default ATT MTU and round trips', () {
    final text = String.fromCharCodes(List.generate(95, (i) => i + 32));
    final chunks = splitText(text);
    expect(String.fromCharCodes(chunks.expand((c) => c)), text);
    for (var i = 0; i < chunks.length; i++) {
      expect(
        encodeCommand(Operation.text, i + 1, chunks[i]).length,
        lessThanOrEqualTo(20),
      );
    }
  });

  test('rejects invalid full text, length and unsupported key', () {
    for (final text in ['', 'ą', 'a\n', 'x\t', 'a' * 1025, 'a\x7f', '😀']) {
      expect(() => splitText(text), throwsFormatException);
    }
    expect(splitText('a' * 1024).length, 64);
    expect(
      () => encodeCommand(Operation.key, 1, [0xff]),
      throwsFormatException,
    );
    expect(() => encodeCommand(Operation.status, 0), throwsFormatException);
    expect(() => encodeCommand(Operation.status, 65536), throwsFormatException);
  });

  test('rejects malformed, unsupported and non-response frames', () {
    for (final bytes in <List<int>>[
      [],
      [3, 0x81, 0, 0, 0, 3, 0],
      [1, 0x81, 1, 0, 0, 3, 0],
      [3, 1, 1, 0, 0, 3, 0],
      [3, 0x87, 1, 0, 0, 3, 0],
      [3, 0x81, 1, 0, 9, 3, 0],
      [3, 0x81, 1, 0, 0, 4, 0],
    ]) {
      expect(() => DeviceResponse.decode(bytes), throwsFormatException);
    }
  });

  test('control command requires an explicit boolean payload', () {
    expect(encodeCommand(Operation.control, 1, [1]), [3, 5, 1, 0, 1]);
    expect(encodeCommand(Operation.control, 2, [0]), [3, 5, 2, 0, 0]);
    for (final payload in <List<int>>[
      [],
      [2],
      [1, 0],
    ]) {
      expect(
        () => encodeCommand(Operation.control, 1, payload),
        throwsFormatException,
      );
    }
    expect(
      DeviceResponse.decode([3, 0x85, 1, 0, 0, 3, 0]).operation,
      Operation.control,
    );
  });
}
