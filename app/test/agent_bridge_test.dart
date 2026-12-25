import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:syntkey_master/agent/background_host.dart';
import 'package:syntkey_master/state/master_controller.dart';

import 'support/fakes.dart';

class TestBackground implements BackgroundHost {
  void Function()? onStop;
  int stops = 0;
  @override
  Future<void> start(void Function() callback) async => onStop = callback;
  @override
  Future<void> stop() async {
    stops++;
  }

  @override
  Future<String?> importConfig() async => null;
}

/// A real local HTTP boundary; only BLE and the Android service are faked.
class TestRelay {
  late HttpServer server;
  final commands = StreamController<Map<String, dynamic>>();
  late StreamIterator<Map<String, dynamic>> queue;
  final results = <Map<String, dynamic>>[];
  final arrivals = StreamController<void>.broadcast();
  bool stopped = false;
  String get url => 'http://127.0.0.1:${server.port}';
  Future<void> start() async {
    queue = StreamIterator(commands.stream);
    server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((request) async {
      try {
        expect(request.headers.value('authorization'), 'Bearer ${'k' * 40}');
        final body = jsonDecode(await utf8.decoder.bind(request).join());
        Object response;
        switch (request.uri.path) {
          case '/bridge/session':
            response = {
              'session': 'test-session',
              'expires_at': DateTime.now().millisecondsSinceEpoch / 1000 + 1800,
            };
          case '/bridge/poll':
            response = {
              'command': await queue.moveNext() ? queue.current : null,
            };
          case '/bridge/result':
            results.add(body['result'] as Map<String, dynamic>);
            arrivals.add(null);
            response = {'accepted': true};
          case '/bridge/stop':
            stopped = true;
            response = {'stopped': true};
          default:
            throw StateError('Unexpected endpoint');
        }
        request.response.headers.contentType = ContentType.json;
        request.response.write(jsonEncode(response));
        await request.response.close();
      } on HttpException {
        /* A stopped bridge closes its long poll. */
      } on SocketException {
        /* Deliberate disconnection in tests. */
      }
    });
  }

  void send(
    String id,
    String action,
    Map<String, dynamic> arguments, {
    bool expired = false,
  }) {
    commands.add({
      'id': id,
      'action': action,
      'arguments': arguments,
      'valid_for_ms': 60000,
      'deadline_at':
          DateTime.now().millisecondsSinceEpoch / 1000 + (expired ? -1 : 60),
    });
  }

  Future<Map<String, dynamic>> action(
    String id,
    String action,
    Map<String, dynamic> arguments,
  ) async {
    final arrival = arrivals.stream.first.timeout(const Duration(seconds: 3));
    send(id, action, arguments);
    await arrival;
    return results.last;
  }

  Future<void> close() async {
    await queue.cancel();
    // BLE may stop before the first poll subscribes; closing an unlistened
    // single-subscription stream has a completion that cannot be awaited.
    unawaited(commands.close());
    await server.close(force: true);
    await arrivals.close();
  }
}

Future<void> until(bool Function() condition) async {
  for (var i = 0; i < 200; i++) {
    if (condition()) return;
    await Future<void>.delayed(const Duration(milliseconds: 10));
  }
  fail('Expected state change did not arrive');
}

void main() {
  late TestRelay relay;
  late TestBackground background;
  late FakeTransport transport;
  late MasterController controller;
  setUp(() async {
    relay = TestRelay();
    await relay.start();
    background = TestBackground();
    transport = FakeTransport()..flags = 1;
    controller = MasterController(
      FakeAdapter(transport),
      backgroundHost: background,
      pollInterval: const Duration(hours: 1),
      allowLoopbackRelayForTests: true,
    );
    await controller.connect(testDevice);
  });
  tearDown(() async {
    await controller.disconnect();
    controller.dispose();
    await relay.close();
  });

  Future<void> authorize() async {
    controller.setAgentConsent(true);
    await controller.startAgent(relay.url, 'k' * 40);
    expect(controller.agent.active, isTrue);
  }

  test(
    'explicit consent gates a full remote sequence, duplicates never retype',
    () async {
      await controller.startAgent(relay.url, 'k' * 40);
      expect(controller.agent.active, isFalse);
      await authorize();
      expect(
        (await relay.action('1', 'open_terminal', {}))['status'],
        'operator_required',
      );
      expect(transport.frames.where((f) => f[1] == 6), isEmpty);
      expect(
        (await relay.action('2', 'control', {
          'enabled': true,
        }))['control_enabled'],
        isTrue,
      );
      expect(
        (await relay.action('3', 'open_terminal', {}))['status'],
        'sent_unverified',
      );
      expect(transport.frames.last.sublist(4), [8, 40]);
      const text = 'Hello Traveler ! @#\$%^&*';
      final result = await relay.action('4', 'text', {'text': text});
      expect(result['completed'], text.length);
      expect(result['screen_verified'], isFalse);
      final count = transport.frames.length;
      await relay.action('4', 'text', {'text': text});
      expect(transport.frames.length, count);
      await relay.action('5', 'key', {'key': 'ENTER'});
      expect(transport.frames.last.sublist(4), [40]);
      expect(controller.awaitingVerification, isTrue);
      background.onStop!();
      await until(() => !transport.connected && background.stops == 1);
      expect(relay.stopped, isTrue);
      expect(controller.agent.active, isFalse);
    },
  );

  test('late network delivery cannot execute an expired action', () async {
    await authorize();
    final count = transport.frames.length;
    relay.send('expired', 'control', {'enabled': true}, expired: true);
    await until(() => !transport.connected && background.stops == 1);
    expect(transport.frames.length, count);
    expect(controller.agent.message, contains('expired'));
  });

  test('BLE loss stops the remote lease without reconnecting', () async {
    await authorize();
    transport.drop();
    await until(() => background.stops == 1);
    expect(controller.agent.active, isFalse);
    expect(relay.stopped, isTrue);
  });

  test('Windows terminal profile sends Run, cmd and Enter in order', () async {
    controller.setHostProfile('windows');
    await authorize();
    await relay.action('enable-windows', 'control', {'enabled': true});
    final result = await relay.action('terminal-windows', 'open_terminal', {});
    final actions = transport.frames
        .where((frame) => [2, 3, 6].contains(frame[1]))
        .toList();
    expect(actions.map((frame) => frame[1]), [6, 2, 3]);
    expect(actions[0].sublist(4), [8, 21]);
    expect(actions[1].sublist(4), 'cmd'.codeUnits);
    expect(actions[2].sublist(4), [40]);
    expect(result['completed'], 5);
    expect(result['screen_verified'], isFalse);
  });

  test('invalid text is rejected before any prefix is sent', () async {
    await authorize();
    await relay.action('enable', 'control', {'enabled': true});
    final count = transport.frames.length;
    expect(
      (await relay.action('bad', 'text', {'text': 'Valid prefix\n'}))['status'],
      'operator_required',
    );
    expect(transport.frames.length, count);
  });

  test('Windows terminal failure preserves earlier confirmed cycles', () async {
    controller.setHostProfile('windows');
    await authorize();
    await relay.action('enable-partial', 'control', {'enabled': true});
    transport.handler = (frame) {
      if (frame[1] == 3) {
        transport.values.add(reply(frame, result: 3, completed: 0));
      } else {
        transport.values.add(reply(frame));
      }
    };
    final result = await relay.action('terminal-partial', 'open_terminal', {});
    expect(result['completed'], 4); // Win+R plus c, m, d; Enter was rejected.
    expect(result['status'], 'operator_required');
    expect(result['screen_verified'], isFalse);
  });
}
