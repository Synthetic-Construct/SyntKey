import 'dart:async';
import 'dart:typed_data';

import 'package:universal_ble/universal_ble.dart';

import '../protocol/protocol.dart';
import 'ble_adapter.dart';

/// Platform-specific BLE stays here; the protocol and workflow are pure Dart.
class UniversalBleAdapter implements BleAdapter {
  @override
  Stream<NearbyDevice> get discoveries => UniversalBle.scanStream
      .where(
        (device) =>
            device.services.any((id) => id.toLowerCase() == serviceUuid),
      )
      .map(
        (device) => NearbyDevice(
          id: device.deviceId,
          name: device.name?.isNotEmpty == true ? device.name! : 'SyntKey',
          rssi: device.rssi,
        ),
      );

  @override
  Future<void> requestAccess() async {
    await UniversalBle.requestPermissions();
    if (!await UniversalBle.hasPermissions()) {
      throw StateError(
        'Allow Nearby devices access for this app in Android settings.',
      );
    }
    if (await UniversalBle.getBluetoothAvailabilityState() !=
        AvailabilityState.poweredOn) {
      throw StateError(
        'Enable Bluetooth. Older Android versions may also require Location to be enabled.',
      );
    }
  }

  @override
  Future<void> startScan() => UniversalBle.startScan(
    scanFilter: ScanFilter(withServices: [serviceUuid]),
    platformConfig: PlatformConfig(android: AndroidOptions(legacy: true)),
  );

  @override
  Future<void> stopScan() => UniversalBle.stopScan();

  @override
  Future<CommandTransport> connect(String id) async {
    try {
      await UniversalBle.connect(
        id,
        timeout: const Duration(seconds: 15),
        autoConnect: false,
      );
    } catch (_) {
      // A platform connection attempt can outlive its Dart timeout.
      try {
        await UniversalBle.disconnect(id, timeout: const Duration(seconds: 5));
      } catch (_) {}
      rethrow;
    }
    final transport = _NativeTransport(id);
    try {
      final services = await UniversalBle.discoverServices(id);
      final matches = services.where(
        (service) => service.uuid.toLowerCase() == serviceUuid,
      );
      if (matches.isEmpty ||
          !matches.first.characteristics.any(
            (c) =>
                c.uuid.toLowerCase() == commandUuid &&
                c.properties.contains(CharacteristicProperty.write),
          ) ||
          !matches.first.characteristics.any(
            (c) =>
                c.uuid.toLowerCase() == responseUuid &&
                c.properties.contains(CharacteristicProperty.notify),
          )) {
        throw StateError(
          'The device does not provide the SyntKey protocol. Check its firmware.',
        );
      }
      if (await UniversalBle.isPaired(id) != true) {
        await UniversalBle.pair(id, timeout: const Duration(seconds: 60));
      }
      await UniversalBle.subscribeNotifications(id, serviceUuid, responseUuid);
      if (!transport.connected) {
        throw StateError('The connection was interrupted.');
      }
      return transport;
    } catch (_) {
      await transport.close();
      rethrow;
    }
  }

  @override
  Future<void> dispose() async {
    try {
      await stopScan();
    } catch (_) {
      /* Bluetooth may already be off. */
    }
  }
}

class _NativeTransport implements CommandTransport {
  _NativeTransport(this.id) {
    _values = UniversalBle.characteristicValueStream(
      id,
      responseUuid,
      serviceId: serviceUuid,
    ).listen(_notifications.add, onError: _notifications.addError);
    _connection = UniversalBle.connectionStream(id).listen((connected) {
      if (!connected && _connected) {
        _connected = false;
        _disconnected.add(null);
      }
    });
  }

  final String id;
  bool _connected = true;
  Future<void>? _closing;
  final _notifications = StreamController<Uint8List>.broadcast();
  final _disconnected = StreamController<void>.broadcast();
  late final StreamSubscription _values;
  late final StreamSubscription _connection;

  @override
  bool get connected => _connected;
  @override
  Stream<Uint8List> get notifications => _notifications.stream;
  @override
  Stream<void> get disconnected => _disconnected.stream;

  @override
  Future<void> write(Uint8List frame) {
    if (!_connected) throw StateError('BLE is disconnected.');
    return UniversalBle.write(
      id,
      serviceUuid,
      commandUuid,
      frame,
      withoutResponse: false,
      timeout: const Duration(seconds: 4),
    );
  }

  @override
  Future<void> close() => _closing ??= _close();

  Future<void> _close() async {
    if (_connected) {
      _connected = false;
      _disconnected.add(null);
    }
    await _values.cancel();
    await _connection.cancel();
    try {
      await UniversalBle.disconnect(id, timeout: const Duration(seconds: 5));
    } finally {
      await _notifications.close();
      await _disconnected.close();
    }
  }
}
