import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';

class SetupLinks {
  static const channel = MethodChannel('dev.syntkey/setup');
  static final _links = StreamController<String>.broadcast();
  static Stream<String> get links => _links.stream;
  static Future<String?> initialize() async {
    if (!Platform.isAndroid) return null;
    channel.setMethodCallHandler((call) async {
      if (call.method == 'setupLink' && call.arguments is String) {
        _links.add(call.arguments as String);
      }
    });
    return channel.invokeMethod<String>('pendingLink');
  }

  static Future<String?> scan() async {
    if (!Platform.isAndroid) {
      throw StateError('Enter the pairing code shown in your account.');
    }
    return channel.invokeMethod<String>('scan');
  }

  static Future<void> openAccount(String url) async {
    final uri = Uri.tryParse(url);
    if (uri == null ||
        uri.scheme != 'https' ||
        uri.host.isEmpty ||
        uri.userInfo.isNotEmpty) {
      throw const FormatException('Enter an HTTPS service address.');
    }
    if (Platform.isAndroid) {
      await channel.invokeMethod<void>('openUrl', uri.origin);
    } else if (Platform.isLinux) {
      await Process.run('xdg-open', [uri.origin]);
    }
  }

  static Map<String, String> parse(String value) {
    final link = Uri.tryParse(value);
    if (link == null ||
        link.scheme != 'syntkey' ||
        link.host != 'connect' ||
        value.length > 2048) {
      throw const FormatException(
        'Scan a pairing code from your SyntKey account.',
      );
    }
    final server = Uri.tryParse(link.queryParameters['server'] ?? '');
    final code = link.queryParameters['code'] ?? '';
    if (server == null ||
        server.scheme != 'https' ||
        server.host.isEmpty ||
        server.userInfo.isNotEmpty ||
        (server.path.isNotEmpty && server.path != '/') ||
        server.hasQuery ||
        server.hasFragment ||
        !RegExp(r'^[A-HJ-NP-Z2-9]{10}$').hasMatch(code)) {
      throw const FormatException('Invalid SyntKey pairing code.');
    }
    return {'server': server.origin, 'code': code};
  }
}
