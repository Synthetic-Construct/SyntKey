import 'package:flutter_test/flutter_test.dart';
import 'package:syntkey_master/protocol/shortcut.dart';
import 'package:syntkey_master/protocol/protocol.dart';
import 'package:syntkey_master/protocol/device_session.dart';

import 'support/fakes.dart';

void main() {
  test('Custom terminal and common shortcuts map to modifier reports', () {
    final terminal = KeyShortcut.parse('SUPER+ENTER');
    expect(
      encodeCommand(Operation.chord, 1, [terminal.modifiers, terminal.usage]),
      [3, 6, 1, 0, 8, 0x28],
    );
    final interrupt = KeyShortcut.parse('CTRL+C');
    expect([interrupt.modifiers, interrupt.usage], [1, 6]);
    expect(KeyShortcut.parse('ALT+F4').usage, 0x3d);
    expect(KeyShortcut.parse('SHIFT+SPACE').usage, 0x2c);
    for (final value in [
      'CTRL+CTRL+C',
      'META+ENTER',
      'SUPER+',
      'SUPER+F13',
      'CTRL+é',
    ]) {
      expect(() => KeyShortcut.parse(value), throwsFormatException);
    }
  });
  test(
    'shortcut acknowledgement counts one input cycle, not payload bytes',
    () async {
      final transport = FakeTransport();
      final session = DeviceSession(transport);
      expect(
        (await session.shortcut(KeyShortcut.parse('SUPER+ENTER'))).completed,
        1,
      );
      expect(transport.frames.single.toList(), [3, 6, 1, 0, 8, 0x28]);
      await session.close();
    },
  );
}
