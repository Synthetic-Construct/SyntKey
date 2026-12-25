import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:syntkey_master/ble/ble_adapter.dart';
import 'package:syntkey_master/protocol/protocol.dart';
import 'package:syntkey_master/state/master_controller.dart';

import 'support/fakes.dart';

void main() {
  late FakeAdapter adapter;
  late MasterController controller;
  setUp(() {
    adapter = FakeAdapter();
    controller = MasterController(
      adapter,
      pollInterval: const Duration(days: 1),
    );
  });
  tearDown(() {
    controller.dispose();
  });

  test('operator preparation is required even with ready hardware', () async {
    await controller.connect(testDevice);
    expect(controller.canSend, isFalse);
    await controller.sendText(helloText);
    expect(adapter.transport.frames.where((f) => f[1] == 2), isEmpty);
    controller.setPrepared(true);
    expect(controller.canSend, isTrue);
  });

  test('status polling distinguishes disarming from connection loss', () async {
    var flags = 1;
    adapter.transport.handler = (frame) =>
        adapter.transport.values.add(reply(frame, flags: flags));
    await controller.connect(testDevice);
    expect(controller.sendBlockedReason, contains('The host is ready'));
    controller.setPrepared(true);
    expect(controller.sendBlockedReason, contains('Enable control'));
    flags = 3;
    await controller.refreshStatus();
    expect(controller.canSend, isTrue);
    final events = controller.activity.length;
    await controller.refreshStatus();
    expect(controller.activity.length, events);
    flags = 1;
    await controller.refreshStatus();
    expect(controller.connected, isTrue);
    expect(controller.prepared, isTrue);
    expect(controller.canSend, isFalse);
    expect(controller.sendBlockedReason, contains('Enable control'));
    expect(controller.activity.first.message, contains('Control disabled'));
    flags = 0;
    await controller.refreshStatus();
    expect(controller.sendBlockedReason, contains('Host USB is unavailable'));
    adapter.transport.drop();
    expect(controller.status, isNull);
    expect(controller.prepared, isFalse);
    expect(controller.sendBlockedReason, contains('Connect to SyntKey'));
    expect(adapter.transport.frames.every((frame) => frame[1] == 1), isTrue);
  });

  test(
    'software control requires preparation and a board acknowledgement',
    () async {
      adapter.transport.flags = 1;
      await controller.connect(testDevice);
      await controller.setControl(true);
      expect(adapter.transport.frames.where((frame) => frame[1] == 5), isEmpty);
      controller.setPrepared(true);
      expect(controller.canEnableControl, isTrue);
      expect(controller.canSend, isFalse);
      await controller.setControl(true);
      expect(controller.canSend, isTrue);
      expect(controller.canEnableControl, isFalse);
      expect(controller.outcome, isNull);
      await controller.sendText(helloText);
      expect(controller.awaitingVerification, isTrue);
      await controller.setControl(false);
      expect(controller.status?.armed, isFalse);
      expect(controller.awaitingVerification, isTrue);
      expect(controller.canEnableControl, isFalse);
      controller.verify(true);
      expect(controller.canSend, isFalse);
      expect(controller.canEnableControl, isTrue);
      expect(
        adapter.transport.frames.where((f) => f[1] == 5).map((f) => f[4]),
        [1, 0],
      );
    },
  );

  test(
    'failed enable leaves typing disabled and never repeats control',
    () async {
      adapter.transport.flags = 1;
      await controller.connect(testDevice);
      controller.setPrepared(true);
      adapter.transport.handler = (frame) =>
          adapter.transport.values.add(reply(frame, flags: 1, result: 7));
      await controller.setControl(true);
      expect(controller.canSend, isFalse);
      expect(controller.prepared, isFalse);
      expect(controller.message, isNotNull);
      expect(adapter.transport.frames.where((f) => f[1] == 5).length, 1);
    },
  );

  test(
    'sent is not screen verification; next command waits for operator',
    () async {
      await controller.connect(testDevice);
      controller.setPrepared(true);
      await controller.sendText(helloText);
      expect(controller.outcome?.state, OutcomeState.sentUnverified);
      expect(controller.canSend, isFalse);
      expect(controller.outcome?.completed, 14);
      controller.verify(true);
      expect(controller.outcome?.state, OutcomeState.verified);
      expect(controller.canSend, isTrue);
    },
  );

  test('negative verification resets operator preparation', () async {
    await controller.connect(testDevice);
    controller.setPrepared(true);
    await controller.sendText(helloText);
    controller.verify(false);
    expect(controller.outcome?.state, OutcomeState.notObserved);
    expect(controller.prepared, isFalse);
  });

  test('host roles are configurable and need reconfirmation', () async {
    await controller.connect(testDevice);
    controller.setPrepared(true);
    controller.setHostName('Test phone');
    expect(controller.prepared, isFalse);
    controller.setPrepared(true);
    await controller.sendText(helloText);
    expect(controller.outcome?.host, 'Test phone');
    controller.setHostName('Wrong host');
    expect(controller.hostName, 'Test phone');
  });

  test('firmware error requires inspection, not automatic retry', () async {
    await controller.connect(testDevice);
    controller.setPrepared(true);
    adapter.transport.handler = (frame) =>
        adapter.transport.values.add(reply(frame, result: 7, completed: 2));
    await controller.sendText(helloText);
    expect(controller.needsInspection, isTrue);
    expect(controller.canSend, isFalse);
    expect(controller.outcome?.completed, 2);
    controller.acknowledgeInspection();
    expect(controller.prepared, isFalse);
    expect(adapter.transport.frames.where((f) => f[1] == 2).length, 1);
  });

  test('background disconnect invalidates ready state', () async {
    await controller.connect(testDevice);
    controller.setPrepared(true);
    await controller.disconnect(background: true);
    expect(controller.connected, isFalse);
    expect(controller.status, isNull);
    expect(controller.prepared, isFalse);
    expect(controller.message, contains('background'));
  });

  test(
    'permission denial produces actionable error without scanning',
    () async {
      adapter.denied = true;
      await controller.scan();
      expect(adapter.scans, 0);
      expect(controller.scanning, isFalse);
      expect(controller.message, contains('permission'));
    },
  );

  test(
    'scan cancelled during permission prompt cannot restart later',
    () async {
      adapter.accessGate = Completer<void>();
      final scanning = controller.scan();
      await controller.stopScan();
      adapter.accessGate!.complete();
      await scanning;
      expect(adapter.scans, 0);
      expect(controller.scanning, isFalse);
    },
  );

  test(
    'late connection after cancellation is closed, no handshake sent',
    () async {
      adapter.connectionGate = Completer<CommandTransport>();
      final connecting = controller.connect(testDevice);
      await Future<void>.delayed(Duration.zero);
      await controller.disconnect();
      expect(controller.connecting, isTrue);
      adapter.connectionGate!.complete(adapter.transport);
      await connecting;
      expect(controller.connected, isFalse);
      expect(controller.connecting, isFalse);
      expect(adapter.transport.frames, isEmpty);
      expect(adapter.transport.connected, isFalse);
    },
  );
}
