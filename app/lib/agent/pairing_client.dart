import 'dart:convert';
import 'dart:io';

class PairingClient {
  static const hostedOrigin = String.fromEnvironment('SYNTKEY_SERVICE_URL');

  Future<Map<String, dynamic>> claim(String server, String code) async {
    final base = Uri.tryParse(server.trim());
    if (base == null ||
        base.scheme != 'https' ||
        base.host.isEmpty ||
        base.userInfo.isNotEmpty ||
        (base.path.isNotEmpty && base.path != '/') ||
        base.hasQuery ||
        base.hasFragment) {
      throw const FormatException(
        'Enter the HTTPS service address without /mcp.',
      );
    }
    final clean = code.replaceAll(RegExp(r'[\s-]'), '').toUpperCase();
    if (!RegExp(r'^[A-HJ-NP-Z2-9]{10}$').hasMatch(clean)) {
      throw const FormatException(
        'Enter the 10-character code from your SyntKey account.',
      );
    }
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 8);
    try {
      return await (() async {
        final request = await client.postUrl(base.resolve('/pair/claim'));
        request.followRedirects = false;
        request.headers.contentType = ContentType.json;
        request.write(jsonEncode({'code': clean}));
        final response = await request.close();
        final bytes = <int>[];
        await for (final part in response) {
          bytes.addAll(part);
          if (bytes.length > 8192) {
            throw const FormatException('Invalid service response.');
          }
        }
        if (response.statusCode != 200) {
          throw StateError(
            response.statusCode == 400
                ? 'The code expired or was already used. Create a new code in your account.'
                : 'Could not link this app. Check your service address and Internet connection.',
          );
        }
        final data = jsonDecode(utf8.decode(bytes));
        if (data is! Map<String, dynamic> ||
            data['bridge_key'] is! String ||
            (data['bridge_key'] as String).length < 32 ||
            data['server_url'] != base.origin) {
          throw const FormatException('Invalid service response.');
        }
        return data;
      })().timeout(const Duration(seconds: 15));
    } finally {
      client.close(force: true);
    }
  }
}
