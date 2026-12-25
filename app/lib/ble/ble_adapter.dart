import 'dart:typed_data';

class NearbyDevice {
  const NearbyDevice({
    required this.id,
    required this.name,
    required this.rssi,
  });
  final String id;
  final String name;
  final int? rssi;
}

abstract interface class CommandTransport {
  bool get connected;
  Stream<Uint8List> get notifications;
  Stream<void> get disconnected;
  Future<void> write(Uint8List frame);
  Future<void> close();
}

abstract interface class BleAdapter {
  Stream<NearbyDevice> get discoveries;
  Future<void> requestAccess();
  Future<void> startScan();
  Future<void> stopScan();
  Future<CommandTransport> connect(String id);
  Future<void> dispose();
}
