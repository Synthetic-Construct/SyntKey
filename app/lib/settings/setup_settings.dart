import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';

class SetupSettings {
  SetupSettings({
    this.hostName = 'My computer',
    this.hostProfile = 'custom',
    this.terminalShortcut = 'SUPER+ENTER',
    this.serverUrl = '',
    this.bridgeKey = '',
  });
  String hostName;
  String hostProfile;
  String terminalShortcut;
  String serverUrl;
  String bridgeKey;
  Map<String, dynamic> toJson() => {
    'host_name': hostName,
    'host_profile': hostProfile,
    'terminal_shortcut': terminalShortcut,
    'server_url': serverUrl,
    'bridge_key': bridgeKey,
  };
  factory SetupSettings.fromJson(Map<String, dynamic> data) => SetupSettings(
    hostName: data['host_name'] as String? ?? 'My computer',
    hostProfile: data['host_profile'] as String? ?? 'custom',
    terminalShortcut: data['terminal_shortcut'] as String? ?? 'SUPER+ENTER',
    serverUrl: data['server_url'] as String? ?? '',
    bridgeKey: data['bridge_key'] as String? ?? '',
  );
}

abstract interface class SettingsStore {
  Future<SetupSettings> read();
  Future<void> write(SetupSettings settings);
}

/// Android secrets are encrypted with an Android Keystore key. Linux uses a
/// private configuration directory; control consent is deliberately not saved.
class DeviceSettingsStore implements SettingsStore {
  static const _channel = MethodChannel('dev.syntkey/bridge');
  File get _file {
    final root =
        Platform.environment['XDG_CONFIG_HOME'] ??
        '${Platform.environment['HOME']}/.config';
    return File('$root/syntkey/master-settings.json');
  }

  @override
  Future<SetupSettings> read() async {
    final String? encoded;
    if (Platform.isAndroid) {
      encoded = await _channel.invokeMethod<String>('readSettings');
    } else if (Platform.isLinux) {
      encoded = await _file.exists() ? await _file.readAsString() : null;
    } else {
      encoded = null;
    }
    if (encoded == null) return SetupSettings();
    return SetupSettings.fromJson(jsonDecode(encoded) as Map<String, dynamic>);
  }

  @override
  Future<void> write(SetupSettings settings) async {
    final encoded = jsonEncode(settings.toJson());
    if (Platform.isAndroid) {
      await _channel.invokeMethod<void>('writeSettings', encoded);
    } else if (Platform.isLinux) {
      final file = _file;
      await file.parent.create(recursive: true);
      final permissions = await Process.run('chmod', ['700', file.parent.path]);
      if (permissions.exitCode != 0) {
        throw StateError('Cannot secure the settings directory.');
      }
      final temporary = File('${file.path}.tmp');
      await temporary.writeAsString(encoded, flush: true);
      await temporary.rename(file.path);
    }
  }
}
