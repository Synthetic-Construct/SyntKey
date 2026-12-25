import 'dart:async';
import 'dart:typed_data';

import 'package:syntkey_master/ble/ble_adapter.dart';

Uint8List reply(
  Uint8List frame, {
  int result = 0,
  int flags = 3,
  int? completed,
}) => Uint8List.fromList([
  frame[0],
  frame[1] | 0x80,
  frame[2],
  frame[3],
  result,
  flags,
  completed ??
      (result == 0
          ? (frame[1] == 2
                ? frame.length - 4
                : (frame[1] == 3 || frame[1] == 6 ? 1 : 0))
          : 0),
]);

class FakeTransport implements CommandTransport {
  final values = StreamController<Uint8List>.broadcast(sync: true);
  final drops = StreamController<void>.broadcast(sync: true);
  final List<Uint8List> frames = [];
  FutureOr<void> Function(Uint8List)? handler;
  bool _closed = false;
  int flags = 3;
  @override
  bool connected = true;
  @override
  Stream<Uint8List> get notifications => values.stream;
  @override
  Stream<void> get disconnected => drops.stream;

  @override
  Future<void> write(Uint8List frame) async {
    frames.add(frame);
    if (handler != null) {
      await handler!(frame);
    } else {
      if (frame[1] == 5) flags = (flags & 1) | (frame[4] == 1 ? 2 : 0);
      values.add(reply(frame, flags: flags));
    }
  }

  void drop() {
    connected = false;
    if (!_closed) drops.add(null);
  }

  @override
  Future<void> close() async {
    if (_closed) return;
    drop();
    _closed = true;
    await values.close();
    await drops.close();
  }
}

class FakeAdapter implements BleAdapter {
  FakeAdapter([FakeTransport? transport])
    : transport = transport ?? FakeTransport();
  final FakeTransport transport;
  final results = StreamController<NearbyDevice>.broadcast(sync: true);
  Completer<void>? accessGate;
  Completer<CommandTransport>? connectionGate;
  bool denied = false;
  int scans = 0;
  int stops = 0;
  @override
  Stream<NearbyDevice> get discoveries => results.stream;
  @override
  Future<void> requestAccess() async {
    if (denied) throw StateError('Bluetooth permission denied.');
    await accessGate?.future;
  }

  @override
  Future<void> startScan() async {
    scans++;
  }

  @override
  Future<void> stopScan() async {
    stops++;
  }

  @override
  Future<CommandTransport> connect(String id) async =>
      connectionGate == null ? transport : await connectionGate!.future;
  @override
  Future<void> dispose() async {
    await results.close();
  }
}

const testDevice = NearbyDevice(
  id: 'AA:BB:CC:DD:EE:FF',
  name: 'SyntKey',
  rssi: -50,
);
