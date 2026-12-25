import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:syntkey_master/protocol/device_session.dart';
import 'package:syntkey_master/protocol/protocol.dart';

import 'support/fakes.dart';

void main() {
  late FakeTransport transport;
  late DeviceSession session;
  setUp(() {
    transport = FakeTransport();
    session = DeviceSession(
      transport,
      timeout: const Duration(milliseconds: 40),
    );
  });
  tearDown(() async {
    await session.close();
  });

  test('splits long text and uses increasing IDs', () async {
    expect(await session.typeText('a' * 45), 45);
    expect(transport.frames.map((f) => f.length), [20, 20, 17]);
    expect(transport.frames.map((f) => f[2]), [1, 2, 3]);
  });

  test('invalid suffix cannot produce a partial prefix on the host', () {
    expect(() => session.typeText('${'a' * 40}ą'), throwsFormatException);
    expect(transport.frames, isEmpty);
  });

  test(
    'software control sends no HID text and accepts zero completed cycles',
    () async {
      transport.flags = 1;
      expect((await session.setControl(true)).armed, isTrue);
      expect((await session.setControl(false)).armed, isFalse);
      expect(transport.frames.map((f) => f.toList()), [
        [3, 5, 1, 0, 1],
        [3, 5, 2, 0, 0],
      ]);
    },
  );

  test(
    'timeout preserves prefix count, closes session and never retries',
    () async {
      transport.handler = (frame) {
        if (transport.frames.length == 1) transport.values.add(reply(frame));
      };
      await expectLater(
        session.typeText('a' * 48),
        throwsA(
          isA<SessionFailure>()
              .having((e) => e.completed, 'confirmed prefix', 16)
              .having((e) => e.uncertain, 'uncertain', true)
              .having((e) => e.message, 'request', contains('text request #2'))
              .having(
                (e) => e.message,
                'write',
                contains('GATT write: confirmed'),
              )
              .having(
                (e) => e.message,
                'reply',
                contains('board reply: not received'),
              ),
        ),
      );
      expect(transport.frames.length, 2);
      await expectLater(session.typeText('Hi'), throwsA(isA<SessionFailure>()));
      expect(transport.frames.length, 2);
      expect(session.usable, isFalse);
    },
  );

  test('timeout also bounds a stalled GATT write', () async {
    transport.handler = (_) => Completer<void>().future;
    await expectLater(
      session.status(),
      throwsA(
        isA<SessionFailure>()
            .having(
              (e) => e.message,
              'write',
              contains('GATT write: not confirmed'),
            )
            .having((e) => e.uncertain, 'read-only request', false),
      ),
    );
    expect(session.usable, isFalse);
  });

  test('platform write errors retain their cause and never retry', () async {
    transport.handler = (_) => throw StateError('GATT error 133');
    await expectLater(
      session.typeText(helloText),
      throwsA(
        isA<SessionFailure>()
            .having((e) => e.message, 'cause', contains('GATT error 133'))
            .having(
              (e) => e.message,
              'write',
              contains('GATT write: not confirmed'),
            )
            .having((e) => e.uncertain, 'uncertain', true),
      ),
    );
    expect(transport.frames.length, 1);
    expect(session.usable, isFalse);
  });

  test('disconnect while waiting aborts with uncertain outcome', () async {
    transport.handler = (_) => transport.drop();
    await expectLater(
      session.typeText(helloText),
      throwsA(
        isA<SessionFailure>().having((e) => e.uncertain, 'uncertain', true),
      ),
    );
    expect(transport.frames.length, 1);
  });

  test('partial firmware failure accumulates confirmed characters', () async {
    transport.handler = (frame) => transport.values.add(
      transport.frames.length == 1
          ? reply(frame)
          : reply(frame, result: 7, completed: 3),
    );
    await expectLater(
      session.typeText('x' * 48),
      throwsA(
        isA<SessionFailure>()
            .having((e) => e.completed, 'completed', 19)
            .having((e) => e.uncertain, 'uncertain', true),
      ),
    );
    expect(transport.frames.length, 2);
  });

  test(
    'disarmed firmware is rejected without sending remaining chunks',
    () async {
      transport.handler = (frame) =>
          transport.values.add(reply(frame, result: 5, flags: 1));
      await expectLater(
        session.typeText('x' * 48),
        throwsA(isA<SessionFailure>()),
      );
      expect(transport.frames.length, 1);
      expect(session.lastStatus?.armed, isFalse);
    },
  );

  test('old notifications do not complete current request', () async {
    await session.status();
    transport.handler = (frame) {
      transport.values.add(reply(transport.frames.first));
      transport.values.add(reply(frame));
    };
    expect(await session.typeText('Hi'), 2);
  });

  test('wrong count poisons connection instead of claiming success', () async {
    transport.handler = (frame) =>
        transport.values.add(reply(frame, completed: 0));
    await expectLater(session.typeText('Hi'), throwsA(isA<SessionFailure>()));
    expect(session.usable, isFalse);
  });

  test('mismatched operation poisons connection', () async {
    transport.handler = (frame) {
      final response = reply(frame);
      response[1] = 0x81;
      transport.values.add(response);
    };
    await expectLater(session.typeText('Hi'), throwsA(isA<SessionFailure>()));
    expect(session.usable, isFalse);
  });

  test('commands cannot interleave with a text task', () async {
    final gate = Completer<void>();
    transport.handler = (frame) async {
      await gate.future;
      transport.values.add(reply(frame));
    };
    final typing = session.typeText('x' * 40);
    await expectLater(
      session.key(HostKey.enter),
      throwsA(isA<SessionFailure>()),
    );
    gate.complete();
    expect(await typing, 40);
    expect(transport.frames.every((f) => f[1] == 2), isTrue);
  });

  test('closing a session cancels pending action without replay', () async {
    transport.handler = (_) {};
    final expected = expectLater(
      session.typeText('Hi'),
      throwsA(isA<SessionFailure>()),
    );
    await session.close();
    await expected;
    expect(transport.frames.length, 1);
  });
}
