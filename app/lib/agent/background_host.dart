import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

abstract interface class BackgroundHost {
  Future<void> start(void Function() onStop);
  Future<void> stop();
  Future<String?> importConfig();
}

class NativeBackgroundHost implements BackgroundHost {
  static const _channel = MethodChannel('dev.syntkey/bridge');
  bool get _android => defaultTargetPlatform == TargetPlatform.android;

  @override
  Future<void> start(void Function() onStop) async {
    if (!_android) return;
    _channel.setMethodCallHandler((call) async {
      if (call.method == 'stopRequested') onStop();
    });
    await _channel.invokeMethod<void>('start');
  }

  @override
  Future<void> stop() async {
    if (_android) await _channel.invokeMethod<void>('stop');
  }

  @override
  Future<String?> importConfig() async {
    if (!_android) {
      throw StateError(
        'Enter the server URL and bridge key from device-setup.json.',
      );
    }
    return _channel.invokeMethod<String>('importConfig');
  }
}
