import 'package:flutter_test/flutter_test.dart';
import 'package:syntkey_master/settings/setup_links.dart';
import 'package:syntkey_master/settings/setup_settings.dart';
import 'package:syntkey_master/state/master_controller.dart';

import 'support/fakes.dart';

class MemorySettings implements SettingsStore {
  SetupSettings saved = SetupSettings();
  @override
  Future<SetupSettings> read() async => saved;
  @override
  Future<void> write(SetupSettings settings) async => saved = settings;
}

void main() {
  test('setup survives restart but never restores control consent', () async {
    final store = MemorySettings();
    final first = MasterController(FakeAdapter(), settingsStore: store);
    first.setHostProfile('windows');
    first.setHostName('My Windows workstation');
    await first.rememberRelay('https://relay.example', 'k' * 40);
    first.setAgentConsent(true);
    await first.saveSetup();
    first.dispose();
    final restored = MasterController(FakeAdapter(), setup: await store.read());
    expect(restored.hostName, 'My Windows workstation');
    expect(restored.hostProfile, 'windows');
    expect(restored.relayKey, 'k' * 40);
    expect(restored.agentConsent, isFalse);
    expect(restored.agent.active, isFalse);
    expect(restored.prepared, isFalse);
    expect(restored.connected, isFalse);
    restored.dispose();
  });

  test('pairing QR accepts only a complete HTTPS origin and one-time code', () {
    final link = Uri(
      scheme: 'syntkey',
      host: 'connect',
      queryParameters: {
        'server': 'https://relay.example',
        'code': 'ABCDE23456',
      },
    ).toString();
    expect(SetupLinks.parse(link), {
      'server': 'https://relay.example',
      'code': 'ABCDE23456',
    });
    for (final server in [
      'http://relay.example',
      'https://user:secret@relay.example',
      'https://relay.example/mcp',
      'https://relay.example?other=1',
    ]) {
      final bad = Uri(
        scheme: 'syntkey',
        host: 'connect',
        queryParameters: {'server': server, 'code': 'ABCDE23456'},
      ).toString();
      expect(() => SetupLinks.parse(bad), throwsFormatException);
    }
    expect(
      () => SetupLinks.parse('https://relay.example/'),
      throwsFormatException,
    );
  });
}
